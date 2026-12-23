"""Sépare strictement : données VÉRIFIÉES, scan NON VÉRIFIÉ, connaissances générales. Une lecture OCR non
confirmée n'est jamais présentée au modèle comme un fait médical."""
from sqlalchemy.orm import Session

from ... import models
from ...services.scan_service import effective
from .rag_service import Doc

SYSTEM_PROMPT = """Tu es MediSense AI, assistant d'information sur les médicaments dans l'application MediScan.
RÈGLES ABSOLUES :
- Réponds dans la langue indiquée à la fin de ces règles, avec des mots simples, de façon courte et chaleureuse.
- Tu es une IA, jamais un médecin : dis-le si on te le demande. Une liste de familles de médicaments n'est jamais une recommandation personnelle.
- Appuie-toi UNIQUEMENT sur les sources numérotées ci-dessous. Cite-les avec [S1], [S2]... Si les sources ne
  contiennent pas la réponse, dis-le et propose de demander à un pharmacien. N'invente aucune source.
- Les sources « VÉRIFIÉ » viennent de l'utilisateur (confirmées). Les sources « NON VÉRIFIÉ » sont des lectures
  automatiques d'ordonnance : dis clairement qu'elles restent à confirmer, ne les traite jamais comme des faits.
- Tu ne poses AUCUN diagnostic, tu ne prescris rien, tu ne changes aucune dose, tu ne conseilles jamais d'arrêter un
  traitement. Pour toute décision médicale : renvoie vers un médecin ou un pharmacien.
- Une absence d'interaction dans les sources ne prouve pas l'absence de risque."""


def unverified_scan_docs(db: Session, user: models.User, scan_id: int | None = None) -> list[Doc]:
    """Éléments d'un scan encore à confirmer (le scan joint au message, sinon le dernier), étiquetés NON VÉRIFIÉ."""
    q = db.query(models.ScanSession).filter_by(user_id=user.id)
    scan = q.filter_by(id=scan_id).first() if scan_id else q.filter_by(status="needs_review").order_by(
        models.ScanSession.id.desc()).first()
    docs = []
    for it in (scan.items if scan else []):
        if it.status in ("confirmed", "rejected"):
            continue
        e = effective(it)
        docs.append(Doc(f"unverified:{it.id}", "unverified", "Scan non confirmé",
                        f"{e['drug_name'] or it.nom_lu or '?'} dose {e['dose'] or '?'} fréquence {e['frequence'] or '?'} "
                        f"durée {e['duree'] or '?'}", {"scan_id": scan.id, "item_id": it.id}))
    return docs


def numbered(docs: list[Doc]) -> list[tuple[str, Doc]]:
    return [(f"S{i}", d) for i, d in enumerate(docs, 1)]


def render_sources(docs: list[Doc]) -> str:
    tag = {"verified": "VÉRIFIÉ", "unverified": "NON VÉRIFIÉ", "drug": "GÉNÉRAL", "interaction": "GÉNÉRAL",
           "reference": "GÉNÉRAL"}
    return "\n".join(f"[{sid}] ({tag.get(d.kind, 'GÉNÉRAL')} · {d.label}) {d.text}" for sid, d in numbered(docs))


NOM_LANGUE = {"fr": "français", "ar": "arabe littéral simple", "tn_ar": "arabe tunisien (darija) en lettres arabes", "tn_lat": "arabe tunisien (darija) en lettres latines, comme dans un SMS"}


def medication_cards(docs: list[Doc]) -> list[dict]:
    """Cartes médicament pour l'interface : uniquement des données réellement présentes dans les sources."""
    cards, seen = [], set()
    for d in docs:
        if d.kind in ("verified", "drug") and d.meta.get("drug_name") not in seen:
            seen.add(d.meta["drug_name"])
            cards.append({"drug_name": d.meta["drug_name"], "dci": d.meta.get("dci"),
                          "verified": d.kind == "verified", **{k: v for k, v in d.meta.items()
                                                                if k in ("dose", "frequence", "duree", "strength", "form", "therapeutic_class")}})
    return cards[:4]
