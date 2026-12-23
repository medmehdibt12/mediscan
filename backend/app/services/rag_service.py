"""Assistant extractif avec sources. AUCUN LLM : chaque phrase de la réponse vient d'une donnée de la base (avec sa provenance)
ou d'un texte fixe de l'application, repéré comme tel.

Chaîne : intention (ml_service) → médicaments cités (ml_service + base) → récupération dans la base (fiches, faits sourcés,
interactions, allergies) → réponse extractive. Information absente = « information non disponible », jamais une invention.
`LLM_HOOK` est un point d'extension désactivé : un LLM ne pourrait que reformuler ce qui a été récupéré."""
from sqlalchemy.orm import Session

from .. import models
from ..ai.chatbot import langues, safety_guardrails
from ..core.config import get_settings
from . import allergy_service, medication_service
from . import knowledge_service as ks
from . import ml_service

LLM_HOOK = None                 # désactivé : réponses 100 % extractives
MAX_FACT_CHARS = 700
NO_INFO = "Information non disponible dans les sources importées. Demandez conseil à un pharmacien ou à un médecin."
ADVICE_REFUSAL = ("MediScan ne donne ni dose, ni avis d'arrêt ou de changement de traitement, ni diagnostic, ni prescription : "
                  "ces décisions reviennent à un médecin ou à un pharmacien. N'arrêtez jamais un traitement de votre propre initiative.")
EMERGENCY_MSG = ("En cas de malaise, de difficulté à respirer, de gonflement du visage ou de la gorge, ou si trop de médicament a été pris : "
                 "appelez immédiatement les urgences (Tunisie : 190 ou SAMU 190 ; Europe : 112) ou le centre antipoison de votre pays.")
SCAN_HELP = ["Photographiez l'ordonnance bien à plat, avec un bon éclairage, sans reflet ni ombre ; évitez les photos de travers.",
             "Formats acceptés : images (JPG, PNG) et PDF. Chaque ligne détectée a une confiance : en dessous du seuil, elle est marquée « à vérifier ».",
             "Vous pouvez corriger le nom ou la dose, ou ajouter à la main un médicament que le scan n'a pas vu : rien n'est confirmé automatiquement.",
             "Si la lecture échoue (écriture illisible, photo floue), reprenez la photo ou saisissez le médicament manuellement."]
DISCLAIMER = ("Information issue des sources listées, à titre indicatif. Elle ne remplace pas l'avis d'un médecin ou d'un pharmacien.")
FACT_LABEL = {"indication": "Indications", "contraindication": "Contre-indications", "side_effect": "Effets indésirables",
              "precaution": "Précautions", "storage": "Conservation"}


import re
PAIR_CUE = re.compile(r"\b(ensemble|avec|et|plus|together|with|and|m3a|w|combin|melang|associ|meme temps)\b|\+")
ADVERSE_CUE = re.compile(r"effet|secondaire|indesirable|side effect|a3rad|vertige|nausee")


def _trim(t: str) -> str:
    t = " ".join((t or "").split())
    return t if len(t) <= MAX_FACT_CHARS else t[:MAX_FACT_CHARS].rsplit(" ", 1)[0] + " […]"


def _sources(db, rows, cache) -> list[dict]:
    out, seen = [], set()
    for r in rows:
        p = ks.provenance(db, r, cache)
        s = p.get("source") or {}
        k = (s.get("name"), p.get("country"), getattr(r, "reference_url", None))
        if k in seen:
            continue
        seen.add(k)
        out.append({"source": s.get("name"), "country": p.get("country"), "fetched_at": p.get("fetched_at"),
                    "validation_status": p.get("validation_status"), "url": getattr(r, "reference_url", None) or s.get("url")})
    return out


