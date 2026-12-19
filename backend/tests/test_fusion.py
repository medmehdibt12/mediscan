from app import fusion


def test_divergence_marque_le_champ(monkeypatch):
    monkeypatch.setattr(fusion.ml, "has_ner", lambda: True)
    monkeypatch.setattr(fusion.ml, "parse_line", lambda t: {
        "nom_lu": "x", "dose": "2 gélules", "frequence": "le matin", "duree": "8 jours"})
    meds = [{"nom_lu": "CLAMOXYL 500 mg", "dose": "2 gélules",
             "frequence": "matin et soir", "duree": "8 jours"}]
    out = fusion.verify(meds, ["CLAMOXYL 500 mg : 2 gélules matin et soir QSP 8 jours"])
    assert out[0]["frequence"] == "?"
    assert out[0]["dose"] == "2 gélules"
    assert out[0]["divergence"] == ["frequence"]