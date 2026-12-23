"""Remplacement RÉVERSIBLE des poids du TrOCR en place, avec contrôles avant et après.

    python -m tools.basculer_modele verifier  --sauvegarde DOSSIER --nouveau DOSSIER [--md5-sauvegarde X] [--md5-nouveau Y]
    python -m tools.basculer_modele installer --sauvegarde DOSSIER --nouveau DOSSIER [--md5-sauvegarde X] [--md5-nouveau Y]
    python -m tools.basculer_modele restaurer --sauvegarde DOSSIER [--md5-sauvegarde X]
    python -m tools.basculer_modele etat      --sauvegarde DOSSIER [--nouveau DOSSIER]
    python -m tools.basculer_modele identiques --reference A.csv --obtenu B.csv [--colonnes image,pred]

Seul `model.safetensors` est échangé : config.json et le tokenizer du dossier en place sont suivis par Git et ne changent pas.
`installer` refuse si la sauvegarde n'est pas exactement le modèle en place : on ne peut donc jamais perdre l'ancien modèle.
La sauvegarde et le nouveau modèle sont seulement lus. La copie passe par un fichier temporaire contrôlé avant l'échange.
Installer un modèle ne le valide pas : le verdict reste celui de `tools.comparer_modeles`."""
import argparse
import csv
import hashlib
import json
import os
import shutil
import struct
from pathlib import Path

POIDS = "model.safetensors"
EN_PLACE = Path(__file__).resolve().parents[1] / "models" / "trocr_mediscan"
TOKENIZER = ("tokenizer.json", "tokenizer_config.json", "processor_config.json")
CONFIGS = ("config.json", "generation_config.json")
SANS_EFFET = {"transformers_version", "_name_or_path", "dtype", "torch_dtype"}


class BasculeRefusee(Exception):
    pass


def md5(p: Path) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def structure(p: Path) -> dict:
    """{nom du poids: (type, forme)} lu dans l'en-tête du fichier ; refuse un fichier tronqué ou illisible."""
    taille = p.stat().st_size
    with open(p, "rb") as f:
        debut = f.read(8)
        n = struct.unpack("<Q", debut)[0] if len(debut) == 8 else -1
        if not 0 < n <= taille - 8:
            raise BasculeRefusee(f"{p} : en-tête illisible, fichier abîmé")
        try:
            entete = json.loads(f.read(n))
        except ValueError:
            raise BasculeRefusee(f"{p} : en-tête illisible, fichier abîmé") from None
    entete.pop("__metadata__", None)
    if not entete:
        raise BasculeRefusee(f"{p} : aucun poids")
    fin = max(v["data_offsets"][1] for v in entete.values())
    if 8 + n + fin != taille:
        raise BasculeRefusee(f"{p} : taille {taille} au lieu de {8 + n + fin}, fichier tronqué")
    return {k: (v["dtype"], tuple(v["shape"])) for k, v in entete.items()}


def _poids(dossier: Path) -> Path:
    p = Path(dossier) / POIDS
    if not p.is_file():
        raise BasculeRefusee(f"{p} introuvable")
    return p


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _differences(a, b, chemin=""):
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            if k not in SANS_EFFET:
                out += _differences(a.get(k), b.get(k), f"{chemin}.{k}" if chemin else k)
        return out
    return [] if a == b else [f"{chemin} : {a!r} -> {b!r}"]


def controler_md5(dossier: Path, attendu: str | None) -> str:
    h = md5(_poids(dossier))
    if attendu and h != attendu.strip().lower():
        raise BasculeRefusee(f"{dossier} : empreinte {h}, attendue {attendu.strip().lower()}")
    return h


def verifier(sauvegarde: Path, nouveau: Path, md5_sauvegarde=None, md5_nouveau=None) -> dict:
    """Intégrité des deux dossiers et compatibilité. Lève BasculeRefusee au premier problème bloquant."""
    sauvegarde, nouveau = Path(sauvegarde), Path(nouveau)
    s_a, s_b = structure(_poids(sauvegarde)), structure(_poids(nouveau))
    h_a, h_b = controler_md5(sauvegarde, md5_sauvegarde), controler_md5(nouveau, md5_nouveau)
    trace = nouveau / "interpolation.json"
    if trace.exists():
        t = _json(trace)
        if t.get("resultat_poids_md5") != h_b:
            raise BasculeRefusee(f"{nouveau} : les poids ne correspondent plus à interpolation.json")
        if t.get("en_place_poids_md5") != h_a:
            raise BasculeRefusee(f"{nouveau} : modèle calculé à partir d'un autre modèle que cette sauvegarde")
    if s_a != s_b:
        diff = sorted(k for k in set(s_a) | set(s_b) if s_a.get(k) != s_b.get(k))
        raise BasculeRefusee(f"modèles incompatibles : {len(diff)} poids différents par le nom, le type ou la forme (ex. {diff[:3]})")
    for f in TOKENIZER:
        a, b = sauvegarde / f, nouveau / f
        if a.exists() != b.exists() or (a.exists() and _json(a) != _json(b)):
            raise BasculeRefusee(f"modèles incompatibles : {f} diffère")
    ecarts = []
    for f in CONFIGS:
        a, b = sauvegarde / f, nouveau / f
        if a.exists() and b.exists():
            ecarts += [f"{f} : {e}" for e in _differences(_json(a), _json(b))]
    return {"md5_sauvegarde": h_a, "md5_nouveau": h_b, "poids": len(s_a), "ecarts_config": ecarts}


