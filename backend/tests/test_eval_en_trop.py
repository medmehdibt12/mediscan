"""eval_real détaille les éléments en trop (ce que l'OCR a lu et le statut du nom) pour pouvoir les analyser."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import eval_real  # noqa: E402


def _item(nom, nom_lu, statut, trocr, easyocr):
    mk = lambda v: {"value": v, "status": "ok"}
    return {"nom": nom, "nom_lu": nom_lu, "a_confirmer": False, "ocr_text": {"trocr": trocr, "easyocr": easyocr},
            "fields": {"nom": {"value": nom, "status": statut}, "dose": mk("1 comprimé"), "frequence": mk("3 fois/jour"),
                       "duree": mk("5 jours")}}


def test_elements_en_trop_sont_detailles():
    truth = [{"image": "a.png", "medicament": "Doliprane", "dosage": "", "posologie": "", "frequence": "", "duree": ""}]
    items = [_item("Doliprane 1000mg", "Doliprane", "ok", "Doliprane", None), _item(None, "xyz", "missing", "xyz 3 fois", "xyz")]
    detail = []
    _, extras = eval_real.compare(truth, items, detail)
    assert extras == ["xyz"]
    assert detail == [{"image": "a.png", "nom": "", "nom_lu": "xyz", "statut_nom": "missing",
                       "texte_trocr": "xyz 3 fois", "texte_easyocr": "xyz"}]


def test_sans_detail_le_comportement_ne_change_pas():
    truth = [{"image": "a.png", "medicament": "Doliprane", "dosage": "", "posologie": "", "frequence": "", "duree": ""}]
    _, extras = eval_real.compare(truth, [_item(None, "xyz", "missing", "xyz", "xyz")])
    assert extras == ["xyz"]