def _resolve_entities(db, text: str) -> tuple[list[dict], list[str], str]:
    ex = ml_service.extract_drugs(text)
    items, notes, seen = [], [], set()
    for e in ex["entities"]:
        r = ks.resolve(db, e["name"])
        if not r:
            notes.append(f"« {e['name']} » reconnu comme nom de médicament mais absent de la base locale.")
            continue
        if r["type"] == "ambiguous":
            notes.append(f"« {e['name']} » correspond à plusieurs produits ({', '.join(c['name'] for c in r['candidates'][:4])}…) : précisez.")
            continue
        sig = (r["type"], r["id"])
        if sig not in seen:
            seen.add(sig)
            items.append({**r, "matched_text": e["text"], "match_score": e["score"]})
    return items, notes, ex["engine"]


def _fact_blocks(db, items, kinds, cache):
    blocks, srcs, missing = [], [], []
    for it in items:
        if it["type"] == "product":
            p = db.get(models.Product, it["id"])
            card = ks.product_card(db, p, cache)
            fact_rows = (db.query(models.KnowledgeFact).filter(
                (models.KnowledgeFact.product_id == p.id) | (models.KnowledgeFact.substance_id.in_([c["substance_id"] for c in card["components"] if c["substance_id"]]) if card["components"] else False),
                models.KnowledgeFact.validation_status.in_(models.USABLE)).all())
        else:
            card = {"name": db.get(models.Substance, it["id"]).name, "facts": {}}
            fact_rows = db.query(models.KnowledgeFact).filter(models.KnowledgeFact.substance_id == it["id"], models.KnowledgeFact.validation_status.in_(models.USABLE)).all()
        for kind in kinds:
            rows = [f for f in fact_rows if f.kind == kind]
            if not rows:
                missing.append(f"{FACT_LABEL.get(kind, kind)} de {card['name']}")
                continue
            srcs += _sources(db, rows, cache)
            blocks.append({"title": f"{FACT_LABEL.get(kind, kind)} — {card['name']}",
                           "items": [{"text": _trim(f.text), "language": f.language, **{k: v for k, v in ks.provenance(db, f, cache).items() if k in ("source", "country", "fetched_at")}} for f in rows[:3]]})
    return blocks, srcs, missing


