import re
from functools import lru_cache
from pathlib import Path
import unicodedata
import pandas as pd

from app.scheduler import qty_from_dose, times_per_day

ROOT = Path(__file__).resolve().parents[2]
DRUGS = ROOT / "data" / "drugs" / "drugs_v1.csv"
INTER = ROOT / "data" / "interactions" / "interactions_v1.csv"
# minéraux, millepertuis et vitamine A avec certains médicaments : niveaux de l'ANSM (Thésaurus de septembre 2023)
INTER_COMPLEMENTS = ROOT / "data" / "interactions" / "interactions_complements_v1.csv"
SUIVIS_COMPLEMENTS = ("millepertuis", "potassium", "fer", "calcium", "zinc", "vitamine a")

NIVEAU = {"majeure": "danger", "modérée": "attention", "mineure": "info"}
ORDRE = {"danger": 0, "attention": 1, "info": 2}


def _low(s):
    return str(s).strip().lower()


def alerte(niveau, type_, medicaments, message):
    return {"niveau": niveau, "type": type_, "medicaments": medicaments, "message": message}


@lru_cache(maxsize=1)
def load_data():
    drugs = pd.read_csv(DRUGS, encoding="utf-8")
    drugs["dci"] = drugs["dci"].map(_low)
    by_name = {r["brand_name"]: r for r in drugs.to_dict("records")}
    inter = pd.read_csv(INTER, encoding="utf-8")
    pairs, dci_with_data = {}, set()
    for r in inter.itertuples():
        a, b = _low(r.dci_a), _low(r.dci_b)
        pairs[frozenset((a, b))] = (_low(r.severity), r.message)
        dci_with_data.update((a, b))
    return by_name, pairs, dci_with_data


@lru_cache(maxsize=1)
def load_complements():
    """Paires complément / médicament. Séparées de `load_data` : une substance connue ICI seulement n'a pas été contrôlée avec
    les autres médicaments, elle ne compte donc jamais comme « substance avec données »."""
    if not INTER_COMPLEMENTS.is_file():
        return {}
    return {frozenset((_low(r.dci_a), _low(r.dci_b))): (_low(r.severity), r.message)
            for r in pd.read_csv(INTER_COMPLEMENTS, encoding="utf-8").itertuples()}


def _controle_partiel(nom, m, dci_with_data):
    """Message d'un produit hors catalogue dont les substances sont connues : ce qui a été contrôlé, et ce qui ne l'a pas été."""
    subs, sans = m["substances"], list(m.get("sans_donnees") or [])
    if m.get("complement"):
        vus = [s for s in subs if s in SUIVIS_COMPLEMENTS]
        return alerte("attention", "controle_partiel", [nom],
                      f"Complément alimentaire contenant : {', '.join(vus)}. MediScan a seulement contrôlé ces ingrédients avec vos médicaments. "
                      "Les autres ingrédients et les doses n'ont PAS été vérifiés : montrez la boîte à un pharmacien.")
    avec = [s for s in subs if s in dci_with_data]
    sans += [s for s in subs if s not in dci_with_data]
    if not avec:
        return None
    txt = f"Interactions contrôlées à partir de la substance : {', '.join(avec)} (source : {m.get('origine') or 'composition enregistrée'})."
    if sans:
        txt += f" Aucune donnée pour : {', '.join(sans)}."
    return alerte("attention" if sans else "info", "controle_partiel", [nom],
                  txt + " Les doses maximales de ce produit n'ont PAS été vérifiées : demandez à un pharmacien.")


def strength_mg(strength):
    """'500mg' -> 500 ; '1g' -> 1000 ; '100µg' -> 0.1 ; illisible -> None."""
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(mg|µg|mcg|ug|g)\b", str(strength).lower())
    if not m:
        return None
    val = float(m.group(1).replace(",", "."))
    unit = m.group(2)
    if unit == "g":
        return val * 1000
    if unit in ("µg", "mcg", "ug"):
        return val / 1000
    return val


