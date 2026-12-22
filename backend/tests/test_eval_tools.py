"""Outils d'évaluation : NER par entité, mesure sur ordonnances réelles, résumé des courbes d'entraînement."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import eval_ner, eval_real, plot_training  # noqa: E402


def test_entites_bio():
    assert eval_ner.entities(["B-DRUG", "I-DRUG", "O", "B-DOSE"]) == [("DRUG", 0, 2), ("DOSE", 3, 4)]
    assert eval_ner.entities(["O", "I-DRUG"]) == [("DRUG", 1, 2)]


def test_metriques_ner_par_entite():
    gold = [["B-DRUG", "O", "B-DOSE", "I-DOSE"], ["B-DRUG", "O", "O", "O"]]
    pred = [["B-DRUG", "O", "B-DOSE", "O"], ["B-FREQ", "O", "O", "O"]]
    m = eval_ner.entity_metrics(gold, pred)
    assert m["par_type"]["DRUG"]["recall"] == 0.5 and m["par_type"]["DOSE"]["precision"] == 0.0
    assert m["phrases_parfaites"] == 0
    assert ("DRUG lu FREQ", 1) in [tuple(e) for e in m["erreurs"]]


def _item(nom, dose="1 comprimé", freq="3 fois/jour", duree="5 jours", ocr="", a_confirmer=False, st="ok"):
    mk = lambda v: {"value": v, "status": st}
    return {"nom": nom, "nom_lu": nom, "a_confirmer": a_confirmer, "ocr_text": {"trocr": ocr, "easyocr": None},
            "fields": {"dose": mk(dose), "frequence": mk(freq), "duree": mk(duree)}}


def test_eval_reelle_erreur_silencieuse_vs_signalee():
    truth = [{"image": "a.jpg", "medicament": "Doliprane", "dosage": "1000 mg", "posologie": "1 comprimé",
              "frequence": "3 fois/jour", "duree": "5 jours"}]
    # durée fausse, présentée comme sûre -> silencieuse
    rows, extras = eval_real.compare(truth, [_item("Doliprane 1000mg", duree="7 jours", ocr="Doliprane 1000mg")])
    d = {r["champ"]: r for r in rows}
    assert d["duree"]["ok"] is False and d["duree"]["silencieuse"] is True and d["dosage"]["ok"] is True
    # même erreur mais signalée à confirmer -> pas silencieuse
    rows, _ = eval_real.compare(truth, [_item("Doliprane 1000mg", duree="7 jours", ocr="Doliprane 1000mg", a_confirmer=True)])
    assert {r["champ"]: r for r in rows}["duree"]["silencieuse"] is False


def test_eval_reelle_medicament_manque_et_en_trop():
    truth = [{"image": "a.jpg", "medicament": "Augmentin", "dosage": "1 g", "posologie": "", "frequence": "", "duree": ""}]
    rows, extras = eval_real.compare(truth, [_item("Losec 20mg")])
    assert rows[0]["trouve"] is False and extras == ["Losec 20mg"]
    s = eval_real.summarize(rows, len(extras), 1)
    assert s["taux_retrouves"] == 0.0 and s["medicaments_en_trop"] == 1


def test_eval_reelle_dosage_faux_detecte():
    truth = [{"image": "a.jpg", "medicament": "Spasfon", "dosage": "80 mg", "posologie": "", "frequence": "", "duree": ""}]
    rows, _ = eval_real.compare(truth, [_item("Spasfon 80mg", ocr="SPASFON 60MG : 2 cp")])
    assert {r["champ"]: r for r in rows}["dosage"]["ok"] is False


def test_resume_entrainement(tmp_path):
    hist = [{"step": 50, "loss": 2.0}, {"step": 100, "loss": 1.0}, {"step": 100, "eval_loss": 1.2, "eval_cer": 0.20},
            {"step": 200, "loss": 0.3}, {"step": 200, "eval_loss": 0.5, "eval_cer": 0.05}, {"step": 300, "eval_loss": 0.6, "eval_cer": 0.06}]
    s = plot_training.summarize(hist)
    assert s["meilleur_pas"] == 200 and s["meilleur_cer"] == 0.05 and s["cer_plus_bas_en_fin_d_entrainement"] is False
    plot_training.plot(hist, str(tmp_path / "c.png"))
    assert (tmp_path / "c.png").stat().st_size > 1000


def test_dossier_ner_surchargeable(monkeypatch):
    from app import ml
    monkeypatch.delenv("MEDISCAN_NER_DIR", raising=False)
    assert ml.ner_dir().name == "ner_mediscan"
    monkeypatch.setenv("MEDISCAN_NER_DIR", "/tmp/candidat")
    assert ml.ner_dir() == Path("/tmp/candidat")


def test_ner_v3_structure_et_generalisation(tmp_path):
    from tools import make_ner_v3 as G
    rows = G.build(seed=3, n_train=1500, n_val=60, n_test=80, n_unseen=60)
    assert {r["split"] for r in rows} == {"train", "val", "test", "test_unseen"}
    # modèles de test jamais utilisés à l'entraînement
    used = {s: {r["template"] for r in rows if r["split"] == s} - {-1} for s in ("train", "val", "test", "test_unseen")}
    assert used["train"] & used["test"] == set() and used["train"] & used["test_unseen"] == set()
    assert len(used["train"]) >= 10 and len(used["test"]) >= 3
    for r in rows:
        assert len(r["tokens"]) == len(r["labels"]) and r["tokens"]
        prev = "O"
        for lab in r["labels"]:       # un I-X suit toujours un B-X ou un I-X du même type
            if lab.startswith("I-"):
                assert prev[2:] == lab[2:] and prev != "O", r
            prev = lab
    # aucun mot « rien » du test n'est inconnu de l'entraînement (sinon le modèle l'étiquetterait au hasard)
    cov = G.coverage(rows)
    assert cov["test"]["jamais_vus_a_l_entrainement"] == 0 and cov["test_unseen"]["jamais_vus_a_l_entrainement"] == 0


def test_ner_v3_reproductible():
    from tools import make_ner_v3 as G
    a = G.build(seed=5, n_train=50, n_val=5, n_test=5, n_unseen=5)
    b = G.build(seed=5, n_train=50, n_val=5, n_test=5, n_unseen=5)
    assert a == b