def _echanger(source: Path, en_place: Path, attendu: str):
    """Copie contrôlée puis échange en une seule opération : en cas d'échec, le fichier en place n'a pas bougé."""
    cible, tmp = Path(en_place) / POIDS, Path(en_place) / (POIDS + ".tmp")
    try:
        shutil.copyfile(source, tmp)
        if md5(tmp) != attendu:
            raise BasculeRefusee("copie abîmée : rien n'a été remplacé")
        try:
            os.replace(tmp, cible)
        except PermissionError:
            raise BasculeRefusee(f"{cible} est utilisé : arrêtez le serveur backend puis relancez. Rien n'a été remplacé") from None
    finally:
        tmp.unlink(missing_ok=True)


def installer(sauvegarde: Path, nouveau: Path, en_place: Path = EN_PLACE, md5_sauvegarde=None, md5_nouveau=None) -> dict:
    r = verifier(sauvegarde, nouveau, md5_sauvegarde, md5_nouveau)
    actuel = md5(_poids(en_place))
    if actuel == r["md5_nouveau"]:
        return {**r, "deja": True}
    if actuel != r["md5_sauvegarde"]:
        raise BasculeRefusee(f"le modèle en place ({actuel}) n'est pas celui de la sauvegarde : il serait perdu")
    _echanger(_poids(nouveau), en_place, r["md5_nouveau"])
    return {**r, "deja": False}


def restaurer(sauvegarde: Path, en_place: Path = EN_PLACE, md5_sauvegarde=None) -> str:
    source = _poids(sauvegarde)
    structure(source)
    h = controler_md5(sauvegarde, md5_sauvegarde)
    _echanger(source, en_place, h)
    return h


def etat(sauvegarde: Path, nouveau: Path | None = None, en_place: Path = EN_PLACE) -> str:
    h = md5(_poids(en_place))
    if h == md5(_poids(sauvegarde)):
        return f"ANCIEN modèle en place ({h})"
    if nouveau and h == md5(_poids(nouveau)):
        return f"NOUVEAU modèle en place, à titre expérimental ({h})"
    return f"modèle en place INCONNU ({h})"


def lignes_differentes(reference: Path, obtenu: Path, colonnes=None) -> list:
    """Compare deux CSV ligne à ligne (toutes les colonnes de la référence, ou celles demandées)."""
    def lire(p):
        with open(p, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    a, b = lire(reference), lire(obtenu)
    if not a:
        raise BasculeRefusee(f"{reference} : aucune ligne")
    if len(a) != len(b):
        raise BasculeRefusee(f"{len(a)} lignes dans la référence, {len(b)} obtenues")
    cols = colonnes or list(a[0])
    absentes = [c for c in cols if c not in a[0] or c not in b[0]]
    if absentes:
        raise BasculeRefusee(f"colonnes absentes : {absentes}")
    return [(i + 1, {c: (x[c], y[c]) for c in cols if x[c] != y[c]})
            for i, (x, y) in enumerate(zip(a, b)) if any(x[c] != y[c] for c in cols)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    for nom in ("verifier", "installer", "restaurer", "etat"):
        p = sp.add_parser(nom)
        p.add_argument("--sauvegarde", required=True)
        p.add_argument("--md5-sauvegarde")
        if nom != "restaurer":
            p.add_argument("--nouveau", required=nom != "etat")
            p.add_argument("--md5-nouveau")
    p = sp.add_parser("identiques")
    p.add_argument("--reference", required=True)
    p.add_argument("--obtenu", required=True)
    p.add_argument("--colonnes")
    a = ap.parse_args(argv)
    try:
        if a.cmd in ("verifier", "installer"):
            r = (verifier if a.cmd == "verifier" else installer)(a.sauvegarde, a.nouveau, md5_sauvegarde=a.md5_sauvegarde,
                                                                md5_nouveau=a.md5_nouveau)
            print(f"OK  sauvegarde intacte ({r['md5_sauvegarde']})\nOK  nouveau modèle intact ({r['md5_nouveau']})")
            print(f"OK  compatibles : {r['poids']} poids de mêmes noms, types et formes ; même tokenizer")
            for e in r["ecarts_config"]:
                print("À LIRE  écart de configuration (celle en place est conservée) :", e)
            if a.cmd == "installer":
                print("DÉJÀ INSTALLÉ : rien à faire" if r["deja"] else "INSTALLÉ à titre expérimental (non validé)")
        elif a.cmd == "restaurer":
            print(f"RESTAURÉ : ancien modèle en place ({restaurer(a.sauvegarde, md5_sauvegarde=a.md5_sauvegarde)})")
        elif a.cmd == "etat":
            print(etat(a.sauvegarde, a.nouveau))
        else:
            d = lignes_differentes(a.reference, a.obtenu, a.colonnes.split(",") if a.colonnes else None)
            for i, x in d[:10]:
                print(f"  ligne {i} : {x}")
            if d:
                raise BasculeRefusee(f"{len(d)} ligne(s) différente(s)")
            print("IDENTIQUES")
    except (BasculeRefusee, FileNotFoundError) as e:
        raise SystemExit(f"REFUSÉ : {e}") from None


if __name__ == "__main__":
    main()
