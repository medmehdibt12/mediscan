"""Remplacement réversible des poids TrOCR (tools.basculer_modele) : contrôles, échange, retour arrière, refus sans dégât."""
import json
import struct

import pytest

from tools import basculer_modele as bm


def _ecrire(d, valeur, forme=(2, 2), nom="encoder.w", tok="t"):
    d.mkdir(parents=True, exist_ok=True)
    n = 1
    for x in forme:
        n *= x
    data = struct.pack(f"<{n}f", *[valeur] * n)
    h = json.dumps({"__metadata__": {"format": "pt"}, nom: {"dtype": "F32", "shape": list(forme), "data_offsets": [0, len(data)]}}).encode()
    (d / bm.POIDS).write_bytes(struct.pack("<Q", len(h)) + h + data)
    for f in bm.TOKENIZER:
        (d / f).write_text(json.dumps({"v": tok}), encoding="utf-8")
    for f in bm.CONFIGS:
        (d / f).write_text(json.dumps({"max_length": 64, "transformers_version": str(valeur)}), encoding="utf-8")
    return d


@pytest.fixture
def trio(tmp_path):
    """(sauvegarde, nouveau, en_place) : en place = sauvegarde."""
    return _ecrire(tmp_path / "sauv", 1.0), _ecrire(tmp_path / "neuf", 2.0), _ecrire(tmp_path / "place", 1.0)


def _md5s(*dossiers):
    return [{f.name: bm.md5(f) for f in d.iterdir()} for d in dossiers]


def test_installer_puis_restaurer(trio):
    s, n, p = trio
    avant = _md5s(s, n, p)
    r = bm.installer(s, n, p)
    assert not r["deja"] and bm.md5(p / bm.POIDS) == bm.md5(n / bm.POIDS)
    assert "NOUVEAU" in bm.etat(s, n, p)
    # seuls les poids en place ont changé
    apres = _md5s(s, n, p)
    assert apres[:2] == avant[:2]
    assert {k for k in avant[2] if avant[2][k] != apres[2][k]} == {bm.POIDS}
    bm.restaurer(s, p)
    assert _md5s(s, n, p) == avant and "ANCIEN" in bm.etat(s, n, p)


def test_installer_deux_fois_ne_fait_rien(trio):
    s, n, p = trio
    bm.installer(s, n, p)
    assert bm.installer(s, n, p)["deja"]


def test_refus_si_la_sauvegarde_n_est_pas_le_modele_en_place(trio, tmp_path):
    s, n, _ = trio
    autre = _ecrire(tmp_path / "autre", 9.0)
    avant = _md5s(autre)
    with pytest.raises(bm.BasculeRefusee, match="serait perdu"):
        bm.installer(s, n, autre)
    assert _md5s(autre) == avant and "INCONNU" in bm.etat(s, n, autre)


@pytest.mark.parametrize("lequel", ["md5_sauvegarde", "md5_nouveau"])
def test_empreinte_inattendue_refusee(trio, lequel):
    s, n, p = trio
    with pytest.raises(bm.BasculeRefusee, match="attendue"):
        bm.installer(s, n, p, **{lequel: "0" * 32})
    assert "ANCIEN" in bm.etat(s, n, p)


def test_empreinte_en_majuscules_acceptee(trio):
    s, n, _ = trio
    assert bm.verifier(s, n, md5_sauvegarde=bm.md5(s / bm.POIDS).upper())["poids"] == 1


def test_fichier_tronque_refuse(trio):
    s, n, p = trio
    f = n / bm.POIDS
    f.write_bytes(f.read_bytes()[:-3])
    with pytest.raises(bm.BasculeRefusee, match="tronqué"):
        bm.installer(s, n, p)


def test_fichier_illisible_refuse(trio):
    s, n, _ = trio
    (n / bm.POIDS).write_bytes(b"abc")
    with pytest.raises(bm.BasculeRefusee, match="illisible"):
        bm.verifier(s, n)


@pytest.mark.parametrize("kw", [{"forme": (4, 1)}, {"nom": "autre.w"}])
def test_structure_incompatible_refusee(trio, tmp_path, kw):
    s, _, _ = trio
    with pytest.raises(bm.BasculeRefusee, match="incompatibles"):
        bm.verifier(s, _ecrire(tmp_path / "x", 2.0, **kw))


def test_tokenizer_different_refuse(trio, tmp_path):
    s, _, _ = trio
    with pytest.raises(bm.BasculeRefusee, match="tokenizer"):
        bm.verifier(s, _ecrire(tmp_path / "x", 2.0, tok="autre"))


def test_ecart_de_config_signale_mais_pas_la_version(trio):
    s, n, _ = trio
    assert bm.verifier(s, n)["ecarts_config"] == []
    (n / "generation_config.json").write_text(json.dumps({"max_length": 20}), encoding="utf-8")
    assert bm.verifier(s, n)["ecarts_config"] == ["generation_config.json : max_length : 64 -> 20"]


def test_trace_d_interpolation_controlee(trio):
    s, n, _ = trio
    t = {"resultat_poids_md5": bm.md5(n / bm.POIDS), "en_place_poids_md5": bm.md5(s / bm.POIDS)}
    (n / "interpolation.json").write_text(json.dumps(t), encoding="utf-8")
    bm.verifier(s, n)
    (n / "interpolation.json").write_text(json.dumps({**t, "en_place_poids_md5": "x"}), encoding="utf-8")
    with pytest.raises(bm.BasculeRefusee, match="autre modèle"):
        bm.verifier(s, n)


def test_fichier_utilise_par_le_serveur_rien_n_est_remplace(trio, monkeypatch):
    s, n, p = trio
    avant = _md5s(p)

    def occupe(*_):
        raise PermissionError
    monkeypatch.setattr(bm.os, "replace", occupe)
    with pytest.raises(bm.BasculeRefusee, match="arrêtez le serveur"):
        bm.installer(s, n, p)
    assert _md5s(p) == avant  # ni poids modifiés, ni fichier temporaire oublié


def test_comparaison_de_csv(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    a.write_text("image,pred,conf\nx,Doliprane,0.9\n", encoding="utf-8")
    b.write_text("image,pred,conf\nx,Doliprane,0.8\n", encoding="utf-8")
    assert bm.lignes_differentes(a, b, ["image", "pred"]) == []
    assert bm.lignes_differentes(a, b) == [(1, {"conf": ("0.9", "0.8")})]
    with pytest.raises(SystemExit, match="REFUSÉ"):
        bm.main(["identiques", "--reference", str(a), "--obtenu", str(b)])
    b.write_text("image,pred,conf\n", encoding="utf-8")
    with pytest.raises(bm.BasculeRefusee, match="lignes"):
        bm.lignes_differentes(a, b)
