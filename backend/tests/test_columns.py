"""Lignes à colonnes : consigne à gauche, marge à droite (« QSP 8 jours », « AR 3 fois, NS »)."""
import cv2
import numpy as np
import pytest

from app.ai.vision import zones
from app.services import ocr_engines
from app.services.ocr_fusion import fuse


def line_img(right=None, left="- AMOXICILLINE 500 mg, 2 gelules matin et soir.", w=1500):
    img = np.full((90, w, 3), 245, np.uint8)
    cv2.putText(img, left, (20, 55), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 2, cv2.LINE_AA)
    if right:
        cv2.putText(img, right, (1150, 55), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 2, cv2.LINE_AA)
    return img


def test_ligne_d_un_seul_tenant_non_decoupee():
    assert len(zones.split_columns(line_img(), [0, 0, 1500, 90])) == 1


def test_marge_a_droite_separee():
    cols = zones.split_columns(line_img("QSP 8 jours"), [0, 0, 1500, 90])
    assert len(cols) == 2 and cols[0][2] < cols[1][0] and cols[1][0] > 1000


def test_espaces_entre_mots_ne_coupent_pas():
    img = line_img(left="- LOSEC 20 mg,   1 gelule   le matin   pendant 1 mois")
    assert len(zones.split_columns(img, [0, 0, 1500, 90])) == 1


def test_assemblage_garde_la_duree_ecarte_le_reste():
    part = lambda t: {"text": t, "conf": 0.9}                     # noqa: E731
    main = part("- AMOXICILLINE 500 mg, 2 gélules matin et soir.")
    assert ocr_engines.assemble([(None, main), (None, part("QSP 8 jours"))], 1)["text"].endswith("QSP 8 jours")
    only_main = ocr_engines.assemble([(None, main), (None, part("AR 3 fois, NS"))], 1)
    assert only_main["text"] == main["text"]                      # « AR 3 fois » n'est jamais une fréquence
    assert ocr_engines.assemble([(None, None), (None, part("QSP 8 jours"))], 1) is None


def test_ar_3_fois_ne_devient_pas_une_frequence():
    it = fuse([{"box": [0, 0, 9, 9], "kind": "texte", "trocr": None, "easyocr": {
        "text": ocr_engines.assemble([(None, {"text": "- LOSEC 20 mg, 1 gélule le matin pendant 1 mois", "conf": .9}),
                                      (None, {"text": "AR 3 fois, NS", "conf": .9})], 1)["text"], "conf": .9}}])[0]
    assert it["fields"]["frequence"]["value"] == "le matin" and it["fields"]["duree"]["value"] == "1 mois"


def test_run_zones_lit_chaque_colonne_et_rattache_la_duree(monkeypatch):
    img = np.full((140, 1500, 3), 245, np.uint8)
    img[40:130] = line_img("QSP 8 jours")
    cols = zones.split_columns(img, [0, 40, 1500, 130])
    assert len(cols) == 2
    texts = {cols[0][2] - cols[0][0]: "- AMOXICILLINE 500 mg, 2 gélules matin et soir.", cols[1][2] - cols[1][0]: "QSP 8 jours"}

    class Reader:
        def detect(self, im):
            return [[[0, 1500, 40, 130]]], None

        def recognize(self, im, horizontal_list, free_list):
            x1, x2, y1, y2 = horizontal_list[0]
            return [([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], texts[x2 - x1], 0.8)]

    monkeypatch.setattr(ocr_engines, "get_reader", lambda: Reader())
    monkeypatch.setattr(ocr_engines.ml, "has_ocr", lambda: True)
    monkeypatch.setattr(ocr_engines.ml, "recognize", lambda crop: (texts[crop.shape[1]], 0.9))
    zs = [z for z in ocr_engines.run_zones(img, "auto") if z["kind"] == "texte"]
    assert len(zs) == 1 and zs[0]["colonnes"] == 2
    assert zs[0]["trocr"]["text"].endswith("QSP 8 jours") and zs[0]["easyocr"]["text"].endswith("QSP 8 jours")
    item = fuse(zs)[0]
    assert item["nom"] == "Amoxicilline 500mg" and item["fields"]["duree"]["value"] == "8 jours"
    assert item["fields"]["duree"]["status"] == "ok"                                           # les deux moteurs la lisent : reconnue


