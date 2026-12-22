"""Extraction : reconnaissance du médicament, dose / fréquence / durée.
Cas tirés de l'ordonnance de démonstration et des erreurs relevées par tools/eval_extraction.py."""
import pytest
from sqlalchemy.orm import Session

from app import extraction as X
from app import models, seed
from app.database import engine
from app.services.ocr_fusion import fuse

ORDO = [
    "– AMOXICILLINE 500 mg, CLAMOXYL 500 mg , 2 gélules matin et soir. QSP 8 jours",
    "– LOSEC 20 mg, 1 gélule le matin pendant 1 mois. AR 3 fois, NS",
]


def one(line):
    out = X.extract_all([line])
    assert len(out) == 1, out
    return out[0]


def test_ordonnance_demo_losec_et_clamoxyl_connus():
    assert one(ORDO[1])["nom"] == "Losec 20mg"
    e = one(ORDO[0])
    assert e["nom"] == "Clamoxyl 500mg" and not e["a_confirmer"]
    assert (e["dose"], e["frequence"], e["duree"]) == ("2 gélules", "matin et soir", "8 jours")


def test_dci_et_marque_sur_la_meme_ligne_fusionnes():
    assert "même substance" in one(ORDO[0])["note"].lower()


def test_deux_marques_meme_substance_restent_separees():
    """Doliprane + Efferalgan = deux produits au paracétamol : jamais fusionnés (double prise à signaler)."""
    out = X.extract_all(["DOLIPRANE 1000mg + EFFERALGAN 500mg : 1 comprimé matin et soir pendant 5 jours"])
    assert {e["nom"] for e in out} == {"Doliprane 1000mg", "Efferalgan 500mg"} and len(out) == 2
    assert all(e["a_confirmer"] for e in out)


@pytest.mark.parametrize("texte,attendu", [
    ("Levamlodipine 200mg : 1 comprimé 1x/jour pendant 2j", "Levamlodipine 200mg"),
    ("Methylprednisolone 500mg : 3 comprimés 1/j pendant 38 j", "Methylprednisolone 500mg"),
    ("Dihydrocodeine : 3 comprimés matin/soir pendant 10 mois", "Dihydrocodeine 5mg"),
    ("Cétirizine : prendre 1 cp 1x/jour pendant 9 mois", "Cétirizine 10mg"),
    ("Amlodipine : prendre 2 cp matin midi soir pendant 43 j", "Amlodipine 5mg"),
])
def test_un_nom_contenu_dans_un_autre_n_est_pas_confondu(texte, attendu):
    """Levamlodipine ≠ Amlodipine, Méthylprednisolone ≠ Prednisolone : médicaments différents."""
    nom = one(texte)["nom"]
    assert nom == attendu or nom in X.LEXIQUE_SEUL


def test_dosage_non_ecrit_plusieurs_possibles_demande_confirmation():
    e = one("Clamoxyl : prendre 2 gélules le matin et le soir pendant 20j")
    assert e["a_confirmer"] and "plusieurs possibles" in e["note"]


def test_chiffres_parasites_ne_fabriquent_pas_un_dosage():
    assert X.strength_digits("clamoxyl500maoalulosmorin0tsoi", "clamoxyl") == "500"
    e = one("AKOXICILUINE 500 mg, CLAMOXYL 500 ma oalulos morin 0t soi")
    assert e["nom"] == "Clamoxyl 500mg" and "500011" not in (e.get("note") or "")


@pytest.mark.parametrize("texte,freq", [
    ("1 cp 1/j pendant 5 j", "1 fois/jour"), ("2 gél. 2x/jour pendant 5 j", "2 fois/jour"),
    ("3 sach. 3/j", "3 fois/jour"), ("1 cp x2/j", "2 fois/jour"),
    ("1 cp au réveil", "le matin"), ("1 cp au coucher", "le soir"),
    ("2 cp matin midi soir", "3 fois/jour"), ("2 cp matin, midi et soir", "3 fois/jour"),
    ("1 cp le matin et le soir", "matin et soir"), ("1 gél. matin/soir", "matin et soir"),
    ("1 cp le matin", "le matin"), ("1 cp le soir", "le soir"),
])
def test_formes_de_frequence(texte, freq):
    assert X.parse_freq(texte) == freq


@pytest.mark.parametrize("texte,duree", [
    ("pendant 12 jrs", "12 jours"), ("pendant 5 sem.", "5 semaines"), ("QSP 16 j", "16 jours"),
    ("pendant 3 mois", "3 mois"), ("pendant 2 semaines", "2 semaines"),
])
def test_formes_de_duree(texte, duree):
    assert X.parse_duree(texte) == duree


@pytest.mark.parametrize("texte,dose", [
    ("1 gél.", "1 gélule"), ("2 gél.", "2 gélules"), ("2 sach.", "2 sachets"),
    ("2 bouff.", "2 bouffées"), ("3 comprimés", "3 comprimés"), ("1 cp", "1 comprimé"),
])
def test_formes_de_dose(texte, dose):
    assert X.parse_dose(texte) == dose


def test_nom_du_lexique_reconnu_mais_non_confirmable():
    """Nom vu à l'entraînement de l'OCR mais absent de la base : reconnu, signalé, jamais confirmé d'office."""
    e = one("DROPERIDOL 40MG : 2 comprimés, x2/j, 5 jours")
    assert e["nom"] in X.LEXIQUE_SEUL
    item = fuse([{"box": [0, 0, 9, 9], "kind": "texte", "trocr": None,
                  "easyocr": {"text": "DROPERIDOL 40MG : 2 comprimés, x2/j, 5 jours", "conf": 0.9}}])[0]
    assert item["nom"] is None and item["a_confirmer"] and item["fields"]["nom"]["status"] == "hors_base"
    assert "absent de la base" in item["note"] and "interactions" in item["note"]


def test_nom_inconnu_reste_inconnu():
    """Lactibiane n'est ni au catalogue ni dans le vocabulaire : on ne devine rien."""
    e = one("– LACTIBIANE, 1 sachet dans un verre d'eau le matin pendant 10 jours.")
    assert e["nom"] is None and e["a_confirmer"]


def test_seed_ajoute_les_medicaments_manquants_sans_doublon(client):
    with Session(engine) as db:
        db.query(models.Drug).filter(models.Drug.brand_name.in_(["Losec 20mg", "Clamoxyl 500mg"])).delete()
        db.commit()
        avant = db.query(models.Drug).count()
    seed.run()
    seed.run()   # idempotent
    with Session(engine) as db:
        assert db.query(models.Drug).count() == avant + 2
        losec = db.query(models.Drug).filter_by(brand_name="Losec 20mg").one()
        assert losec.dci == "oméprazole"


def test_export_corrections_texte_seulement(client, auth, fake_ocr, tmp_path):
    from conftest import png_bytes
    r = client.post("/scans", headers=auth, files={"file": ("o.png", png_bytes(), "image/png")})
    assert r.status_code in (200, 201), r.text
    scan = r.json()
    item = scan["items"][0]
    client.patch(f"/scans/{scan['id']}/items/{item['id']}", headers=auth, json={"dose": "9 comprimés"})
    from tools.export_corrections import COLS, rows
    with Session(engine) as db:
        out = list(rows(db, confirmed_only=False))
    assert len(out) == 1 and out[0]["dose_corrige"] == "9 comprimés"
    assert not {"user_id", "email", "image"} & set(COLS)
