"""Rythme de prise : « toutes les N h » est lu ; « si douleur (max N/jour) » est une prise à la demande avec un plafond,
jamais un rythme régulier « N fois/jour » (faux « ok » vu sur une ordonnance de test)."""
import pytest

from app import extraction as ex


@pytest.mark.parametrize("texte,attendu", [
    ("1 cp toutes les 12 h", "toutes les 12 h"),
    ("1 cp toutes les 12th", "toutes les 12 h"),          # « h » collé au chiffre par l'OCR
    ("toutes les 8 heures", "toutes les 8 h"),
    ("toutes les 48 h", None),                             # hors plage plausible : on ne devine pas
    ("(max 3 /jour)", "max 3/jour"),
    ("Cmax 3/jour/", "max 3/jour"),                       # « ( » lu « C » par TrOCR
    ("1 cp si douleur", "si douleur"),
    ("si fièvre (max 4 / jour)", "si fièvre (max 4/jour)"),
    ("3 fois / jour", "3 fois/jour"),                      # le rythme régulier ne change pas
    ("1 comprimé le soir", "le soir"),
])
def test_parse_freq(texte, attendu):
    assert ex.parse_freq(texte) == attendu


def test_le_plafond_n_est_jamais_un_rythme():
    assert ex.parse_freq("(max 3 /jour)") != "3 fois/jour"


def test_plafond_rattache_a_la_ligne_si_douleur():
    out = ex.extract_all(["Doliprane 500 mg", "1 cp si douleur", "(max 3 /jour)"])
    assert len(out) == 1                                   # pas de faux médicament « (nom à choisir) »
    assert out[0]["frequence"] == "si douleur (max 3/jour)"


def test_rythme_en_heures_rattache_au_medicament():
    out = ex.extract_all(["Doliprane 500 mg", "1 cp toutes les 8 h", "pendant 3 jours"])
    assert len(out) == 1 and out[0]["frequence"] == "toutes les 8 h" and out[0]["duree"] == "3 jours"


@pytest.mark.parametrize("texte,dose", [
    ("1 c. à soupe 3 fois/jour", "1 cuillère à soupe"),       # sirop : jamais lu comme comprimé
    ("2 cuillères à soupe", "2 cuillère à soupe"),
    ("1 cuillère à café", "1 cuillère à café"),
    ("1 cp 3 fois/jour", "1 comprimé"),
])
def test_dose_en_cuilleres(texte, dose):
    assert ex.parse_dose(texte) == dose


def test_f_lu_t_par_l_ocr():
    assert ex.parse_freq("4 c. à soupe 3 tois / Jour") == "3 fois/jour"


def test_toutes_les_n_h_mal_lu_par_l_ocr():
    """TrOCR lit « tastes » / « routes » pour « toutes » sur de l'écriture manuscrite : le rythme reste lu, et à confirmer par la fusion."""
    for t in ("1 cp tastes les 8th", "1 cp routes les 12th", "1 cp toutes les 8 h", "1 cp tous les 6 h"):
        assert ex.parse_freq(t) in {"toutes les 8 h", "toutes les 12 h", "toutes les 6 h"}, t
    assert ex.parse_freq("1 cp routes les 8th") == "toutes les 8 h"
    assert ex.parse_freq("3 fois par jour") == "3 fois/jour"          # rien d'autre n'est lu comme un rythme « toutes les »
