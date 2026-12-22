"""Deux moteurs qui découpent une ordonnance différemment ne doivent pas faire apparaître un médicament en double
ni une ligne de consigne seule quand ses zones sont déjà présentées avec un médicament."""
from app import extraction
from app.services import ocr_fusion


def _zone(y, trocr, easy):
    return {"box": [10, y, 500, y + 40], "kind": "texte", "trocr": {"text": trocr, "conf": 0.9}, "easyocr": {"text": easy, "conf": 0.9}}


def test_plafond_mal_lu_par_un_moteur_ne_duplique_pas_le_medicament():
    zones = [_zone(10, "Paracétamol 500 mg", "Paracétamol 500 mg"),
             _zone(60, "1 cpsi douleur", "1 cp si douleur"),
             _zone(110, "Klax 3/jour", "(max 3 / jour)")]
    items = ocr_fusion.fuse(zones)
    assert [it["nom"] for it in items] == ["Paracétamol 500mg"]
    assert items[0]["zones"] == [0, 1, 2]
    assert items[0]["fields"]["frequence"]["value"] == "si douleur (max 3/jour)"


def test_duree_seule_ne_cree_pas_un_element_quand_un_moteur_lit_une_duree_sur_la_ligne_du_nom():
    zones = [_zone(10, "Paracétamol 50j", "Paracétamol 500 2"),
             _zone(60, "1 cp toutes les 6th", "1cp toutes les 6 h"),
             _zone(110, "pendant 5 jours", "pendant 5 jours")]
    items = ocr_fusion.fuse(zones)
    assert len(items) == 1 and items[0]["nom"] == "Paracétamol 500mg"
    assert items[0]["a_confirmer"]                                    # « 50 jours » contre « 5 jours » reste signalé


def test_ligne_sans_nom_qui_ne_se_rattache_a_rien_reste_visible():
    zones = [_zone(10, "Paracétamol 500 mg 1 cp 3 fois/jour 5 jours", "Paracétamol 500 mg 1 cp 3 fois/jour 5 jours"),
             _zone(60, "pendant 8 jours", "pendant 8 jours")]          # le médicament est complet : la ligne reste seule
    items = ocr_fusion.fuse(zones)
    assert len(items) == 2 and items[1]["zones"] == [1] and items[1]["nom"] is None


def test_consigne_mal_lue_par_un_moteur_reste_rattachee_au_medicament():
    """EasyOCR lit « ~A cP 3 fois /jour » (au lieu de « 1 cp ») : la ligne n'est plus une suite reconnue, mais TrOCR lit tout d'un bloc."""
    extraction.set_product_names(["Spasfon"])
    zones = [_zone(10, "Sasfon 80 mg", "Spasfon   80 m9 <"), _zone(60, "1 cp 3 fois/jour", "~A cP   3 fois /jour"), _zone(110, "5 jours", "5 jours")]
    items = ocr_fusion.fuse(zones)
    assert len(items) == 1 and items[0]["nom"] == "Spasfon 80mg" and items[0]["zones"] == [0, 1, 2]
    assert items[0]["fields"]["frequence"]["value"] == "3 fois/jour" and items[0]["fields"]["duree"]["value"] == "5 jours"
    assert items[0]["a_confirmer"]                       # la dose lue « ? comprimé » reste à confirmer
