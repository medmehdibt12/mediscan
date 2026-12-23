"""Interpolation de poids entre le modèle TrOCR en place et un candidat (« weight-space ensembling »).

    modèle = (1 - alpha) * modèle_en_place + alpha * candidat

Aucun entraînement : le gain du candidat sur l'écriture réelle est conservé en partie, l'oubli sur le synthétique est
réduit en général. Rien ne garantit qu'un alpha passe les barrières de non-régression : c'est `tools.comparer_modeles`
qui décide. Chaque alpha produit un NOUVEAU dossier ; les deux dossiers d'origine ne sont jamais modifiés.

    python -m tools.interpoler_modeles --en-place C:\\...\\sauvegardes_modeles\\trocr_mediscan_20261222 ^
        --candidat C:\\...\\candidats\\trocr_candidat_20261223 --alphas 0.3,0.5,0.7 --sortie C:\\...\\candidats\\interp_20261223

crée interp_20261223_a030, _a050, _a070 (chacun avec interpolation.json : alpha, empreintes des poids d'origine et du résultat)."""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

POIDS = ("model.safetensors", "pytorch_model.bin")
ECRITS_PAR_LE_MODELE = {"config.json", "generation_config.json", *POIDS}


class InterpolationRefusee(Exception):
    pass


def _flottant(v) -> bool:
    """Vrai pour un tenseur (torch) ou un tableau (numpy) de nombres à virgule."""
    if hasattr(v, "is_floating_point"):
        return bool(v.is_floating_point())
    kind = getattr(getattr(v, "dtype", None), "kind", None)
    return kind == "f"


def interpoler_etats(a: dict, b: dict, alpha: float) -> dict:
    """Mélange deux `state_dict` de même structure. a = modèle en place (alpha = 0), b = candidat (alpha = 1).
    Les entrées qui ne sont pas à virgule (compteurs, indices) sont reprises de `a`. N'altère ni a ni b."""
    if not 0.0 <= alpha <= 1.0:
        raise InterpolationRefusee(f"alpha doit être entre 0 et 1 (reçu {alpha})")
    if set(a) != set(b):
        manque = sorted(set(a) ^ set(b))
        raise InterpolationRefusee(f"les deux modèles n'ont pas les mêmes poids ({len(manque)} différents, ex. {manque[:3]})")
    out = {}
    for k, va in a.items():
        vb = b[k]
        if tuple(va.shape) != tuple(vb.shape):
            raise InterpolationRefusee(f"forme différente pour {k} : {tuple(va.shape)} contre {tuple(vb.shape)}")
        out[k] = ((1.0 - alpha) * va + alpha * vb) if _flottant(va) else va
    return out


def nom_sortie(base: Path, alpha: float) -> Path:
    return base.with_name(f"{base.name}_a{round(alpha * 100):03d}")


def _md5(p: Path) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def _poids(dossier: Path) -> Path:
    p = next((dossier / n for n in POIDS if (dossier / n).exists()), None)
    if p is None:
        raise InterpolationRefusee(f"aucun fichier de poids dans {dossier}")
    return p


def valider_alphas(texte: str):
    try:
        alphas = [float(x) for x in texte.split(",") if x.strip()]
    except ValueError:
        raise InterpolationRefusee(f"alphas illisibles : {texte!r}")
    if not alphas or any(not 0.0 < a < 1.0 for a in alphas):
        raise InterpolationRefusee("donnez des alphas strictement entre 0 et 1, ex. 0.3,0.5,0.7")
    return alphas


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--en-place", required=True, help="dossier du modèle actuel (ou de sa sauvegarde)")
    ap.add_argument("--candidat", required=True, help="dossier du candidat")
    ap.add_argument("--alphas", default="0.3,0.5,0.7")
    ap.add_argument("--sortie", required=True, help="préfixe des nouveaux dossiers (_a030, _a050 ... sont ajoutés)")
    a = ap.parse_args()
    d_a, d_b, base = Path(a.en_place), Path(a.candidat), Path(a.sortie)
    alphas = valider_alphas(a.alphas)
    sorties = [nom_sortie(base, x) for x in alphas]
    deja = [str(s) for s in sorties if s.exists()]
    if deja:
        raise SystemExit(f"Ces dossiers existent déjà, rien n'est écrasé : {', '.join(deja)}")
    w_a, w_b = _poids(d_a), _poids(d_b)
    md5_a, md5_b = _md5(w_a), _md5(w_b)

    from transformers import VisionEncoderDecoderModel
    ma = VisionEncoderDecoderModel.from_pretrained(d_a)
    mb = VisionEncoderDecoderModel.from_pretrained(d_b)
    # copies : state_dict() renvoie les tenseurs eux-mêmes, que load_state_dict() réécrirait sur place
    sa = {k: v.detach().clone() for k, v in ma.state_dict().items()}
    sb = {k: v.detach().clone() for k, v in mb.state_dict().items()}
    for alpha, sortie in zip(alphas, sorties):
        mix = interpoler_etats(sa, sb, alpha)
        ma.load_state_dict(mix, strict=True)
        sortie.mkdir(parents=True)
        ma.save_pretrained(sortie)
        for f in d_a.iterdir():  # processeur et tokenizer du modèle en place
            if f.is_file() and f.name not in ECRITS_PAR_LE_MODELE:
                shutil.copy2(f, sortie / f.name)
        meta = {"alpha": alpha, "en_place": str(d_a), "en_place_poids_md5": md5_a, "candidat": str(d_b),
                "candidat_poids_md5": md5_b, "resultat_poids_md5": _md5(_poids(sortie)),
                "formule": "(1 - alpha) * en_place + alpha * candidat"}
        (sortie / "interpolation.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"alpha={alpha} -> {sortie}  (poids md5 {meta['resultat_poids_md5']})")
        ma.load_state_dict(sa, strict=True)  # remet le modèle en place avant l'alpha suivant
    # le modèle en place et le candidat n'ont pas été modifiés sur disque
    assert _md5(w_a) == md5_a and _md5(w_b) == md5_b, "un dossier d'origine a changé : arrêtez-vous"
    print("Dossiers d'origine intacts (empreintes identiques).")


if __name__ == "__main__":
    main()
