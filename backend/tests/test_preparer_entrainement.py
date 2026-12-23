"""Préparation du mélange d'entraînement TrOCR : contenu attendu et contrôles anti-fuite (tools.preparer_entrainement)."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from PIL import Image

from tools import preparer_entrainement as pe

_n = [0]


def _png(chemin: Path, graine=None):
    """Image bruitée unique (contenu distinct => md5 distinct)."""
    _n[0] += 1
    rng = np.random.default_rng(graine if graine is not None else _n[0] + 1000)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rng.integers(0, 255, (24, 96), dtype=np.uint8)).save(chemin)


def _reel(d: Path, series=("A", "B", "C", "T")):
    """Collecte minimale : A et B en train, C en val, T en test (rédacteur différent)."""
    split = {"A": "train", "B": "train", "C": "val", "T": "test"}
    n = {"A": 4, "B": 4, "C": 3, "T": 3}
    textes, man = [], []
    k = 0
    for s in series:
        for i in range(1, n[s] + 1):
            k += 1
            txt = f"Medic{k} {100 + k} mg {1 + k % 3} fois par jour"
            textes.append({"serie": s, "page": 1, "ligne": i, "text": txt, "split": split[s], "nom": f"Medic{k}"})
            img = f"lignes/{s}_p1_l{i:02d}.png"
            _png(d / img)
            man.append({"image": img, "text": txt, "split": split[s], "serie": s, "redacteur": "AMIE1" if s == "T" else "RANIM",
                        "page": 1, "ligne": i, "photo": f"{s}_p1.jpg"})
    d.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(textes).to_csv(d / "textes.csv", index=False, encoding="utf-8")
    pd.DataFrame(man).to_csv(d / "manifest.csv", index=False, encoding="utf-8")


def _synth(d: Path, n_train=60, n_val=20, n_test=10):
    rows = []
    for sp, n in (("train", n_train), ("val", n_val), ("test", n_test), ("test_unseen", n_test)):
        for i in range(n):
            rid = f"{sp}_{i:03d}"
            _png(d / "images" / f"{rid}.png")
            rows.append({"id": rid, "split": sp, "image": f"images/{rid}.png", "text": f"Synth {sp} {i} 500 mg 2 fois par jour",
                         "style": "abc"[i % 3]})
    d.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(d / "manifest.csv", index=False, encoding="utf-8")


@pytest.fixture
def jeux(tmp_path):
    r, s = tmp_path / "reel", tmp_path / "synth"
    _reel(r)
    _synth(s)
    return r, s, tmp_path / "melange"


def _prep(jeux, **kw):
    r, s, o = jeux
    return pe.preparer(r, s, o, **{"rejeu": 30, "rejeu_val": 10, "repetitions": 5, **kw})


def _hash_dossier(d: Path):
    return {str(p.relative_to(d)): hashlib.md5(p.read_bytes()).hexdigest() for p in sorted(d.rglob("*")) if p.is_file()}


def test_contenu_du_melange(jeux):
    resume = _prep(jeux)
    man = pd.read_csv(jeux[2] / "manifest.csv")
    cpt = man.groupby(["split", "origin"]).size().to_dict()
    assert cpt == {("train", "reel"): 8, ("train", "synth"): 30, ("val_reel", "reel"): 3, ("val_synth", "synth"): 10}
    assert set(man[(man.split == "train") & (man.origin == "reel")].serie) == {"A", "B"}
    assert (man[(man.split == "train") & (man.origin == "reel")].repeat == 5).all()
    assert (man[man.origin == "synth"].repeat == 1).all()
    assert set(man[man.split == "val_reel"].serie) == {"C"}
    assert resume["lignes_train_par_epoque"] == 8 * 5 + 30
    assert all(c["ok"] for c in resume["controles"])
    assert (jeux[2] / "resume.json").exists()
    assert all((jeux[2] / p).exists() for p in man.image)
    assert pe.auditer_melange(jeux[2])["violations"] == []


def test_jamais_de_serie_T_ni_de_test_synthetique(jeux):
    _prep(jeux)
    man = pd.read_csv(jeux[2] / "manifest.csv")
    assert "T" not in set(man.serie)
    assert "AMIE1" not in set(man.redacteur)
    synth = pd.read_csv(jeux[1] / "manifest.csv").set_index("id")
    ids = man[man.origin == "synth"].source_id
    assert set(synth.loc[ids].split) <= {"train", "val"}
    assert set(synth.loc[man[man.split == "train"].query("origin == 'synth'").source_id].split) == {"train"}
    assert set(synth.loc[man[man.split == "val_synth"].source_id].split) == {"val"}


def test_les_sources_ne_sont_pas_modifiees(jeux):
    avant = {"r": _hash_dossier(jeux[0]), "s": _hash_dossier(jeux[1])}
    _prep(jeux)
    assert avant == {"r": _hash_dossier(jeux[0]), "s": _hash_dossier(jeux[1])}


def test_deterministe(jeux, tmp_path):
    _prep(jeux)
    r, s, _ = jeux
    pe.preparer(r, s, tmp_path / "autre", rejeu=30, rejeu_val=10, repetitions=5)
    a = pd.read_csv(jeux[2] / "manifest.csv").sort_values(["split", "source_id"]).reset_index(drop=True)
    b = pd.read_csv(tmp_path / "autre" / "manifest.csv").sort_values(["split", "source_id"]).reset_index(drop=True)
    pd.testing.assert_frame_equal(a.drop(columns="image"), b.drop(columns="image"))


def test_refuse_d_ecraser(jeux):
    _prep(jeux)
    avant = _hash_dossier(jeux[2])
    with pytest.raises(pe.ControleEchoue, match="existe déjà"):
        _prep(jeux)
    assert avant == _hash_dossier(jeux[2])


def test_rejeu_retire_les_textes_de_val_et_test_reels(jeux):
    r, s, o = jeux
    man = pd.read_csv(s / "manifest.csv")
    texte_c = pd.read_csv(r / "manifest.csv").query("serie == 'C'").text.iloc[0]
    texte_t = pd.read_csv(r / "manifest.csv").query("serie == 'T'").text.iloc[0]
    man.loc[0, "text"] = texte_c.upper()  # même texte à la casse près
    man.loc[1, "text"] = texte_t
    man.to_csv(s / "manifest.csv", index=False, encoding="utf-8")
    resume = pe.preparer(r, s, o, rejeu=60, rejeu_val=10, repetitions=5)
    sortie = pd.read_csv(o / "manifest.csv")
    assert resume["retirees"]["texte_reel_val_test"] == 2
    synth_sortie = sortie[sortie.origin == "synth"]
    assert pe.norm(texte_c) not in {pe.norm(t) for t in synth_sortie.text}
    assert pe.norm(texte_t) not in {pe.norm(t) for t in synth_sortie.text}
    assert len(synth_sortie[synth_sortie.split == "train"]) == 58


def test_rejeu_retire_une_image_identique_a_un_test(jeux):
    r, s, o = jeux
    man = pd.read_csv(s / "manifest.csv")
    train0 = man[man.split == "train"].iloc[0]
    test0 = man[man.split == "test"].iloc[0]
    (s / test0.image).write_bytes((s / train0.image).read_bytes())  # même contenu
    resume = pe.preparer(r, s, o, rejeu=60, rejeu_val=10, repetitions=5)
    assert resume["retirees"]["image_identique_test"] == 1
    sortie = pd.read_csv(o / "manifest.csv")
    assert train0.id not in set(sortie.source_id)


def test_val_synth_sans_texte_du_rejeu(jeux):
    r, s, o = jeux
    man = pd.read_csv(s / "manifest.csv")
    v0 = man[man.split == "val"].index[0]
    man.loc[v0, "text"] = man[man.split == "train"].iloc[0].text
    man.to_csv(s / "manifest.csv", index=False, encoding="utf-8")
    resume = pe.preparer(r, s, o, rejeu=60, rejeu_val=30, repetitions=5)
    assert resume["retirees"]["val_synth_texte_dans_rejeu"] == 1
    assert pe.auditer_melange(o)["violations"] == []


def test_refuse_si_le_meme_texte_est_dans_deux_jeux_reels(jeux):
    r, s, o = jeux
    man = pd.read_csv(r / "manifest.csv")
    man.loc[man.serie == "C", "text"] = man[man.serie == "A"].text.iloc[0]
    man.to_csv(r / "manifest.csv", index=False, encoding="utf-8")
    with pytest.raises(pe.ControleEchoue, match="même texte"):
        pe.preparer(r, s, o)
    assert not (o / "manifest.csv").exists()


def test_refuse_une_serie_dans_le_mauvais_jeu(jeux):
    r, s, o = jeux
    man = pd.read_csv(r / "manifest.csv")
    man.loc[man.serie == "T", "split"] = "train"
    man.to_csv(r / "manifest.csv", index=False, encoding="utf-8")
    with pytest.raises(pe.ControleEchoue, match="ne correspond pas"):
        pe.preparer(r, s, o)
    assert not o.exists() or not any(o.iterdir())


def test_refuse_le_meme_redacteur_en_test_et_en_train(jeux):
    r, s, o = jeux
    man = pd.read_csv(r / "manifest.csv")
    man.loc[man.serie == "T", "redacteur"] = "RANIM"
    man.to_csv(r / "manifest.csv", index=False, encoding="utf-8")
    with pytest.raises(pe.ControleEchoue, match="test ne serait plus indépendant"):
        pe.preparer(r, s, o)


def test_refuse_une_ordonnance_entiere(jeux):
    r, s, o = jeux
    man = pd.read_csv(s / "manifest.csv")
    nouveau = "images/ordo_17.png"
    (s / "images" / "ordo_17.png").write_bytes((s / man.image.iloc[0]).read_bytes())
    man.loc[0, "image"] = nouveau
    man.to_csv(s / "manifest.csv", index=False, encoding="utf-8")
    with pytest.raises(pe.ControleEchoue, match="ordonnances entières"):
        pe.preparer(r, s, o)


def test_refuse_sans_ligne_reelle_de_validation(jeux):
    r, s, o = jeux
    man = pd.read_csv(r / "manifest.csv")
    man[man.serie != "C"].to_csv(r / "manifest.csv", index=False, encoding="utf-8")
    with pytest.raises(pe.ControleEchoue, match="validation"):
        pe.preparer(r, s, o)


def test_refuse_images_du_rejeu_absentes(jeux):
    r, s, o = jeux
    for p in (s / "images").glob("train_*.png"):
        p.unlink()
    with pytest.raises(pe.ControleEchoue, match="absentes"):
        pe.preparer(r, s, o)
    assert not (o / "manifest.csv").exists()


def test_verifier_detecte_une_fuite_ajoutee_apres_coup(jeux):
    _prep(jeux)
    o = jeux[2]
    man = pd.read_csv(o / "manifest.csv")
    c = man[man.split == "val_reel"].iloc[0]
    # une image de validation recopiée dans l'entraînement : même contenu
    copie = o / "images" / "reel" / "copie_de_C.png"
    copie.write_bytes((o / c.image).read_bytes())
    nouvelle = {**c.to_dict(), "image": "images/reel/copie_de_C.png", "split": "train", "text": "Autre texte 1 mg"}
    pd.concat([man, pd.DataFrame([nouvelle])]).to_csv(o / "manifest.csv", index=False, encoding="utf-8")
    v = pe.auditer_melange(o)["violations"]
    assert any("image identique" in x for x in v)
    assert any("série" in x for x in v)  # série C parmi les lignes réelles d'entraînement


def test_verifier_detecte_un_texte_commun_train_val(jeux):
    _prep(jeux)
    o = jeux[2]
    man = pd.read_csv(o / "manifest.csv")
    man.loc[(man.split == "val_synth").idxmax(), "text"] = man[(man.split == "train") & (man.origin == "synth")].text.iloc[0]
    man.to_csv(o / "manifest.csv", index=False, encoding="utf-8")
    assert any("à la fois en entraînement et en validation" in x for x in pe.auditer_melange(o)["violations"])


def test_verifier_sans_manifest(tmp_path):
    assert "introuvable" in pe.auditer_melange(tmp_path)["violations"][0]


def test_echantillon_stratifie_proportionnel_et_fixe():
    df = pd.DataFrame({"x": range(100), "style": ["a"] * 70 + ["b"] * 20 + ["c"] * 10})
    e = pe.echantillon_stratifie(df, 50, "style", 7)
    assert e["style"].value_counts().to_dict() == {"a": 35, "b": 10, "c": 5}
    assert list(e.x) == list(pe.echantillon_stratifie(df, 50, "style", 7).x)
    assert list(e.x) != list(pe.echantillon_stratifie(df, 50, "style", 8).x)
    assert len(pe.echantillon_stratifie(df, 500, "style", 7)) == 100
    assert len(pe.echantillon_stratifie(df.drop(columns="style"), 10, "style", 7)) == 10


def test_cli_codes_de_sortie(jeux, capsys):
    r, s, o = jeux
    assert pe.main(["preparer", "--reel", str(r), "--synth", str(s), "--sortie", str(o), "--rejeu", "30", "--rejeu-val", "10",
                    "--repetitions", "5"]) == 0
    assert "Mélange écrit" in capsys.readouterr().out
    assert pe.main(["verifier", "--sortie", str(o)]) == 0
    assert pe.main(["preparer", "--reel", str(r), "--synth", str(s), "--sortie", str(o)]) == 1
    assert "REFUSÉ" in capsys.readouterr().out
    assert json.loads((o / "resume.json").read_text(encoding="utf-8"))["params"]["repetitions"] == 5
