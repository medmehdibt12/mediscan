"""Produits hors catalogue : interactions contrôlées par substance, et compléments alimentaires déclarés (Compl'Alim)."""
import csv
import json

import pytest
from conftest import add_meds, register

from app import models
from app.connectors import complalim
from app.database import SessionLocal
from app.rules import INTER_COMPLEMENTS, SUIVIS_COMPLEMENTS, analyze, load_data
from app.services import knowledge_service as ks
from app.services import substances as sb

COLS = ["id", "teleicare_id", "decision", "date_decision", "date_retrait", "nom_commercial", "marque", "forme_galenique", "mises_en_garde", "facteurs_risques",
        "plantes", "ingredients_inactifs", "micro_organismes", "additifs", "nutriments", "autres_ingredients_actifs", "substances"]


def ligne(i, nom, marque="", **k):
    j = lambda v: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)          # noqa: E731
    return {"id": i, "decision": "Commercialisation possible", "date_decision": "2025-10-01", "nom_commercial": nom, "marque": marque,
            **{c: "[]" for c in COLS if c in ("plantes", "nutriments", "substances", "autres_ingredients_actifs", "micro_organismes", "ingredients_inactifs", "additifs")},
            **{c: j(v) for c, v in k.items()}}


def fichier(tmp_path, lignes, cols=COLS):
    """Même écriture que l'export officiel : « ; », BOM, guillemets doublés, échappement « \\ »."""
    p = tmp_path / "declarations.csv"
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, cols, delimiter=";", quoting=csv.QUOTE_NONNUMERIC, escapechar="\\", extrasaction="ignore")
        w.writeheader()
        w.writerows(lignes)
    return p


LIGNES = [
    ligne(1, "Humeur \"Calme\" ; nuit", "Labo Essai", plantes=[{"nom": "Hypericum perforatum L.", "partie": "Sommité"}], mises_en_garde="Ne pas dépasser la dose; \"avis\" médical."),
    ligne(2, "Tonus Fer", "Labo Essai", nutriments=["Bisglycinate de fer"], substances=[{"nom": "Fer", "quantité_par_djr": 14, "unite": "mg"}], facteurs_risques=["Grossesse"]),
    ligne(3, "Vitamine B5", "Autre", nutriments=["Pantothénate de calcium"]),
    ligne(4, "Refusé", decision="Commercialisation refusée"),
    ligne(5, "Retiré", date_retrait="2025-11-01"),
    ligne(6, "Cassé", nutriments="[{abc"),
    ligne(2, "Tonus Fer (double)"),
]


@pytest.fixture
def complements(client, tmp_path):
    with SessionLocal() as db:
        return complalim.import_csv(db, fichier(tmp_path, LIGNES))


# ---------- substances ----------

@pytest.mark.parametrize("nom,attendu", [
    ("ÉSOMÉPRAZOLE MAGNÉSIQUE TRIHYDRATÉ", "ésoméprazole"), ("ESOMEPRASOLE MAGNESIUM TRIHYDRATE", "ésoméprazole"), ("AMLODIPINE (BÉSILATE D')", "amlodipine"),
    ("CHLORHYDRATE DE METFORMINE", "metformine"), ("LOSARTAN POTASSIQUE", "losartan"), ("ATORVASTATINE CALCIQUE TRIHYDRATEE", "atorvastatine"),
    ("POTASSIUM (CHLORURE DE)", "potassium"), ("SULFATE FERREUX", "fer"), ("Vitamine A", "vitamine a"),
    ("CLAVULANATE DE POTASSIUM", None), ("FOLINATE DE CALCIUM", None), ("METHYLPREDNISOLONE", None), ("oxomémazine", None), ("OXYDE DE ZINC", None), ("", None)])
def test_nom_officiel_vers_substance_connue(nom, attendu):
    assert sb.canonique(nom) == attendu


def test_decouper_une_composition():
    assert sb.decouper("AMOXICILLINE + CLAVULANATE DE POTASSIUM") == ["AMOXICILLINE", "CLAVULANATE DE POTASSIUM"]
    assert sb.decouper("oxomémazine 0,33 mg/ml, guaifénésine") == ["oxomémazine", "guaifénésine"]


def test_ingredients_suivis_sans_les_mineraux_porteurs():
    assert sb.suivis_dans(["Pantothénate de calcium", "Iodure de potassium", "Lactoferrine", "Bêta-carotène"]) == []
    assert set(sb.suivis_dans(["Hypericum perforatum L.", "Citrate de zinc", "Vitamine A"])) == {"millepertuis", "zinc", "vitamine a"}


# ---------- règles ----------

