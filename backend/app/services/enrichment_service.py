"""Enrichissement automatique : base locale -> sources externes -> comparaison -> normalisation -> vérification -> stockage.

Principes :
- la base locale passe d'abord ; une source n'est interrogée que pour ce qui manque ou est ancien ;
- le texte d'une notice est repris tel quel (jamais reformulé) avec sa source, son pays (US pour la FDA), sa date et sa langue ;
- l'identité de la substance est vérifiée : si la source la reconnaît sous le même nom -> `imported` ; seulement via un synonyme
  -> `pending_review` (un relecteur confirme) ;
- aucune source disponible -> le résultat dit « non vérifié » (jamais une absence de risque) ;
- tout est non bloquant : un échec ne coupe pas les autres sources ni l'application."""
import threading
from datetime import datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models
from ..connectors import external as ext
from ..connectors.http import Fetcher
from ..models_knowledge import IMPORTED, PENDING
from . import knowledge_service as ks

# champ de la notice FDA -> type d'information MediScan
FIELDS = {"indications_and_usage": "indication", "contraindications": "contraindication", "adverse_reactions": "side_effect",
          "warnings_and_cautions": "precaution", "warnings": "precaution", "precautions": "precaution",
          "storage_and_handling": "storage", "drug_interactions": "interaction_text"}
MAX_TEXT = 6000
_LOCK = threading.Lock()
SOURCES = ("rxnorm", "openfda", "dailymed", "medlineplus", "pubchem")


def _source(db, code):
    return ks.ensure_source(db, code, **ext.SOURCE_INFO[code])


# Mots de sel ou d'hydratation qui suivent le nom de la substance dans les répertoires locaux (« rosuvastatine calcique »).
_SEL = {"calcique", "calcium", "magnesium", "magnésium", "sodique", "sodium", "potassique", "potassium", "trihydrate", "dihydrate",
        "monohydrate", "de", "d'"}
_TETES = {"chlorure", "sulfate", "acide", "phosphate", "nitrate"}      # anion en tête : retirer le sel donnerait un nom faux


def name_variants(name: str) -> list[str]:
    """Variantes prudentes d'un nom local, essayées APRÈS les noms connus : sans mot de sel, recollé (« diclofenacsodique »)
    et avec la terminaison anglaise « -ine » -> « -in ». Une variante qui aboutit reste marquée « alias » (relecture humaine)."""
    base = " ".join((name or "").lower().split())
    for mot in ("sodique", "potassique", "calcique"):                  # mots collés au nom : « diclofenacsodique »
        if base.endswith(mot) and base != mot and not base.endswith(" " + mot):
            base = base[: -len(mot)] + " " + mot
    mots = base.split()
    while len(mots) > 1 and mots[-1] in _SEL:
        mots.pop()
    court = " ".join(mots)
    out = []
    if court and court != " ".join((name or "").lower().split()) and court not in _TETES and len(court) >= 5:
        out.append(court)
    if court and court not in _TETES and len(court) >= 5:
        if court.endswith("ine"):
            out.append(court[:-3] + "in")
    return list(dict.fromkeys(out))


def _names(db, sub: models.Substance) -> list[str]:
    """Noms à essayer, du plus probable (anglais) au nom local, puis des variantes prudentes de ce nom local."""
    en = [a.alias for a in db.query(models.SubstanceAlias).filter_by(substance_id=sub.id, lang="en").all()]
    out, seen = [], set()
    for n in ([sub.name_en] if sub.name_en else []) + en + [sub.name] + name_variants(sub.name):
        if n and ks.key(n) not in seen:
            seen.add(ks.key(n))
            out.append(n)
    return out


def _upsert_fact(db, sub, kind, text, lang, src, external_id, updated, url, country, status):
    text = text.strip()
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT].rsplit(" ", 1)[0] + " … [texte tronqué : voir la source]"
    row = db.query(models.KnowledgeFact).filter_by(source_id=src.id, external_id=external_id).one_or_none()
    if row:
        if row.text != text:
            row.text, row.source_updated_at, row.fetched_at = text, updated, datetime.now()
            return "updated"
        row.fetched_at = datetime.now()
        return "unchanged"
    db.add(models.KnowledgeFact(substance_id=sub.id, kind=kind, text=text, language=lang, reference_url=url, source_id=src.id,
                                external_id=external_id, fetched_at=datetime.now(), source_updated_at=updated, country=country,
                                reliability=src.reliability, validation_status=status))
    return "created"


