"""Métriques de tools.eval_trocr_lignes (sans torch : la lecture est simulée) et dossier du modèle candidat."""
import pandas as pd

from app import ml
from tools import eval_trocr_lignes as ev


def _df(lignes):
    return pd.DataFrame(lignes, columns=["image", "text", "nom", "redacteur", "serie"])


def test_lecture_parfaite():
    df = _df([("a", "Alimta 625 mg pendant 1 mois", "Alimta", "R", "C"), ("b", "2 comprimés le soir", "", "R", "C")])
    res, r = ev.evaluer(df, lambda p: (dict(a="Alimta 625 mg pendant 1 mois", b="2 comprimés le soir")[p], 0.9))
    assert r["cer"] == 0 and r["exact"] == 1 and r["nombres"] == 1 and r["unites"] == 1
    assert r["noms"]["n"] == 1 and r["noms"]["cer_moyen"] == 0 and r["noms"]["exacts"] == 1


def test_erreur_de_dosage_detectee():
    df = _df([("a", "Loxen Lp 10 mg 15 j", "Loxen Lp", "R", "C"), ("b", "Daivobet 50 mg", "Daivobet", "R", "C")])
    lus = {"a": "Loxen Lp 70 mg 15 j", "b": "Daivobet 50 mg"}
    res, r = ev.evaluer(df, lambda p: (lus[p], 0.8))
    assert r["nombres"] == 0.5                         # 10 lu 70 : le dosage faux est compté, même si le CER est petit
    assert r["unites"] == 1 and r["cer"] > 0 and r["exact"] == 0.5
    assert r["noms"]["exacts"] == 1                    # le nom, lui, est bon


def test_casse_et_accents_seulement_dans_cer_strict():
    df = _df([("a", "2 comprimés", "", "R", "C")])
    _, r = ev.evaluer(df, lambda p: ("2 Comprimes", 0.5))
    assert r["cer"] > 0 and r["cer_lache"] == 0


def test_virgule_decimale_et_nombres():
    assert ev._nombres("0,5 mg 2 fois") == ev._nombres("0.5 mg 2 fois")
    assert ev._unites("500 mg 5 ml 2 µg") == ["mg", "ml", "ug"]


def test_resume_par_redacteur_et_vide():
    df = _df([("a", "x 1 mg", "", "R1", "A"), ("b", "y 2 mg", "", "R2", "A")])
    _, r = ev.evaluer(df, lambda p: ("x 1 mg" if p == "a" else "y 3 mg", 1.0))
    assert r["par_redacteur"]["R1"]["cer"] == 0 and r["par_redacteur"]["R2"]["cer"] > 0
    assert ev.resumer(pd.DataFrame())["n"] == 0


def test_dossier_du_modele_candidat(monkeypatch, tmp_path):
    monkeypatch.delenv("MEDISCAN_TROCR_DIR", raising=False)
    assert ml.trocr_dir() == ml.MODELS / "trocr_mediscan"
    monkeypatch.setenv("MEDISCAN_TROCR_DIR", str(tmp_path))
    assert ml.trocr_dir() == tmp_path


def test_charger_jointure_des_noms(tmp_path):
    (tmp_path / "manifest.csv").write_text("image,text,split,serie,redacteur,page,ligne,photo\n"
                                           "lignes/x.png,Alimta 1 mg,val,C,R,1,2,p.jpg\nlignes/y.png,t,train,A,R,1,1,p.jpg\n", encoding="utf-8")
    (tmp_path / "textes.csv").write_text("serie,page,ligne,text,split,nom\nC,1,2,Alimta 1 mg,val,Alimta\n", encoding="utf-8")
    df = ev.charger(tmp_path, ["val"])
    assert len(df) == 1 and df.iloc[0]["nom"] == "Alimta" and df.iloc[0]["image"].endswith("x.png")


def test_ligne_de_commande_de_bout_en_bout(monkeypatch, tmp_path):
    import json

    import cv2
    import numpy as np
    d = tmp_path / "data"
    (d / "lignes").mkdir(parents=True)
    ok, buf = cv2.imencode(".png", np.full((40, 200, 3), 255, np.uint8))
    (d / "lignes" / "x.png").write_bytes(buf.tobytes())
    (d / "manifest.csv").write_text("image,text,split,serie,redacteur,page,ligne,photo\nlignes/x.png,Alimta 1 mg,val,C,R,1,2,p.jpg\n", encoding="utf-8")
    (d / "textes.csv").write_text("serie,page,ligne,text,split,nom\nC,1,2,Alimta 1 mg,val,Alimta\n", encoding="utf-8")
    modele = tmp_path / "modele"
    modele.mkdir()
    (modele / "model.safetensors").write_bytes(b"poids")
    monkeypatch.setenv("MEDISCAN_TROCR_DIR", str(modele))
    monkeypatch.setattr(ml, "has_ocr", lambda: True)
    monkeypatch.setattr(ml, "recognize", lambda img: ("Alimta 1 mg", 0.9))
    assert ev.main(["--data", str(d), "--splits", "val,test", "--out", str(tmp_path / "o")]) == 0
    r = json.loads((tmp_path / "o" / "resume.json").read_text(encoding="utf-8"))
    assert r["splits"]["val"]["cer"] == 0 and r["poids_md5"] and "test" not in r["splits"]
    assert (tmp_path / "o" / "predictions_val.csv").exists()


def test_modele_absent_message_clair(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(ml, "has_ocr", lambda: False)
    assert ev.main(["--data", str(tmp_path), "--out", str(tmp_path / "o")]) == 2
    assert "TrOCR indisponible" in capsys.readouterr().out
