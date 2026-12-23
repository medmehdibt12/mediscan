"""Corrections issues d'un essai réel (23/12/2026) : « 1 » lu « 4 », Augmentin sans horaire, « Toplexil 0 », notification sans suite."""
from datetime import date

import pytest
from conftest import png_bytes

from app import scheduler as sc
from app.services import ocr_engines, ocr_fusion, reference_sources


def _z(tr, ea, ct=0.95, ce=0.6):
    return {"box": [0, 0, 400, 40], "kind": "texte", "trocr": {"text": tr, "conf": ct}, "easyocr": {"text": ea, "conf": ce}}


# ---------- 1 ou 4 ----------

@pytest.mark.parametrize("a,b,oui", [("1 comprimé", "4 comprimés", True), ("10 jours", "40 jours", True), ("toutes les 12 h", "toutes les 42 h", True), ("11 jours", "44 jours", True),
                                     ("4 comprimés", "1 comprimé", False), ("1 comprimé", "2 comprimés", False), ("1 comprimé", "4 sachets", False), ("1 comprimé", "1 comprimé", False), ("14 jours", "44 jours", True), ("10 jours", "4 jours", False)])
def test_reconnaitre_un_1_lu_4(a, b, oui):
    assert ocr_fusion.un_lu_quatre(a, b) is oui


def test_1_propose_mais_jamais_accepte_seul():
    it = ocr_fusion.fuse([_z("Doliprane 1000 mg 1 cp 3 fois/jour pendant 10 jours", "Doliprane 1000 mg 4 cP 3 fois/jour pendant 40 jours")])[0]
    for f, v, autre in (("dose", "1 comprimé", "4 comprimés"), ("duree", "10 jours", "40 jours")):
        c = it["fields"][f]
        assert c["value"] == v and c["status"] == "uncertain" and c["conflicts"] == {"trocr": v, "easyocr": autre}
    assert it["a_confirmer"] and "1" in it["note"]


def test_un_vrai_4_n_est_pas_transforme_en_1():
    it = ocr_fusion.fuse([_z("Doliprane 1000 mg 4 cp 3 fois/jour", "Doliprane 1000 mg 1 cp 3 fois/jour")])[0]
    assert it["fields"]["dose"]["status"] == "conflict" and it["fields"]["dose"]["value"] is None


def test_lecture_peu_sure_reste_un_desaccord():
    it = ocr_fusion.fuse([_z("Doliprane 1000 mg 1 cp 3 fois/jour", "Doliprane 1000 mg 4 cp 3 fois/jour", ct=0.4)])[0]
    assert it["fields"]["dose"]["status"] == "conflict"


# ---------- rythme en heures ----------

@pytest.mark.parametrize("freq,n", [("toutes les 12 h", 2), ("toutes les 8 h", 3), ("toutes les 6 heures", 4), ("toutes les 24 h", 1), ("toutes les 42 h", None), ("toutes les 5 h", None)])
def test_rythme_en_heures(freq, n):
    assert sc.times_per_day(freq) == n


def test_augmentin_toutes_les_12_h_est_planifie():
    prises, reste = sc.build_schedule([{"nom": "Augmentin", "dose": "1 comprimé", "frequence": "toutes les 12 h", "duree": "7 jours"}], start=date(2026, 12, 23))
    assert not reste and len(prises) == 14 and [p["heure"] for p in prises[:2]] == ["08:00", "20:00"]


def test_l_ecart_prescrit_est_respecte_meme_la_nuit():
    prises, _ = sc.build_schedule([{"nom": "X", "dose": "1", "frequence": "toutes les 8 h", "duree": "1 jours"}], start=date(2026, 12, 23))
    assert [(p["date"], p["heure"]) for p in prises] == [("2026-12-23", "08:00"), ("2026-12-23", "16:00"), ("2026-12-24", "00:00")]


def test_si_besoin_n_est_pas_une_frequence_illisible():
    _, reste = sc.build_schedule([{"nom": "X", "dose": "1", "frequence": "si douleur", "duree": "5 jours"}])
    assert "si besoin" in reste[0]["raison"]


# ---------- nom avec une virgule décimale ----------

def test_virgule_decimale_dans_un_nom_bdpm(tmp_path):
    (tmp_path / "CIS_bdpm.txt").write_text("60000001\tTOPLEXIL 0,33 mg/ml, sirop\tsirop\torale\tAutorisation active\tx\tCommercialisée\t\t\t\tLABO\n", encoding="utf-8")
    (tmp_path / "CIS_COMPO_bdpm.txt").write_text("60000001\tsirop\t1\tOXOMÉMAZINE\t0,033 g\t100 ml\tSA\t1\n", encoding="utf-8")
    noms = [r.brand_name for r in reference_sources.BdpmSource(tmp_path).search("Toplexil")]
    assert noms and noms[0].startswith("Toplexil 0,33")


# ---------- notification d'une ordonnance en attente ----------

def test_la_notification_mene_au_scan_puis_disparait(client, auth, monkeypatch):
    monkeypatch.setattr(ocr_engines, "run_zones", lambda img, moteur="auto": [_z("Doliprane 1000mg : 1 comprimé, 3 fois/jour, 5 jours", "Doliprane 1000mg : 1 comprimé, 3 fois/jour, 5 jours")])
    s = client.post("/scans", files={"file": ("o.png", png_bytes(), "image/png")}, headers=auth).json()
    n = [i for i in client.get("/notifications", headers=auth).json()["items"] if i["kind"] == "scan"]
    assert n[0]["scan_id"] == s["id"] and client.get(f"/scans/{n[0]['scan_id']}", headers=auth).json()["status"] == "needs_review"
    client.patch(f"/scans/{s['id']}/items/{s['items'][0]['id']}", json={"reject": True}, headers=auth)          # tout est écarté
    assert not [i for i in client.get("/notifications", headers=auth).json()["items"] if i["kind"] == "scan"]
