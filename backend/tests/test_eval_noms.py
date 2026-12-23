"""Mesure de la lecture des noms : erreur par caractère de chaque moteur sur la zone qui approche le mieux le nom attendu."""
from tools import eval_noms


def _z(trocr, easy, kind="texte"):
    return {"box": [0, 0, 10, 10], "kind": kind, "trocr": {"text": trocr, "conf": .9}, "easyocr": {"text": easy, "conf": .9}}


def test_cer_nom_exact_et_nom_abime():
    assert eval_noms.cer("Doliprane", "Doliprane 1000mg") == 0
    assert 0 < eval_noms.cer("Dolipran", "Doliprane") < 0.2
    assert eval_noms.cer("xyz", "Doliprane") == 1.0


def test_choisit_la_zone_qui_ressemble_au_nom_et_mesure_chaque_moteur():
    zones = [_z("Cabinet Santé", "Cabinet Santé"), _z("Doliprane 1000 mg", "Dolipran 1000"), _z("1 cp 3 fois/jour", "1 cp 3 fois/jour")]
    lignes = eval_noms.mesurer({"a.png": [{"medicament": "Doliprane"}]}, {"a.png": zones}, manuscrites={"a"})
    l = lignes[0]
    assert l["zone"] == 1 and l["ecriture"] == "manuscrite"
    assert l["cer_trocr"] == 0 and l["cer_easyocr"] > 0


def test_zone_non_texte_ignoree_et_resume():
    zones = [_z("Doliprane", "Doliprane", kind="non_texte")]
    lignes = eval_noms.mesurer({"b.png": [{"medicament": "Doliprane"}]}, {"b.png": zones})
    assert lignes[0]["zone"] is None
    r = eval_noms.resumer(lignes)
    assert r["imprimee"]["zone_trouvee"] == 0 and r["toutes"]["n"] == 1


def test_nom_propose_quand_la_lecture_est_proche():
    zones = [_z("Toplnil 5 mg", "Toplaalee")]
    l = eval_noms.mesurer({"c.png": [{"medicament": "Toplexil"}]}, {"c.png": zones})[0]
    assert l["zone"] == 0 and l["cer_trocr"] < l["cer_easyocr"]
