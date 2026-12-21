"""Connecteurs des sources externes. Chaque fonction lit la réponse documentée de l'API et renvoie un dictionnaire simple, ou
None si la source ne connaît pas la substance. Rien n'est complété : un champ absent reste absent.

Sources :
- RxNorm (NLM, États-Unis)       : identifiant RxCUI et nom canonique anglais d'un ingrédient ;
- openFDA (FDA, États-Unis)      : notices officielles (indications, contre-indications, effets indésirables, précautions…) ;
- DailyMed (NLM, États-Unis)     : identifiant de la notice (set id) et lien ;
- MedlinePlus Connect (NLM)      : page d'information grand public liée à un RxCUI (titre et lien seulement) ;
- PubChem (NCBI)                 : identifiant chimique CID, formule et nom IUPAC.
L'OMS (codes ATC/DDD) n'a pas d'API publique stable : non implémenté, voir docs."""
from datetime import datetime

from .http import Fetcher

RXNORM = "https://rxnav.nlm.nih.gov/REST"
OPENFDA = "https://api.fda.gov/drug/label.json"
DAILYMED = "https://dailymed.nlm.nih.gov/dailymed/services/v2/spls.json"
DAILYMED_PAGE = "https://dailymed.nlm.nih.gov/dailymed/lookup.cfm?setid={}"
MEDLINE = "https://connect.medlineplus.gov/service"
PUBCHEM = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{}/property/MolecularFormula,IUPACName/JSON"

SOURCE_INFO = {
    "rxnorm": dict(name="RxNorm (National Library of Medicine, États-Unis)", reliability="official", country="US", url="https://www.nlm.nih.gov/research/umls/rxnorm/"),
    "openfda": dict(name="openFDA — notices de médicaments (FDA, États-Unis)", reliability="official", country="US", url="https://open.fda.gov/apis/drug/label/"),
    "dailymed": dict(name="DailyMed (National Library of Medicine, États-Unis)", reliability="official", country="US", url="https://dailymed.nlm.nih.gov/"),
    "medlineplus": dict(name="MedlinePlus (National Library of Medicine, États-Unis)", reliability="official", country="US", url="https://medlineplus.gov/"),
    "pubchem": dict(name="PubChem (NCBI)", reliability="official", country=None, url="https://pubchem.ncbi.nlm.nih.gov/"),
}


def _date(s: str | None) -> datetime | None:
    try:
        return datetime.strptime(str(s)[:8], "%Y%m%d")
    except (TypeError, ValueError):
        return None


def rxnorm_ingredient(f: Fetcher, name: str):
    """(Result, {"rxcui","name"} | None). Cherche l'ingrédient par nom normalisé, puis lit son nom canonique."""
    r = f.get_json("rxnorm", f"{RXNORM}/rxcui.json", {"name": name, "search": 2})
    ids = ((r.data or {}).get("idGroup") or {}).get("rxnormId") if r.found else None
    if not ids:
        return r, None
    p = f.get_json("rxnorm", f"{RXNORM}/rxcui/{ids[0]}/properties.json")
    props = (p.data or {}).get("properties") if p.found else None
    if not props:
        return p if not p.ok else r, None
    if props.get("tty") not in (None, "IN", "PIN", "MIN"):          # on ne retient que des ingrédients
        return r, None
    return r, {"rxcui": str(props.get("rxcui") or ids[0]), "name": props.get("name") or name, "tty": props.get("tty")}


def openfda_label(f: Fetcher, generic_name: str):
    """(Result, notice | None). La notice la plus récente dont le nom générique correspond exactement."""
    safe = generic_name.replace('"', " ").strip()
    r = f.get_json("openfda", OPENFDA, {"search": f'openfda.generic_name:"{safe}"', "limit": 5})
    res = (r.data or {}).get("results") if r.found else None
    if not res:
        return r, None
    wanted = safe.lower()
    res = [x for x in res if wanted in [g.lower() for g in (x.get("openfda") or {}).get("generic_name", [])]] or []
    if not res:
        return r, None
    res.sort(key=lambda x: str(x.get("effective_time") or ""), reverse=True)
    x = res[0]
    return r, {"set_id": x.get("set_id") or (x.get("openfda") or {}).get("spl_set_id", [None])[0], "effective": _date(x.get("effective_time")),
               "version": x.get("version"), "fields": {k: x[k] for k in x if isinstance(x[k], list) and k not in ("openfda",)},
               "generic_name": (x.get("openfda") or {}).get("generic_name", [])}


def dailymed_label(f: Fetcher, name: str):
    r = f.get_json("dailymed", DAILYMED, {"drug_name": name, "pagesize": 1})
    data = (r.data or {}).get("data") if r.found else None
    if not data:
        return r, None
    d = data[0]
    return r, {"set_id": d.get("setid"), "title": d.get("title"), "published": d.get("published_date"), "url": DAILYMED_PAGE.format(d.get("setid"))}


def medlineplus_links(f: Fetcher, rxcui: str, lang: str = "en"):
    r = f.get_json("medlineplus", MEDLINE, {"mainSearchCriteria.v.cs": "2.16.840.1.113883.6.88", "mainSearchCriteria.v.c": rxcui,
                                            "knowledgeResponseType": "application/json", "informationRecipient.languageCode.c": lang})
    entries = ((r.data or {}).get("feed") or {}).get("entry") if r.found else None
    out = []
    for e in entries or []:
        links = e.get("link") or []
        href = links[0].get("href") if links else None
        title = (e.get("title") or {}).get("_value")
        if href and title:
            out.append({"title": title, "url": href, "language": lang})
    return r, out


def pubchem_compound(f: Fetcher, name: str):
    r = f.get_json("pubchem", PUBCHEM.format(name.replace("/", " ")))
    props = (((r.data or {}).get("PropertyTable") or {}).get("Properties")) if r.found else None
    if not props:
        return r, None
    p = props[0]
    return r, {"cid": str(p.get("CID")), "formula": p.get("MolecularFormula"), "iupac": p.get("IUPACName")}