def _xref(db, sub, src, id_type, value, source_name, match):
    x = db.query(models.SubstanceXref).filter_by(substance_id=sub.id, source_id=src.id, id_type=id_type).one_or_none()
    if x:
        x.value, x.source_name, x.match, x.fetched_at = value, source_name, match, datetime.now()
    else:
        db.add(models.SubstanceXref(substance_id=sub.id, source_id=src.id, id_type=id_type, value=value, source_name=source_name,
                                    match=match))


def enrich_substance(db: Session, sub: models.Substance, fetcher: Fetcher, sources=SOURCES) -> dict:
    """Retourne l'état par source : ok | not_found | unavailable | skipped, avec le détail. Ne lève pas d'exception réseau."""
    rep: dict = {"substance": sub.name, "sources": {}, "facts": {"created": 0, "updated": 0, "unchanged": 0}}
    st = rep["sources"]

    def mark(code, result, found_info=None):
        if not result.ok:
            st[code] = {"status": "unavailable", "reason": result.error}
        elif found_info is None:
            st[code] = {"status": "not_found", **({"stale_cache": True} if result.stale else {})}
        else:
            st[code] = {"status": "ok", "from_cache": result.from_cache, **({"stale_cache": True} if result.stale else {})}

    tried = _names(db, sub)
    known = {ks.key(x) for x in ([sub.name_en] if sub.name_en else []) + [sub.name]
             + [a.alias for a in db.query(models.SubstanceAlias).filter_by(substance_id=sub.id, lang="en").all()]}
    variant_keys = {ks.key(v) for v in name_variants(sub.name)} - known
    canonical, match, rxcui, used = None, "none", None, None
    if "rxnorm" in sources:
        src = _source(db, "rxnorm")
        last = None
        for n in tried:
            last, info = ext.rxnorm_ingredient(fetcher, n)
            if not last.ok:
                break
            if info:
                canonical, rxcui, used = info["name"], info["rxcui"], n
                # une variante calculée (sel retiré, nom recollé…) n'est jamais une identité certaine : relecture humaine
                match = "exact" if ks.key(info["name"]) == ks.key(n) and ks.key(n) not in variant_keys else "alias"
                _xref(db, sub, src, "rxcui", rxcui, info["name"], match)
                if match == "alias" or ks.key(info["name"]) != ks.key(sub.name):
                    if not sub.name_en:
                        sub.name_en = info["name"]
                    ks.add_alias(db, sub, info["name"], "en", src)
                break
        mark("rxnorm", last, {"x": 1} if canonical else None) if last else st.setdefault("rxnorm", {"status": "skipped"})
    # nom anglais à utiliser pour les autres sources : le nom canonique, sinon les noms essayés
    queries = [canonical] if canonical else tried
    status = IMPORTED if match != "alias" else PENDING     # identité non certaine -> relecture humaine

    if "openfda" in sources:
        src, last, label = _source(db, "openfda"), None, None
        for n in queries:
            last, label = ext.openfda_label(fetcher, n)
            if label or not last.ok:
                break
        mark("openfda", last, label) if last else None
        if label:
            _xref(db, sub, src, "spl_set_id", str(label["set_id"]), ", ".join(label["generic_name"]), "exact")
            url = ext.DAILYMED_PAGE.format(label["set_id"])
            done: set[str] = set()                       # un seul champ par type (précautions : le premier présent)
            for field, kind in FIELDS.items():
                vals = label["fields"].get(field)
                if vals and kind not in done:
                    done.add(kind)
                    outcome = _upsert_fact(db, sub, kind, "\n\n".join(str(v) for v in vals), "en", src, f"{label['set_id']}:{field}",
                                           label["effective"], url, "US", status if canonical else PENDING)
                    rep["facts"][outcome] += 1
    if "dailymed" in sources:
        src, last, dm = _source(db, "dailymed"), None, None
        for n in queries:
            last, dm = ext.dailymed_label(fetcher, n)
            if dm or not last.ok:
                break
        mark("dailymed", last, dm) if last else None
        if dm and dm["set_id"]:
            _xref(db, sub, src, "dailymed_set_id", str(dm["set_id"]), dm.get("title"), match if canonical else "none")
    if "medlineplus" in sources:
        if rxcui:
            src = _source(db, "medlineplus")
            r, links = ext.medlineplus_links(fetcher, rxcui)
            mark("medlineplus", r, links or None)
            for i, l in enumerate(links[:3]):
                outcome = _upsert_fact(db, sub, "reference", l["title"], l["language"], src, f"rxcui:{rxcui}:{i}", None, l["url"], "US", status)
                rep["facts"][outcome] += 1
        else:
            st["medlineplus"] = {"status": "skipped", "reason": "RxCUI inconnu (RxNorm n'a pas identifié la substance)"}
    if "pubchem" in sources:
        src, last, comp = _source(db, "pubchem"), None, None
        for n in queries:
            last, comp = ext.pubchem_compound(fetcher, n)
            if comp or not last.ok:
                break
        mark("pubchem", last, comp) if last else None
        if comp:
            _xref(db, sub, src, "pubchem_cid", comp["cid"], comp.get("iupac"), match if canonical else "none")
    db.commit()
    unavailable = [c for c, v in st.items() if v["status"] == "unavailable"]
    rep["verified"] = bool(canonical) and not unavailable
    rep["message"] = ("Informations vérifiées auprès de sources officielles." if rep["verified"] else
                      "Impossible de vérifier auprès des sources externes : " + (", ".join(unavailable) or "substance non reconnue") + ".")
    return rep