def test_demo_ordonnance_marges_detectees_si_disponible():
    import os
    p = "/mnt/user-data/uploads/ee9356c5-image.jpg"
    if not os.path.exists(p):
        pytest.skip("image de démonstration absente")
    from app.ai.vision import enhance
    img, _ = enhance.enhance(cv2.imread(p))
    lines = [z["box"] for z in zones.segment(img) if z["kind"] == "texte"]
    n = [len(zones.split_columns(img, b)) for b in lines]
    assert n.count(2) == 3 and n.count(1) == 3             # 3 lignes de médicament à marge (QSP, AR, NR), 3 lignes d'en-tête sans


# --- ordonnance « DCI * dose ; voie ; forme (MARQUE) » (scan pharmacie) -----------------------------------------------------

EASY_TIMO = "acide ascorbique * 30 mg + fer (sulfate ferreux) * 50 mg ; voie orale ; cp (TIMOFEROL 50) 1 comprimé matin et soir pendant 3 mois."
EASY_UVE = "colécalciférol * 100 000 UI/2 ml ; voie orale ; sol buv (UVEDOSE 100 000 UI) 1 ampoule par 3 mois"


def _z(tr, ea):
    return {"box": [0, 0, 9, 9], "kind": "texte", "trocr": {"text": tr, "conf": .9} if tr else None,
            "easyocr": {"text": ea, "conf": .8} if ea else None}


def test_ligne_patient_et_date_n_est_pas_un_medicament():
    zs = [_z("Patiente MARTHALE NAHAMAN AROMAY MAROL MOMOMOMA 10 jours", "Patiente :   NATHALIE NAHMANI  Le jeudi 10 décembre 2020"),
          _z(None, EASY_TIMO)]
    items = fuse(zs)
    assert len(items) == 1 and zs[0]["kind"] == "entete"
    assert items[0]["fields"]["duree"]["value"] == "3 mois"


def test_entete_avec_un_nom_de_medicament_reste_un_medicament():
    z = _z(None, "Doliprane 1000 mg : 1 comprimé matin et soir pendant 5 jours (patient adulte)")
    assert len(fuse([z])) == 1 and z["kind"] == "texte"


def test_dose_prend_la_prise_pas_la_forme_galenique():
    from app.extraction import parse_dose
    assert parse_dose(EASY_TIMO) == "1 comprimé"
    assert parse_dose(EASY_UVE) == "1 ampoule"
    assert parse_dose("cp 2 gélules le soir") == "2 gélules"


def test_indices_de_recherche_marque_et_substances():
    from app.extraction import name_hints
    assert name_hints(EASY_TIMO)[0] == "TIMOFEROL"
    assert "acide ascorbique" in name_hints(EASY_TIMO) and "sulfate ferreux" in name_hints(EASY_TIMO)
    assert name_hints(EASY_UVE)[0] == "UVEDOSE"
    assert name_hints("Doliprane 1000 mg : 1 comprimé") == ["Doliprane"]      # simple piste : inutilisée si le nom est reconnu


def test_medicament_hors_catalogue_expose_les_indices_et_jamais_un_nom_choisi():
    it = fuse([_z(None, EASY_TIMO)])[0]
    assert it["nom"] is None and it["fields"]["nom"]["status"] in ("missing", "to_choose")
    assert it["nom_lu"] == "TIMOFEROL" and it["hints"][0] == "TIMOFEROL"


def test_nom_du_lexique_sans_le_dosage_de_la_base():
    it = fuse([_z("Colécalciferol : 100 000 UI/2 ml voie orale 1 ampoule par 3 mois", EASY_UVE)])[0]
    assert it["fields"]["nom"]["status"] == "hors_base" and "250" not in (it["note"] or "")


def test_ligne_tres_large_decoupee_entre_les_mots_pour_trocr():
    img = np.full((40, 2600, 3), 245, np.uint8)
    x = 10
    for w in range(26):
        cv2.putText(img, "mot%02d" % w, (x, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2, cv2.LINE_AA)
        x += 98
    box = [0, 0, 2600, 40]
    parts = zones.split_wide(img, box)
    assert len(parts) >= 3 and parts[0][0] == 0 and parts[-1][2] == 2600
    assert all(a[2] == b[0] for a, b in zip(parts, parts[1:]))                       # contigus
    ink = (cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) < 128).any(axis=0)
    assert all(not ink[p[2]] for p in parts[:-1])                                    # chaque coupure tombe dans un espace
    assert all((p[2] - p[0]) / 40 <= 32 for p in parts)


