"""Collecte d'écriture réelle : feuilles, redressement de la photo, découpage en lignes, manifest et contrôles anti-fuite.
Les « photos » sont simulées (feuille imprimée + écriture dessinée + perspective, rotation, ombre, bruit, flou)."""
from functools import lru_cache

import cv2
import numpy as np
import pandas as pd
import pytest

from app.ai.vision import feuille as fe
from tools import collecte_ecriture as ce

NOMS = [(f"Medi{a}{b}", None) for a in "abcdefghijklmnopqrstuvwxyz" for b in "mnop"]      # 104 noms de test


@lru_cache(maxsize=1)
def _textes():
    return fe.generer_textes(NOMS, seed=3)


def _ascii(t):
    return t.encode("ascii", "ignore").decode()


def _trait(img, t, i, echelle=1.9, dx=60):
    x1, y1, x2, y2 = fe.boite_ligne(i)
    cv2.putText(img, _ascii(t), (x1 + dx, y2 - 35), cv2.FONT_HERSHEY_SCRIPT_SIMPLEX, echelle, (110, 40, 20), 3, cv2.LINE_AA)


def _page_ecrite(serie="A", page=1, vides=(), deborde=()):
    """(page avec écriture, masques d'encre vrais par ligne)."""
    textes = [x["text"] for x in _textes()[serie][(page - 1) * 12:page * 12]]
    img = fe.rendre_page(serie, page, textes)
    vrai = {}
    for i, t in enumerate(textes):
        if i in vides:
            continue
        echelle = 4.5 if i in deborde else 1.9
        _trait(img, t, i, echelle)
        blanc = np.full_like(img, 255)
        _trait(blanc, t, i, echelle)
        vrai[i] = cv2.cvtColor(blanc, cv2.COLOR_BGR2GRAY) < 128
    return img, vrai