def pick_substances(db: Session, limit: int, refresh_days: int = 30) -> list[models.Substance]:
    """Substances utilisées par des produits, les plus présentes d'abord, sans enrichissement récent."""
    recent = db.query(models.SubstanceXref.substance_id).filter(models.SubstanceXref.fetched_at > datetime.now() - timedelta(days=refresh_days))
    q = (db.query(models.Substance).join(models.ProductComponent, models.ProductComponent.substance_id == models.Substance.id)
         .filter(models.ProductComponent.role == "active", ~models.Substance.id.in_(recent))
         .group_by(models.Substance.id).order_by(func.count(models.ProductComponent.id).desc(), models.Substance.id))
    return q.limit(limit).all()


def run_enrichment(db: Session, fetcher: Fetcher, limit: int = 20, sources=SOURCES) -> dict:
    """Une exécution consignée dans `sync_runs`. Une seule à la fois ; renvoie le rapport."""
    if not _LOCK.acquire(blocking=False):
        return {"status": "busy", "message": "Un enrichissement est déjà en cours."}
    run = models.SyncRun(kind="enrich")
    try:
        db.add(run)
        db.commit()
        out, counts = [], {"substances": 0, "verified": 0, "unverified": 0, "facts_created": 0, "facts_updated": 0}
        for sub in pick_substances(db, limit):
            try:
                r = enrich_substance(db, sub, fetcher, sources)
            except Exception as e:       # une substance en erreur n'arrête pas les autres
                db.rollback()
                r = {"substance": sub.name, "error": f"{type(e).__name__}: {e}", "verified": False, "sources": {}, "facts": {"created": 0, "updated": 0}}
            out.append(r)
            counts["substances"] += 1
            counts["verified" if r.get("verified") else "unverified"] += 1
            counts["facts_created"] += r["facts"]["created"]
            counts["facts_updated"] += r["facts"]["updated"]
        failed = [r for r in out if not r.get("verified")]
        run.status = "done" if not failed else ("failed" if len(failed) == len(out) and out else "partial")
        run.report, run.finished_at = {"counts": counts, "details": out}, datetime.now()
        db.commit()
        return {"status": run.status, "run_id": run.id, **counts}
    finally:
        _LOCK.release()


def start_background(session_factory, limit: int = 20) -> bool:
    """Lance l'enrichissement dans un thread, sans bloquer la requête. False si un enrichissement est déjà en cours."""
    if _LOCK.locked():
        return False

    def job():
        with session_factory() as db:
            run_enrichment(db, Fetcher(db), limit)
    threading.Thread(target=job, daemon=True, name="enrichissement").start()
    return True
