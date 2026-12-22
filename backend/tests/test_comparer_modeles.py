"""Règles d'acceptation d'un modèle candidat (tools.comparer_modeles) : fixées avant l'entraînement, testées ici."""
import copy
import csv
import json

from tools import comparer_modeles as cm

REAL = {"medicaments_attendus": 20, "medicaments_retrouves": 20, "medicaments_en_trop": 0, "erreurs_silencieuses_total": 0,
        "champs": {"dosage": {"exact": 0.9}, "posologie": {"exact": 0.65}, "frequence": {"exact": 0.85}, "duree": {"exact": 0.9}}}
DATASET = {"splits": {"test": {"cer": 0.037, "nombres": 0.946, "unites": 0.972},
                      "test_unseen": {"cer": 0.045, "nombres": 0.917, "unites": 0.995}}}
ECRITURE = {"splits": {"val": {"cer": 0.604, "nombres": 0.111}}}


def _ecrire(d, real=REAL, dataset=DATASET, ecriture=ECRITURE, imprimes=12, cer_manus=0.079):
    (d / "dataset_v2").mkdir(parents=True)
    (d / "ecriture").mkdir()
    (d / "eval_real_resume.json").write_text(json.dumps(real), encoding="utf-8")
    (d / "dataset_v2" / "resume.json").write_text(json.dumps(dataset), encoding="utf-8")
    (d / "ecriture" / "resume.json").write_text(json.dumps(ecriture), encoding="utf-8")
    with open(d / "eval_noms.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["image", "ecriture", "cer_trocr"])
        w.writeheader()
        for i in range(12):
            w.writerow({"image": f"i{i}", "ecriture": "imprimee", "cer_trocr": 0.0 if i < imprimes else 0.2})
        for i in range(8):
            w.writerow({"image": f"m{i}", "ecriture": "manuscrite", "cer_trocr": cer_manus})


def _mod(base, **chg):
    x = copy.deepcopy(base)
    for k, v in chg.items():
        x[k] = v
    return x


def _verdict(tmp_path, apres_kw, ecriture_apres=None):
    _ecrire(tmp_path / "a")
    _ecrire(tmp_path / "b", ecriture=ecriture_apres or {"splits": {"val": {"cer": 0.25, "nombres": 0.6}}}, **apres_kw)
    return cm.comparer(tmp_path / "a", tmp_path / "b")


def test_amelioration_sans_regression_mais_sans_serie_T(tmp_path):
    r = _verdict(tmp_path, {})
    assert r["verdict"].startswith("NON VALIDÉ") and not r["serie_T_mesuree"]
    assert all(x["ok"] for x in r["barrieres"] + r["ameliorations"])


def test_accepte_avec_serie_T(tmp_path):
    avant = {"splits": {"val": {"cer": 0.604, "nombres": 0.1}, "test": {"cer": 0.7, "nombres": 0.1}}}
    apres = {"splits": {"val": {"cer": 0.25, "nombres": 0.6}, "test": {"cer": 0.4, "nombres": 0.4}}}
    _ecrire(tmp_path / "a", ecriture=avant)
    _ecrire(tmp_path / "b", ecriture=apres)
    assert cm.comparer(tmp_path / "a", tmp_path / "b")["verdict"].startswith("ACCEPTÉ")


def test_erreur_silencieuse_refuse(tmp_path):
    r = _verdict(tmp_path, {"real": _mod(REAL, erreurs_silencieuses_total=1)})
    assert r["verdict"].startswith("REFUSÉ")
    assert any(not x["ok"] and "silencieuses" in x["controle"] for x in r["barrieres"])


def test_champ_eval_real_qui_baisse_refuse(tmp_path):
    pire = copy.deepcopy(REAL)
    pire["champs"]["dosage"]["exact"] = 0.85
    assert _verdict(tmp_path, {"real": pire})["verdict"].startswith("REFUSÉ")


def test_medicament_perdu_ou_en_trop_refuse(tmp_path):
    assert _verdict(tmp_path / "x", {"real": _mod(REAL, medicaments_retrouves=19)})["verdict"].startswith("REFUSÉ")
    assert _verdict(tmp_path / "y", {"real": _mod(REAL, medicaments_en_trop=1)})["verdict"].startswith("REFUSÉ")


def test_nom_imprime_mal_lu_refuse(tmp_path):
    assert _verdict(tmp_path, {"imprimes": 11})["verdict"].startswith("REFUSÉ")


def test_dataset_v2_degrade_refuse(tmp_path):
    pire = copy.deepcopy(DATASET)
    pire["splits"]["test"]["cer"] = 0.045                      # +0,008 > 0,005
    assert _verdict(tmp_path / "x", {"dataset": pire})["verdict"].startswith("REFUSÉ")
    pire2 = copy.deepcopy(DATASET)
    pire2["splits"]["test_unseen"]["nombres"] = 0.89           # -2,7 points
    assert _verdict(tmp_path / "y", {"dataset": pire2})["verdict"].startswith("REFUSÉ")


def test_tolerances_dataset_acceptees(tmp_path):
    ok = copy.deepcopy(DATASET)
    ok["splits"]["test"]["cer"] = 0.041                         # +0,004 : toléré
    ok["splits"]["test"]["nombres"] = 0.940                     # -0,6 point : toléré
    assert _verdict(tmp_path, {"dataset": ok})["verdict"].startswith("NON VALIDÉ")


def test_serie_C_pas_assez_amelioree_refuse(tmp_path):
    r = _verdict(tmp_path, {}, {"splits": {"val": {"cer": 0.45, "nombres": 0.3}}})
    assert r["verdict"].startswith("REFUSÉ : l'amélioration")


def test_serie_T_sans_gain_refuse(tmp_path):
    avant = {"splits": {"val": {"cer": 0.6, "nombres": 0.1}, "test": {"cer": 0.7, "nombres": 0.1}}}
    apres = {"splits": {"val": {"cer": 0.2, "nombres": 0.6}, "test": {"cer": 0.65, "nombres": 0.1}}}
    _ecrire(tmp_path / "a", ecriture=avant)
    _ecrire(tmp_path / "b", ecriture=apres)
    assert cm.comparer(tmp_path / "a", tmp_path / "b")["verdict"].startswith("REFUSÉ")


def test_mesure_manquante_refuse(tmp_path):
    _ecrire(tmp_path / "a")
    (tmp_path / "b").mkdir()
    r = cm.comparer(tmp_path / "a", tmp_path / "b")
    assert r["verdict"].startswith("REFUSÉ")


def test_ligne_de_commande(tmp_path, capsys):
    _ecrire(tmp_path / "a")
    _ecrire(tmp_path / "b", ecriture={"splits": {"val": {"cer": 0.25, "nombres": 0.6}}})
    assert cm.main(["--avant", str(tmp_path / "a"), "--apres", str(tmp_path / "b"), "--sortie", str(tmp_path / "c.json")]) == 0
    assert "VERDICT" in capsys.readouterr().out and (tmp_path / "c.json").exists()