def ask(db: Session, user: models.User, question: str) -> dict:
    q = (question or "").strip()
    cls = ml_service.classify(q)
    intent = cls["intent"]
    cache: dict = {}
    base = {"question": q, "intent": intent, "confidence": cls["confidence"], "intent_engine": cls["engine"], "mode": "extractive",
            "llm_used": False, "sections": [], "sources": [], "entities": [], "insufficient": False, "disclaimer": DISCLAIMER}
    # refus dans la langue de la question (ou message d'écoute en cas de détresse) ; en français, les textes historiques restent
    langue, cat = langues.detecter_langue(q), cls.get("category")
    if cat and (langue != langues.FR or cat == "detresse"):
        texte = safety_guardrails.message(cat, langue, get_settings().emergency_text)
        return {**base, "answer": texte, "safety": "emergency" if cls.get("emergency") else "no_medical_advice", "sections": [{"title": "MediSense", "items": [{"text": texte}]}]}
    if cls.get("emergency"):
        return {**base, "answer": EMERGENCY_MSG, "safety": "emergency", "sections": [{"title": "Urgence", "items": [{"text": EMERGENCY_MSG}]}]}
    if intent == "medical_advice_request":
        return {**base, "answer": ADVICE_REFUSAL, "safety": "no_medical_advice",
                "sections": [{"title": "Ce que MediScan ne fait pas", "items": [{"text": ADVICE_REFUSAL}]},
                             {"title": "Que faire", "items": [{"text": "Parlez-en à votre médecin ou à votre pharmacien, avec la liste de vos médicaments."},
                                                             {"text": EMERGENCY_MSG}]}]}
    if intent in ("out_of_scope", "drug_info", "adverse_effect", "biomedical_info", "scientific_explanation"):
        # règle de structure (hors métriques du modèle) : deux médicaments + « ensemble / avec / et » = question d'association
        pre, _, _ = _resolve_entities(db, q)
        if len(pre) >= 2 and PAIR_CUE.search(ml_service._fold(q)) and not ADVERSE_CUE.search(ml_service._fold(q)):
            intent = base["intent"] = "interaction"
            base["intent_engine"] = cls["engine"] + "+rule"
    if intent == "out_of_scope":
        return {**base, "answer": "Cette question sort du cadre de MediScan (médicaments, allergies, interactions, scan d'ordonnance).", "safety": None}
    if intent == "scan_help":
        return {**base, "answer": SCAN_HELP[0], "safety": None, "sections": [{"title": "Aide de l'application (texte fixe, pas une source médicale)", "items": [{"text": t} for t in SCAN_HELP]}]}

    items, notes, eng = _resolve_entities(db, q)
    base["entities"] = [{"type": i["type"], "id": i["id"], "name": i["name"], "matched_text": i["matched_text"]} for i in items]
    base["entity_engine"] = eng
    if intent in ("biomedical_info", "scientific_explanation") and not items:
        return {**base, "answer": "MediScan ne contient pas de base d'articles médicaux ou scientifiques généraux : " + NO_INFO, "insufficient": True,
                "safety": None, "sections": []}
    if not items:
        return {**base, "answer": "Je n'ai pas identifié de médicament de la base dans votre question. " + " ".join(notes) +
                " Indiquez le nom (marque ou substance) tel qu'il figure sur la boîte.", "insufficient": True, "safety": None}

    sections, srcs, missing = [], [], []
    if intent == "interaction":
        meds = [{"product_id": i["id"]} if i["type"] == "product" else {"name": i["name"]} for i in items]
        res = medication_service.smart_analysis(db, user, meds, include_my_medications=len(items) == 1)
        inter = res["interactions"]
        if inter["interactions"]:
            sections.append({"title": "Interactions documentées", "items": [
                {"text": f"{x['substances'][0]} + {x['substances'][1]} : {x['level_label']}. {x['description'] or ''}".strip(),
                 "precautions": x.get("precautions"), "source": (x.get("source") or {}).get("name"), "country": x.get("country"),
                 "why": x["why"]} for x in inter["interactions"]]})
            srcs += [{"source": (x.get("source") or {}).get("name"), "country": x.get("country"), "fetched_at": x.get("fetched_at"),
                      "validation_status": x.get("validation_status"), "url": x.get("reference_url")} for x in inter["interactions"]]
        for d in inter["duplicates"]:
            sections.append({"title": "Doublon de substance", "items": [{"text": d["message"]}]})
        for p in inter["pairs"]:
            if p["status"] in ("insufficient_data", "no_documented_interaction"):
                sections.append({"title": f"{p['entities'][0]} / {p['entities'][1]}", "items": [{"text": p["note"]}]})
        if len(res["items"]) < 2 and not inter["pairs"]:
            sections.append({"title": "Comparaison", "items": [{"text": "Il faut au moins deux médicaments pour comparer ; ajoutez vos médicaments dans « Mes médicaments » ou citez-en un second."}]})
        base["analysis"] = {"max_level": inter["max_level"]}
        answer = (f"{len(inter['interactions'])} interaction(s) documentée(s) dans les sources importées. " if inter["interactions"]
                  else "Aucune interaction documentée n'a été trouvée dans les sources importées pour cette sélection ; cela ne prouve pas qu'il n'y en a pas. ")
        answer += "Ne modifiez pas votre traitement sans avis d'un médecin ou d'un pharmacien."
    elif intent == "allergy":
        meds = [{"product_id": i["id"]} if i["type"] == "product" else {"name": i["name"]} for i in items]
        res = medication_service.smart_analysis(db, user, meds)
        prof = allergy_service.get_profile(db, user)
        for c in res["items"]:
            ac = c["allergy_check"]
            sections.append({"title": f"Allergies — {c['name']}", "items": [{"text": ac.get("message") or ac.get("level"), "level": ac["level"],
                                                                           "findings": ac.get("findings", [])}]})
        answer = ("Résultat du croisement avec vos allergies déclarées (4 niveaux : confirmé, à vérifier, données insuffisantes, rien trouvé — « rien trouvé » ne signifie jamais « sans risque »). "
                  if prof else "Vous n'avez pas activé le profil de santé : aucune allergie n'a pu être croisée. Activez-le dans « Profil de santé ». ")
        answer += allergy_service.EMERGENCY
        srcs += [s for c in res["items"] for s in ([c.get("source")] if c.get("source") else [])]
    elif intent == "adverse_effect":
        sections, srcs, missing = _fact_blocks(db, items, ["side_effect", "precaution"], cache)
        answer = ("Effets indésirables et précautions tels qu'ils figurent dans les sources listées (texte repris, non réécrit). " if sections
                  else "Aucun effet indésirable n'est enregistré pour ce médicament : " + NO_INFO)
    elif intent == "drug_info":
        for it in items:
            if it["type"] == "product":
                card = ks.product_card(db, db.get(models.Product, it["id"]), cache)
                comp = ", ".join(f"{c['name']}{' ' + c['amount'] if c.get('amount') else ''}" for c in card["components"] if c["role"] == "active") or "composition active non renseignée"
                line = [f"{card['name']} ({card['country']}) — composition : {comp}.",
                        f"Forme : {card['form'] or 'non renseignée'} ; dosage : {card['strength'] or 'non renseigné'} ; fabricant : {card['manufacturer'] or 'non renseigné'}.",
                        f"Statut : {'générique' if card['is_generic'] else 'référence ou non précisé'}" + (f" ; délivrance : {card['rx_status']}" if card.get('rx_status') else "") + "."]
                sections.append({"title": card["name"], "items": [{"text": t} for t in line]})
                srcs.append({"source": (card.get("source") or {}).get("name"), "country": card.get("country"), "fetched_at": card.get("fetched_at"),
                             "validation_status": card.get("validation_status"), "url": (card.get("source") or {}).get("url")})
            else:
                sub = db.get(models.Substance, it["id"])
                prods = db.query(models.Product).join(models.ProductComponent).filter(models.ProductComponent.substance_id == sub.id, models.ProductComponent.role == "active",
                                                                                         models.Product.validation_status.in_(models.USABLE)).order_by(models.Product.country, models.Product.name).limit(15).all()
                sections.append({"title": f"Substance {sub.name}", "items": [{"text": f"{p.name} ({p.country})" + (f", {p.strength}" if p.strength else "")} for p in prods]
                                 or [{"text": "Aucun produit de la base ne contient cette substance."}]})
                srcs.append({"source": (ks.source_dict(db, sub.source_id, cache) or {}).get("name"), "country": sub.country, "fetched_at": None, "validation_status": sub.validation_status, "url": None})
        fb, fs, missing = _fact_blocks(db, items, ["indication", "contraindication"], cache)
        sections += fb
        srcs += fs
        answer = "Fiche issue de la base locale (composition, présentation) ; les rubriques ci-dessous n'apparaissent que si une source les a fournies."
    else:                                            # biomedical_info / scientific_explanation avec médicament cité
        fb, srcs, missing = _fact_blocks(db, items, ["indication", "precaution"], cache)
        sections = fb
        answer = ("Seules les informations documentées sur ce médicament sont disponibles ; MediScan n'a pas d'explication scientifique générale importée. " + (NO_INFO if not fb else ""))
    if missing:
        sections.append({"title": "Information non disponible", "items": [{"text": f"{m} : non disponible" } for m in missing] + [{"text": NO_INFO}]})
        base["insufficient"] = True
    if notes:
        sections.append({"title": "À préciser", "items": [{"text": n} for n in notes]})
    dedup, seen = [], set()
    for s in srcs:
        k = (s.get("source"), s.get("country"), s.get("url"))
        if s.get("source") and k not in seen:
            seen.add(k)
            dedup.append(s)
    return {**base, "answer": answer, "sections": sections, "sources": dedup, "safety": None}