def analyze(meds, patient=None):
    """meds : liste de dicts {nom, dose, frequence, duree, a_confirmer, note} (sortie de l'extraction).
    patient : dict optionnel, par exemple {"allergies": ["pénicilline"]}.
    Renvoie {"alertes": [...], "niveau_max": ...}."""
    by_name, pairs, dci_with_data = load_data()
    pairs = {**load_complements(), **pairs}
    patient = patient or {}
    alertes, known = [], []

    for m in meds:
        nom = m.get("nom")
        if nom and nom not in by_name:
            # nom donné mais hors base (complément alimentaire, produit personnel...) : on ne dit PAS « non reconnu », on dit
            # clairement que rien n'a été vérifié. Si sa composition officielle est connue, ses SUBSTANCES sont contrôlées.
            subs = m.get("substances") or []
            partiel = _controle_partiel(nom, m, dci_with_data) if subs else None
            known += [(nom, {"dci": _low(s), "strength": None, "max_daily_mg": None, "hors_base": True}, m) for s in subs]
            alertes.append(partiel or alerte("attention", "non_verifie", [nom],
                                  "Produit absent de la base de MediScan (complément alimentaire, produit personnel...) : ses "
                                  "interactions et ses doses maximales n'ont PAS été vérifiées. Demandez conseil à un pharmacien."))
            continue
        if not nom:
            lu = m.get("nom_lu") or "?"
            alertes.append(alerte("attention", "a_confirmer", [lu],
                                  "Médicament non reconnu : le patient doit confirmer le nom."))
            continue
        if m.get("a_confirmer"):
            alertes.append(alerte("attention", "a_confirmer", [nom],
                                  m.get("note") or "À vérifier avec l'ordonnance."))
        known.append((nom, by_name[nom], m))

    # regroupement par substance active
    by_dci = {}
    for nom, row, m in known:
        by_dci.setdefault(row["dci"], []).append((nom, row, m))

    # 1. doublons
    for dci, items in by_dci.items():
        if len(items) > 1:
            noms = [i[0] for i in items]
            if dci in SUIVIS_COMPLEMENTS:
                alertes.append(alerte("attention", "doublon", noms, f"{' et '.join(noms)} contiennent le même ingrédient ({dci}) : les quantités s'ajoutent. "
                                                                    "Demandez à un pharmacien si le total convient."))
                continue
            alertes.append(alerte("danger", "doublon", noms,
                                  f"{' et '.join(noms)} contiennent la même substance active ({dci}) : "
                                  "risque de surdosage. Contactez un pharmacien."))

    # 2. interactions entre substances actives
    dcis = list(by_dci)
    for i, a in enumerate(dcis):
        for b in dcis[i + 1:]:
            hit = pairs.get(frozenset((a, b)))
            if not hit:
                continue
            sev, msg = hit
            niveau = NIVEAU.get(sev, "attention")
            noms = list(dict.fromkeys([n for n, _, _ in by_dci[a]] + [n for n, _, _ in by_dci[b]]))
            if len(noms) < 2:                 # deux substances d'un même produit : association voulue par le fabricant
                continue
            txt = msg.rstrip(" .") + "." + (" Contactez un pharmacien avant la prise." if niveau == "danger" else "")
            alertes.append(alerte(niveau, "interaction", noms, txt))

    # 3. substances sans aucune donnée d'interaction dans la base
    for dci, items in by_dci.items():
        if dci not in dci_with_data and not all(r.get("hors_base") for _, r, _ in items):   # hors base : déjà dit dans son propre message
            alertes.append(alerte("info", "pas_de_donnees", [i[0] for i in items],
                                  f"Aucune interaction connue dans notre base pour {dci} : "
                                  "vérifiez avec un pharmacien (absence de données, pas absence de risque)."))

    # 4. dose maximale journalière (somme par substance active)
    for dci, items in by_dci.items():
        max_mg = next((r["max_daily_mg"] for _, r, _ in items if pd.notna(r["max_daily_mg"])), None)
        if max_mg is None:
            continue
        total, complet = 0.0, True
        for nom, row, m in items:
            q, t, s = qty_from_dose(m.get("dose")), times_per_day(m.get("frequence")), strength_mg(row["strength"])
            if None in (q, t, s):
                complet = False
                continue
            total += q * t * s
        noms = [i[0] for i in items]
        if not complet and total <= float(max_mg):
            alertes.append(alerte("info", "dose_non_verifiable", noms,
                                  f"Dose journalière de {dci} non vérifiable (dose, fréquence ou dosage inconnu)."))
        elif total > float(max_mg):
            alertes.append(alerte("danger", "dose_max", noms,
                                  f"Dose journalière estimée de {dci} : {'au moins ' if not complet else ''}{total:g} mg, supérieure au maximum "
                                  f"de {float(max_mg):g} mg. Contactez un pharmacien ou un médecin."))

    # 5. allergies déclarées par le patient (substance active ou nom commercial, accents ignorés)
    allergies = {_strip(a) for a in patient.get("allergies", []) if str(a).strip()}
    for nom, row in by_name.items():
        if _strip(nom).split(" ")[0] in allergies:  # ex. « Clamoxyl » -> amoxicilline
            allergies.add(_strip(row["dci"]))
    for dci, items in by_dci.items():
        if _strip(dci) in allergies:
            alertes.append(alerte("danger", "allergie", [i[0] for i in items],
                                  f"Le patient a déclaré une allergie à {dci}."))

    alertes.sort(key=lambda a: ORDRE[a["niveau"]])
    niveau_max = alertes[0]["niveau"] if alertes else "aucun"
    return {"alertes": alertes, "niveau_max": niveau_max}

def _strip(s):
    """Minuscules sans accents : 'Ibuprofène' -> 'ibuprofene'."""
    s = unicodedata.normalize("NFD", str(s).lower().strip())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


if __name__ == "__main__":
    from app.scheduler import build_schedule, prises_du_jour

    def med(nom, dose="1 comprimé", freq="1 fois/jour", duree="5 jours"):
        return {"nom": nom, "dose": dose, "frequence": freq, "duree": duree, "a_confirmer": False}

    ordonnance = [
        med("Doliprane 1000mg", freq="3 fois/jour"),
        med("Efferalgan 500mg", freq="3 fois/jour"),
        med("Coumadine 5mg", freq="le soir", duree="14 jours"),
        med("Advil 400mg", freq="2 fois/jour", duree="7 jours"),
        med("Spasfon 80mg", freq="matin et soir", duree="3 jours"),
    ]
    res = analyze(ordonnance, {"allergies": []})
    print("Niveau maximal :", res["niveau_max"])
    for a in res["alertes"]:
        print(f"[{a['niveau'].upper():9}] {a['type']:18} {a['medicaments']}\n            {a['message']}")

    prises, rest = build_schedule(ordonnance)
    print(f"\nPlanning : {len(prises)} prises au total, {len(rest)} médicament(s) non planifié(s)")
    for p in prises_du_jour(prises):
        print(f"  {p['heure']}  {p['medicament']}  ({p['dose']})")