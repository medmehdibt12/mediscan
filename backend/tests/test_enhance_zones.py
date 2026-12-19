"""Prétraitement conditionnel (luminosité, contraste, bruit, agrandissement) et zones (lignes, signature)."""
import cv2
import numpy as np

from app.ai.vision import enhance, zones

TEXTS = ["Madame Dupont 59 ans 64 kg", "- AMOXICILLINE 500 mg, 2 gelules matin et soir QSP 8 jours",
         "- LOSEC 20 mg, 1 gelule le matin pendant 1 mois", "- LACTIBIANE, 1 sachet le matin pendant 10 jours"]


def page(scale=1.0, w=1100, h=520, extra=True):
    img = np.full((h, w, 3), 245, np.uint8)
    for i, t in enumerate(TEXTS):
        cv2.putText(img, t, (30, 70 + i * 70), cv2.FONT_HERSHEY_SIMPLEX, scale, (20, 20, 20), max(1, int(2 * scale)), cv2.LINE_AA)
    if extra:
        pts = np.array([[900 + 40 * np.sin(k / 5), 330 + k * 1.6] for k in range(100)], np.int32)
        cv2.polylines(img, [pts], False, (180, 30, 20), 2, cv2.LINE_AA)           # signature : encre bleue (BGR)
        cv2.rectangle(img, (w - 25, 0), (w - 5, h), (110, 110, 110), -1)          # bord d'ombre
    return img


# ---- prétraitement : on ne retouche que ce qui est mesuré comme défaillant ----
def test_image_propre_non_modifiee():
    p = page(extra=False)
    out, steps = enhance.enhance(p)
    assert steps == [] and np.array_equal(out, p)


def test_mode_off_ne_touche_a_rien():
    sh = (page().astype(np.float32) * np.linspace(0.35, 1, 1100)[None, :, None]).astype(np.uint8)
    out, steps = enhance.enhance(sh, "off")
    assert steps == [] and out is sh


def test_correction_de_luminosite():
    sh = (page(extra=False).astype(np.float32) * np.linspace(0.35, 1, 1100)[None, :, None]).astype(np.uint8)
    out, steps = enhance.enhance(sh)
    s = next(x for x in steps if x["step"] == "luminosite")
    assert s["avant"] > enhance.BG_SPREAD_MAX and s["apres"] < s["avant"] / 3
    assert enhance.diagnose(out)["bg_spread"] < enhance.BG_SPREAD_MAX


def test_contraste_faible_releve():
    p = page(extra=False)
    low = (128 + (p.astype(np.float32) - 128) * 0.18).astype(np.uint8)
    _, steps = enhance.enhance(low)
    s = next(x for x in steps if x["step"] == "contraste")
    assert s["avant"] < enhance.INK_CONTRAST_MIN and s["apres"] > 150


def test_bruit_reduit():
    p = page(extra=False)
    noisy = np.clip(p.astype(np.float32) + np.random.default_rng(0).normal(0, 12, p.shape), 0, 255).astype(np.uint8)
    _, steps = enhance.enhance(noisy)
    s = next(x for x in steps if x["step"] == "bruit")
    assert s["apres"] < s["avant"] / 2


def test_agrandissement_du_petit_texte_plafonne():
    small = page(0.45, extra=False)
    out, steps = enhance.enhance(small)
    s = next(x for x in steps if x["step"] == "agrandissement")
    assert s["facteur"] <= enhance.MAX_SCALE and out.shape[0] > small.shape[0]
    assert max(out.shape[:2]) <= enhance.MAX_SIDE_OUT


# ---- zones : une ligne = une zone, la signature et l'ombre ne sont pas lues ----
def test_une_zone_par_ligne_de_texte():
    zs = [z for z in zones.segment(page(extra=False)) if z["kind"] == "texte"]
    assert len(zs) == len(TEXTS)
    assert all(a["box"][3] <= b["box"][1] for a, b in zip(zs, zs[1:]))           # ordre haut -> bas, sans chevauchement


def test_signature_et_ombre_ecartees():
    zs = zones.segment(page())
    kinds = [z["kind"] for z in zs]
    assert kinds.count("texte") == len(TEXTS)
    assert "signature" in kinds and "non_texte" in kinds
    sig = next(z for z in zs if z["kind"] == "signature")
    assert sig["encre_bleue"] > 0.4


def test_texte_bleu_normal_reste_du_texte():
    img = np.full((200, 700, 3), 245, np.uint8)
    cv2.putText(img, "- LOSEC 20 mg, 1 gelule le matin", (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (180, 40, 20), 2, cv2.LINE_AA)
    cv2.putText(img, "- CLAMOXYL 500 mg, 2 gelules le soir", (20, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (180, 40, 20), 2, cv2.LINE_AA)
    assert [z["kind"] for z in zones.segment(img)] == ["texte", "texte"]          # stylo bleu != signature (hauteur de ligne)


def test_demo_de_l_ordonnance_si_disponible():
    import os
    p = "/mnt/user-data/uploads/ee9356c5-image.jpg"
    if not os.path.exists(p):
        return
    zs = zones.segment(cv2.imread(p))
    assert sum(z["kind"] == "texte" for z in zs) == 6 and any(z["kind"] == "signature" for z in zs)


# ---- surlignage ----
def highlighted_page():
    img = page(extra=False)
    cv2.rectangle(img, (20, 120), (1000, 170), (40, 235, 250), -1)            # surligneur jaune (BGR), derrière la 2e ligne
    cv2.putText(img, TEXTS[1], (30, 150), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 2, cv2.LINE_AA)
    return img


def test_surlignage_neutralise_sans_abimer_l_encre():
    img = highlighted_page()
    out, steps = enhance.enhance(img)
    s = next(x for x in steps if x["step"] == "surlignage")
    assert s["avant"] > enhance.HIGHLIGHT_MIN and s["apres"] == 0
    band = out[125:165, 40:990].astype(int)
    assert band.min(axis=(0, 1)).max() < 80                                    # l'encre est toujours sombre
    assert np.percentile(band, 60) > 200                                       # le fond jaune est devenu clair et neutre
    assert np.abs(band[:, :, 0] - band[:, :, 2]).mean() < 6                    # plus de teinte jaune (B ~ R)
    assert zones.segment(out)                                                  # et la ligne reste détectable


def test_pas_de_surlignage_pas_de_retouche():
    p = page(extra=False)
    assert not any(x["step"] == "surlignage" for x in enhance.enhance(p)[1])