def med(nom, **k):
    return {"nom": nom, "dose": "1 comprimé", "frequence": "1 fois/jour", "duree": "5 jours", "a_confirmer": False, **k}


def types(res):
    return [a["type"] for a in res["alertes"]]


def test_doublon_et_interaction_retrouves_par_substance():
    aug = med("Augmentin", substances=["amoxicilline"], sans_donnees=["clavulanate de potassium"], origine="ANMPS")
    r = analyze([aug, med("Clamoxyl 1g")])
    assert next(a for a in r["alertes"] if a["type"] == "doublon")["niveau"] == "danger"
    a = next(a for a in r["alertes"] if a["type"] == "controle_partiel")
    assert "amoxicilline" in a["message"] and "clavulanate" in a["message"] and "PAS été vérifiées" in a["message"]
    r = analyze([med("Dafalgan", substances=["paracétamol"]), med("Doliprane 1000mg", frequence="6 fois/jour")])
    assert "doublon" in types(r) and any(a["type"] == "dose_max" and "au moins" in a["message"] for a in r["alertes"])      # 6 g déjà dépassés


def test_allergie_retrouvee_par_substance():
    r = analyze([med("Augmentin", substances=["amoxicilline"])], {"allergies": ["amoxicilline"]})
    assert "allergie" in types(r)


def test_substances_sans_donnees_restent_non_verifiees():
    r = analyze([med("Toplexil", substances=[], sans_donnees=["oxomémazine"])])
    assert types(r) == ["non_verifie"]
    r = analyze([med("Isoptine", substances=["vérapamil"])])                 # connue seulement face au millepertuis : pas un contrôle
    assert "non_verifie" in types(r) and "controle_partiel" not in types(r)


def test_deux_substances_du_meme_produit_ne_font_pas_une_alerte():
    assert "interaction" not in types(analyze([med("X", substances=["fer", "zinc"], complement=True)]))


def test_table_complements_sourcee():
    rows = list(csv.DictReader(INTER_COMPLEMENTS.open(encoding="utf-8")))
    niveaux = {"Contre-indication": "majeure", "Association déconseillée": "majeure", "Précaution d'emploi": "modérée", "À prendre en compte": "mineure"}
    assert len({frozenset((r["dci_a"], r["dci_b"])) for r in rows}) == len(rows)
    for r in rows:
        assert r["source"].startswith("ANSM") and r["severity"] == niveaux[r["niveau_source"]] and r["message"].startswith(r["niveau_source"])
        assert r["dci_a"] in SUIVIS_COMPLEMENTS
    assert not {frozenset((r["dci_a"], r["dci_b"])) for r in rows} & set(load_data()[1])       # ne remplace aucune paire existante


# ---------- composition trouvée dans les répertoires officiels ----------

def produit(db, nom, subs, ext):
    src = ks.ensure_source(db, "anmps_generiques_2024")
    p = models.Product(name=nom, key=ks.key(nom), source_id=src.id, external_id=ext, country="TN", reliability="official", validation_status="imported")
    db.add(p)
    db.flush()
    for s in subs:
        db.add(models.ProductComponent(product_id=p.id, role="active", name=s, name_key=ks.key(s), source_id=src.id))


def traitement(client, auth, nom, dci=None):
    uid = client.get("/auth/me", headers=auth).json()["id"]
    with SessionLocal() as db:
        db.add(models.UserMedication(user_id=uid, drug_name=nom, dci=(dci or nom).lower(), catalog_status="personnel"))
        db.commit()


def test_marque_officielle_controlee(client, auth):
    with SessionLocal() as db:
        produit(db, "AUGMENTIN 1g/125mg Poudre", ["amoxicilline", "clavulanate de potassium"], "t1")
        produit(db, "AUGMENTIN ENFANT 500 mg/62.5 mg", ["amoxicilline", "clavulanate de potassium"], "t2")
        db.commit()
    traitement(client, auth, "Augmentin")
    add_meds(client, auth, [("Clamoxyl 1g", "1 comprimé", "2 fois/jour", "5 jours", "2026-12-23")])
    m = next(x for x in client.get("/medications", headers=auth).json() if x["drug_name"] == "Augmentin")
    assert m["verifie"] is False and m["controle"] == "partiel" and m["substances"] == ["amoxicilline"]
    r = client.get("/interactions/analysis", headers=auth).json()
    assert "doublon" in types(r) and r["produits_non_verifies"] == [] and r["controles_par_substance"] == ["Augmentin"]