def _photo(page, rot=0, seed=1, leurre=False, cache=None):
    rng = np.random.default_rng(seed)
    H, W = 4000, 3000
    fond = cv2.resize(rng.normal(95, 20, (H // 25, W // 25, 3)).clip(0, 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_CUBIC)
    fond[:, :, 0] = fond[:, :, 0] * 0.6
    src = np.float32([[0, 0], [fe.PAGE_W, 0], [fe.PAGE_W, fe.PAGE_H], [0, fe.PAGE_H]])
    dst = np.float32([[430, 330], [2560, 420], [2640, 3560], [360, 3480]])
    c = dst.mean(0)
    a = np.deg2rad(7)
    R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    dst = ((dst - c) @ R.T + c).astype(np.float32)
    M = cv2.getPerspectiveTransform(src, dst)
    if cache:                                           # un repère caché sous un doigt, par exemple
        page = page.copy()
        cx, cy = fe.CENTRES[cache]
        cv2.rectangle(page, (cx - 90, cy - 90), (cx + 90, cy + 90), (200, 200, 200), -1)
    w = cv2.warpPerspective(page, M, (W, H), flags=cv2.INTER_LINEAR)
    m = cv2.warpPerspective(np.full(page.shape[:2], 255, np.uint8), M, (W, H))[:, :, None] / 255.0
    img = fond * (1 - m) + w * m
    if leurre:
        cv2.rectangle(img, (2780, 150), (2890, 260), (0, 0, 0), -1)
    ombre = np.linspace(0.72, 1.05, W)[None, :, None] * np.linspace(0.9, 1.0, H)[:, None, None]
    img = (img * ombre + rng.normal(0, 4, img.shape)).clip(0, 255).astype(np.uint8)
    img = cv2.resize(cv2.GaussianBlur(img, (5, 5), 0), (W // 2, H // 2), interpolation=cv2.INTER_AREA)
    for _ in range(rot // 90):
        img = cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    return img


def _recouvrement(l, vrai_masque):
    """Part de l'encre VRAIE comprise dans la boîte d'encre trouvée (tolérance de 6 px)."""
    x1, y1, x2, y2 = l.boite
    ys, xs = np.where(vrai_masque)
    dedans = (xs >= x1 - 6) & (xs <= x2 + 6) & (ys >= y1 - 6) & (ys <= y2 + 6)
    return dedans.mean()


# --------------------------------------------------------------------------------------------------------------- textes
def test_textes_deterministes_disjoints_et_noms_reserves():
    a, b = fe.generer_textes(NOMS, 3), fe.generer_textes(NOMS, 3)
    assert a == b
    assert {s: len(v) for s, v in a.items()} == {"A": 60, "B": 60, "C": 36, "T": 60}
    tous = [x["text"].lower() for v in a.values() for x in v]
    assert len(tous) == len(set(tous)), "un même texte ne doit pas apparaître dans deux feuilles"
    assert all(len(t) <= fe.MAX_CAR for t in tous)
    noms = {s: {x["nom"] for x in v if x["nom"]} for s, v in a.items()}
    entrainement, val, test = noms["A"] | noms["B"], noms["C"], noms["T"]
    assert not (entrainement & val) and not (entrainement & test) and not (val & test)
    assert all(fe.pool_du_nom(n) == "test" for n in test) and all(fe.pool_du_nom(n) == "val" for n in val)


def test_noms_du_repertoire_tunisien_utilisables():
    from tools.collecte_ecriture import RACINE
    noms = fe.charger_noms(RACINE)
    assert len(noms) > 200
    t = fe.generer_textes(noms)
    assert all(len(x["text"]) <= fe.MAX_CAR for v in t.values() for x in v)


# ---------------------------------------------------------------------------------------------------------------- feuille
def test_code_de_page_aller_retour_et_somme_de_controle():
    for s in fe.SERIE_IDX:
        for p in range(1, fe.nb_pages(s) + 1):
            assert fe.lire_code(fe.code_page(s, p)) == (s, p)
    assert fe.lire_code(fe.code_page("A", 2) ^ 1) is None        # une case mal lue : refusé plutôt que mal classé


def test_page_rendue_taille_et_code_lisible():
    img = fe.rendre_page("T", 3, [x["text"] for x in _textes()["T"][24:36]])
    assert img.shape[:2] == (fe.PAGE_H, fe.PAGE_W)
    assert fe.decoder_page(img) == ("T", 3)


# ------------------------------------------------------------------------------------------------------------- découpage
def test_photo_simulee_redressee_et_decoupee_au_bon_endroit():
    page, vrai = _page_ecrite("A", 1, vides=(11,))
    serie, p, lignes, nette = fe.traiter_photo(_photo(page))
    assert (serie, p) == ("A", 1) and len(lignes) == 12
    assert [l.statut for l in lignes] == ["ok"] * 11 + ["vide"]
    for l in lignes[:11]:
        assert _recouvrement(l, vrai[l.ligne - 1]) > 0.97, f"ligne {l.ligne} : encre coupée"
        h, w = l.image.shape[:2]
        assert 30 < h < 200 and w > 300
    assert lignes[11].image is None


@pytest.mark.parametrize("rot", [90, 180, 270])
def test_photo_tournee_reconnue(rot):
    page, vrai = _page_ecrite("B", 2, vides=(5,))
    serie, p, lignes, _ = fe.traiter_photo(_photo(page, rot=rot, seed=2), 'off')
    assert (serie, p) == ("B", 2)
    assert [l.statut for l in lignes] == ["ok"] * 5 + ["vide"] + ["ok"] * 6
    assert all(_recouvrement(l, vrai[l.ligne - 1]) > 0.97 for l in lignes if l.statut == "ok")


def test_derniere_page_plus_courte():
    page, _ = _page_ecrite("C", 3)                                # C : 36 lignes = 3 pages pleines
    assert len(fe.traiter_photo(_photo(page), 'off')[2]) == 12
    assert fe.nb_pages("C") == 3 and fe.nb_pages("A") == 5


def test_leurre_noir_hors_feuille_ignore():
    page, vrai = _page_ecrite("A", 1)
    serie, p, lignes, _ = fe.traiter_photo(_photo(page, leurre=True, seed=4), 'off')
    assert (serie, p) == ("A", 1)
    assert all(l.statut == "ok" for l in lignes)


def test_repere_cache_message_clair():
    page, _ = _page_ecrite("A", 1)
    with pytest.raises(fe.FeuilleIllisible, match="4 carrés"):
        fe.traiter_photo(_photo(page, cache="BL"), "off")


def test_ecriture_qui_deborde_signalee_et_non_gardee():
    page, _ = _page_ecrite("A", 1, deborde=(3,))
    lignes = fe.traiter_photo(_photo(page), 'off')[2]
    assert lignes[3].statut == "deborde"
    assert sum(l.statut == "ok" for l in lignes) == 11


# ---------------------------------------------------------------------------------------- manifest et contrôles anti-fuite
def _jpg(tmp, nom, img):
    p = tmp / nom
    p.write_bytes(cv2.imencode(".jpg", img)[1].tobytes())
    return p


def test_manifest_idempotent_et_page_rephotographiee_remplacee(tmp_path):
    sortie = tmp_path / "data"
    ce.ecrire_feuilles(sortie, noms=NOMS, seed=3)
    assert (sortie / "feuille_A.pdf").exists() and (sortie / "textes.csv").exists()
    textes = pd.read_csv(sortie / "textes.csv")
    assert len(textes) == 216 and set(textes.columns) >= {"serie", "page", "ligne", "text", "split", "nom"}
    page, _ = _page_ecrite("A", 1)
    # _textes() du test et textes.csv viennent de la même graine : mêmes textes
    ph = _jpg(tmp_path, "photo 1.jpg", _photo(page))
    rap = ce.decouper_photos(sortie, [ph], "RANIM", "off")
    assert rap["ajoutees"] == 12 and rap["photos"][0]["ok"] == 12
    man = pd.read_csv(sortie / "manifest.csv")
    assert list(man.columns[:3]) == ["image", "text", "split"] and set(man.split) == {"train"}
    assert all((sortie / i).exists() for i in man.image)
    attendu = textes[(textes.serie == "A") & (textes.page == 1)].sort_values("ligne").text.tolist()
    assert man.sort_values("ligne").text.tolist() == attendu
    ce.decouper_photos(sortie, [ph], "RANIM", "off")                        # deuxième passage : aucun doublon
    assert len(pd.read_csv(sortie / "manifest.csv")) == 12
    page2, _ = _page_ecrite("A", 1, vides=(0, 1))
    ce.decouper_photos(sortie, [_jpg(tmp_path, "refaite.jpg", _photo(page2, seed=5))], "RANIM", "off")
    man = pd.read_csv(sortie / "manifest.csv")
    assert len(man) == 10 and set(man.ligne) == set(range(3, 13))     # l'ancienne page est REMPLACÉE, pas complétée


def test_photo_inutilisable_refusee_sans_arreter_le_lot(tmp_path):
    sortie = tmp_path / "data"
    ce.ecrire_feuilles(sortie, noms=NOMS, seed=3)
    page, _ = _page_ecrite("A", 1)
    bruit = _jpg(tmp_path, "bruit.jpg", np.random.default_rng(0).integers(0, 255, (800, 600, 3), dtype=np.uint8))
    bonne = _jpg(tmp_path, "bonne.jpg", _photo(page))
    rap = ce.decouper_photos(sortie, [bruit, bonne], "RANIM", "off")
    assert rap["photos"][0]["erreur"] and "carrés" in rap["photos"][0]["erreur"]
    assert rap["photos"][1]["ok"] == 12


def test_redacteur_invalide_refuse(tmp_path):
    with pytest.raises(ValueError):
        ce.decouper_photos(tmp_path, [], "Amie Élodie")


def test_verifier_detecte_les_fuites(tmp_path):
    sortie = tmp_path / "data"
    ce.ecrire_feuilles(sortie, noms=NOMS, seed=3)
    pa, _ = _page_ecrite("A", 1)
    pt, _ = _page_ecrite("T", 1)
    ce.decouper_photos(sortie, [_jpg(tmp_path, "a.jpg", _photo(pa))], "RANIM", "off")
    ce.decouper_photos(sortie, [_jpg(tmp_path, "t.jpg", _photo(pt))], "AMIE1", "off")
    r = ce.verifier(sortie)
    assert r["violations"] == [] and not r["avertissements"]
    assert {(x["split"], x["redacteur"]) for x in r["resume"]} == {("train", "RANIM"), ("test", "AMIE1")}
    # la même personne écrit aussi la série de test : le test n'est plus indépendant
    ce.decouper_photos(sortie, [_jpg(tmp_path, "t2.jpg", _photo(pt, seed=9))], "RANIM", "off")
    assert any("RANIM" in v and "indépendant" in v for v in ce.verifier(sortie)["violations"])


def test_verifier_signale_texte_commun_et_absence_de_test(tmp_path):
    sortie = tmp_path / "data"
    ce.ecrire_feuilles(sortie, noms=NOMS, seed=3)
    pa, _ = _page_ecrite("A", 1)
    ce.decouper_photos(sortie, [_jpg(tmp_path, "a.jpg", _photo(pa))], "RANIM", "off")
    assert any("test" in a for a in ce.verifier(sortie)["avertissements"])
    man = pd.read_csv(sortie / "manifest.csv")
    extra = man.iloc[[0]].copy()
    extra["split"], extra["serie"], extra["redacteur"] = "test", "T", "AMIE1"
    pd.concat([man, extra]).to_csv(sortie / "manifest.csv", index=False)
    assert any("même texte" in v for v in ce.verifier(sortie)["violations"])


def test_ligne_de_commande_feuilles_et_verifier(tmp_path, capsys):
    import re
    sortie = tmp_path / "data"
    assert ce.main(["feuilles", "--sortie", str(sortie)]) == 0            # avec les vrais noms du dépôt
    pages = {s: len(re.findall(rb"/Type\s*/Page\b", (sortie / f"feuille_{s}.pdf").read_bytes())) for s in "ABCT"}
    assert pages == {"A": 5, "B": 5, "C": 3, "T": 5}
    textes = pd.read_csv(sortie / "textes.csv")
    assert textes.groupby("serie").page.max().to_dict() == {"A": 5, "B": 5, "C": 3, "T": 5}
    assert (textes.groupby("serie").size().to_dict()) == {"A": 60, "B": 60, "C": 36, "T": 60}
    pd.DataFrame(columns=ce.COLS).to_csv(sortie / "manifest.csv", index=False)
    assert ce.main(["verifier", "--sortie", str(sortie)]) == 0
    assert "OK" in capsys.readouterr().out


def test_jokers_developpes_par_l_outil(tmp_path):
    for n in ("b.jpg", "a.jpg", "c.png"):
        (tmp_path / n).write_bytes(b"x")
    r = ce.developper_photos([str(tmp_path / "*.jpg"), str(tmp_path / "absent_*.jpg")])
    assert r == [str(tmp_path / "a.jpg"), str(tmp_path / "b.jpg"), str(tmp_path / "absent_*.jpg")]


def test_verifier_sans_manifest_ne_plante_pas(tmp_path):
    assert ce.verifier(tmp_path)["violations"]                       # textes.csv absent : erreur claire
    (tmp_path / "textes.csv").write_text("serie,page,ligne,text,split,nom\nA,1,1,7 jours,train,\n", encoding="utf-8")
    r = ce.verifier(tmp_path)
    assert not r["violations"] and "manifest.csv absent" in r["avertissements"][0]