def test_ligne_normale_non_decoupee_pour_trocr():
    assert zones.split_wide(np.full((40, 900, 3), 245, np.uint8), [0, 0, 900, 40]) == [[0, 0, 900, 40]]


def test_trocr_lit_les_morceaux_et_recolle(monkeypatch):
    img = np.full((40, 2000, 3), 245, np.uint8)
    for k in range(20):
        cv2.putText(img, "abcde", (10 + k * 99, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2, cv2.LINE_AA)
    seen = []
    monkeypatch.setattr(ocr_engines.ml, "recognize", lambda crop: (seen.append(crop.shape[1]) or f"p{len(seen)}", 0.9 - 0.1 * len(seen)))
    r = ocr_engines._read_trocr(img, [0, 0, 2000, 40])
    assert len(seen) >= 2 and r["text"].split()[0] == "p1" and r["conf"] == round(0.9 - 0.1 * len(seen), 3)


def test_decoupe_selon_le_nombre_de_caracteres_de_la_ligne():
    """Cadre EasyOCR avec marge : le rapport l/h reste < 32 alors que la ligne (110 caractères) dépasse ce que TrOCR lit bien."""
    img = np.full((70, 1500, 3), 245, np.uint8)
    for k in range(17):
        cv2.putText(img, "abcdef", (10 + k * 88, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2, cv2.LINE_AA)
    box = [0, 0, 1500, 70]                                          # rapport 21 : sous le seuil historique
    assert zones.split_wide(img, box) == [box]                      # sans le nombre de caractères : pas de découpe
    parts = zones.split_wide(img, box, chars=110)
    assert len(parts) == 3 and parts[0][0] == 0 and parts[-1][2] == 1500
    ink = (cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) < 128).any(axis=0)
    assert all(not ink[p[2]] for p in parts[:-1])                   # coupures dans les espaces
    assert zones.split_wide(img, box, chars=60) == [box]            # ligne courte : jamais découpée


def test_marque_et_substance_lues_par_deux_moteurs_ne_sont_pas_un_desaccord():
    """2e scan réel : TrOCR lit « Clamoxyl 500mg », EasyOCR (bruité) « Amoxicilline 500mg » : même substance, même dosage."""
    z = _z("AMOXICILINE 500 mg, CLAMOXYL 500 mg, 2 gélules matin et soir QSP 8 jours",
           "AMOXICILLINE 500 mg, CLAMOXYL SCO ms , 2 gelulos matin 0t soin CSP 8 jours")
    it = fuse([z])[0]
    assert it["fields"]["nom"]["status"] in ("ok", "uncertain") and it["nom"] == "Clamoxyl 500mg"
    assert it["fields"]["duree"]["value"] == "8 jours"


def test_deux_substances_differentes_restent_un_desaccord():
    z = _z("DOLIPRANE 1000 mg : 1 comprimé matin et soir pendant 5 jours", "LOSEC 20 mg : 1 comprimé matin et soir pendant 5 jours")
    assert fuse([z])[0]["fields"]["nom"]["status"] == "conflict"


def test_i_lu_a_la_place_de_1_devant_mois():
    from app.extraction import parse_duree
    assert parse_duree("pondcnt Imois") == "1 mois" and parse_duree("pendant l mois") == "1 mois"
    assert parse_duree("Marseille") is None


def test_indice_sans_bruit_de_lecture():
    from app.extraction import name_hints
    assert name_hints("LACTIBIANE )socho: dansun vcic dccu lc matin poncant 10 jcurs")[0] == "LACTIBIANE"


def test_decoupe_tolere_des_espaces_etroits_et_un_rendu_different():
    """Espaces de ~4 px (0,15 x la hauteur de l'encre) : la coupe doit encore tomber dans un espace, pas dans un mot."""
    for step in (84, 86, 88):                                      # espaces de 4 à 8 px
        img = np.full((70, 1500, 3), 245, np.uint8)
        for k in range(17):
            cv2.putText(img, "abcdef", (10 + k * step, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2, cv2.LINE_AA)
        parts = zones.split_wide(img, [0, 0, 1500, 70], chars=110)
        ink = (cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) < 200).any(axis=0)
        assert len(parts) == 3 and all(not ink[p[2]] for p in parts[:-1]), step