def test_marque_a_compositions_differentes_reste_non_verifiee(client, auth):
    with SessionLocal() as db:
        produit(db, "RHUMEX jour", ["paracetamol"], "t1")
        produit(db, "RHUMEX nuit", ["ibuprofene"], "t2")
        db.commit()
    traitement(client, auth, "Rhumex")
    assert client.get("/medications", headers=auth).json()[0]["controle"] == "aucun"
    assert client.get("/interactions/analysis", headers=auth).json()["produits_non_verifies"] == ["Rhumex"]


def test_composition_enregistree_utilisee(client, auth):
    traitement(client, auth, "Inexium 40mg", "ésoméprazole magnésique trihydraté")
    assert client.get("/medications", headers=auth).json()[0]["controle"] == "substance"


# ---------- compléments ----------

def test_import_complalim(complements):
    assert complements["imported"] == 4 and complements["skipped_not_sold"] == 2 and complements["duplicate_id"] == 1 and complements["unreadable_composition"] == 1
    with SessionLocal() as db:
        s = {x.ref: x for x in db.query(models.Supplement)}
        assert s["complalim:1"].name == 'Humeur "Calme" ; nuit' and s["complalim:1"].substances == ["millepertuis"] and '"avis"' in s["complalim:1"].warnings
        assert s["complalim:2"].actives == ["Fer", "Bisglycinate de fer"] and s["complalim:2"].risk_groups == "Grossesse"
        assert s["complalim:3"].substances == [] and s["complalim:6"].actives is None


def test_reimport_remplace_et_mauvais_fichier_conserve(complements, tmp_path):
    with SessionLocal() as db:
        assert complalim.import_csv(db, fichier(tmp_path, LIGNES))["imported"] == 4 and db.query(models.Supplement).count() == 4
        with pytest.raises(ValueError):
            complalim.import_csv(db, fichier(tmp_path, LIGNES, ["id", "nom_commercial"]))
        with pytest.raises(ValueError):
            complalim.import_csv(db, fichier(tmp_path, [LIGNES[3]]))
    with SessionLocal() as db:
        assert db.query(models.Supplement).count() == 4


def test_recherche(client, auth, complements):
    r = client.get("/products/complements", params={"q": "essai FER"}, headers=auth).json()
    assert r["available"] and [x["ref"] for x in r["results"]] == ["complalim:2"]
    assert client.get("/products/complements", params={"q": "%%%"}, headers=auth).json()["results"] == []
    assert client.get("/products/complements", params={"q": "fer"}).status_code == 401


def test_recherche_sans_liste_installee(client, auth):
    assert client.get("/products/complements", params={"q": "fer"}, headers=auth).json()["available"] is False


def test_millepertuis_et_anticoagulant_de_bout_en_bout(client, auth, complements):
    add_meds(client, auth, [("Coumadine 5mg", "1 comprimé", "le soir", "14 jours", "2026-12-23")])
    p = client.post("/products", json={"name": "peu importe", "complement_ref": "complalim:1"}, headers=auth)
    assert p.status_code == 201 and p.json()["officiel"] is True and p.json()["name"].startswith("Humeur") and p.json()["verifie"] is False
    pid = p.json()["id"]
    assert client.post(f"/products/{pid}/prendre", headers=auth).status_code == 201
    assert client.post(f"/products/{pid}/prendre", headers=auth).status_code == 409
    r = client.get("/interactions/analysis", headers=auth).json()
    a = next(x for x in r["alertes"] if x["type"] == "interaction")
    assert a["niveau"] == "danger" and "Contre-indication (ANSM)" in a["message"] and "warfarine" in a["message"]
    assert any(i["important"] for i in client.get("/notifications", headers=auth).json()["items"] if i["kind"] == "alerte")
    g = client.get("/interactions/graph", headers=auth).json()
    assert [(e["source"], e["target"], e["level"]) for e in g["edges"]] == [("millepertuis", "warfarine", "danger")]
    assert not [i for i in client.get("/notifications", headers=auth).json()["items"] if "seulement contrôlé" in i["message"]]
    # le produit d'un autre compte est inaccessible
    assert client.post(f"/products/{pid}/prendre", headers=register(client, "b@test.fr")).status_code == 404
    assert client.post("/products", json={"name": "xx", "complement_ref": "complalim:999"}, headers=auth).status_code == 404


def test_complement_sans_ingredient_suivi_reste_non_verifie(client, auth, complements):
    pid = client.post("/products", json={"name": "xx", "complement_ref": "complalim:3"}, headers=auth).json()["id"]
    client.post(f"/products/{pid}/prendre", headers=auth)
    r = client.get("/interactions/analysis", headers=auth).json()
    assert types(r) == ["non_verifie"] and len(r["produits_non_verifies"]) == 1
