from app.extraction import extract_line


def test_nom_mal_lu_est_propose_a_confirmer():
    e = extract_line("Amoxidtine 500mg : 1 gélule, 2 fois/jour, 1 mois")
    assert e["nom"] == "Amoxicilline 500mg"
    assert e["a_confirmer"] is True

def test_date_mal_lue_n_est_pas_un_medicament():
    assert extract_line("Datec : 01/j/2026") is None
    assert extract_line("Date c : 15/90/2026") is None    