"""Collecte d'écriture manuscrite réelle pour affiner le TrOCR : feuilles à recopier -> photos -> lignes + manifest.csv.

    python -m tools.collecte_ecriture feuilles  --sortie ..\\data\\ecriture_reelle
    python -m tools.collecte_ecriture decouper  --sortie ..\\data\\ecriture_reelle --redacteur RANIM  PHOTOS_OU_DOSSIER...
    python -m tools.collecte_ecriture verifier  --sortie ..\\data\\ecriture_reelle

`feuilles` écrit feuille_A.pdf, feuille_B.pdf, feuille_C.pdf, feuille_T.pdf et textes.csv (la vérité : le texte de chaque cadre).
`decouper` redresse chaque photo, découpe les cadres, recadre sur l'encre et met à jour manifest.csv (colonnes `image,text,split`
lues par ml/trocr/train_trocr.py, plus serie, redacteur, page, ligne, photo). `verifier` contrôle qu'aucune fuite ne
fausse la mesure : mêmes personnes en test et en entraînement, mêmes textes dans deux jeux, mêmes noms écrits dans deux jeux.
Séries : A et B = entraînement, C = choix du meilleur modèle, T = test (à faire écrire par d'AUTRES personnes)."""
import argparse
import glob
import re
import sys
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ai.vision import feuille as fe  # noqa: E402

RACINE = Path(__file__).resolve().parents[2]
COLS = ["image", "text", "split", "serie", "redacteur", "page", "ligne", "photo"]
SPLIT_DE_SERIE = {s: v[1] for s, v in fe.SERIES.items()}


def lire_image(p: Path):
    """cv2.imread échoue sur les chemins avec accents sous Windows : on décode les octets nous-mêmes."""
    return cv2.imdecode(np.fromfile(str(p), dtype=np.uint8), cv2.IMREAD_COLOR)


def ecrire_png(p: Path, img) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise OSError(f"écriture impossible : {p}")
    p.write_bytes(buf.tobytes())


# ------------------------------------------------------------------------------------------------------------ feuilles
def ecrire_feuilles(sortie: Path, racine: Path = RACINE, seed: int = 7, png: bool = False, noms=None) -> pd.DataFrame:
    from PIL import Image
    sortie = Path(sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    textes = fe.generer_textes(noms or fe.charger_noms(racine), seed)
    lignes = []
    for serie, lst in textes.items():
        pages = []
        for p in range(1, fe.nb_pages(serie) + 1):
            part = lst[(p - 1) * fe.LIGNES_PAR_PAGE:p * fe.LIGNES_PAR_PAGE]
            img = fe.rendre_page(serie, p, [x["text"] for x in part])
            pages.append(Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)))
            if png:
                pages[-1].save(sortie / f"feuille_{serie}_p{p}.png")
            for i, x in enumerate(part):
                lignes.append({"serie": serie, "page": p, "ligne": i + 1, "text": x["text"], "split": x["split"], "nom": x["nom"]})
        pages[0].save(sortie / f"feuille_{serie}.pdf", "PDF", resolution=fe.DPI, save_all=True, append_images=pages[1:])
    df = pd.DataFrame(lignes)
    df.to_csv(sortie / "textes.csv", index=False, encoding="utf-8")
    return df


# ------------------------------------------------------------------------------------------------------------ découpage
def _photos(chemins) -> list[Path]:
    out = []
    for c in chemins:
        p = Path(c)
        out += sorted(f for f in p.iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png")) if p.is_dir() else [p]
    return out


def _apercu(canon_lignes, canon, sortie: Path):
    """Feuille redressée réduite, cadres colorés : vert = ok, rouge = vide, orange = écriture qui déborde."""
    vis = canon.copy()
    for i, ln in enumerate(canon_lignes):
        x1, y1, x2, y2 = fe.boite_ligne(i)
        coul = {"ok": (0, 160, 0), "vide": (0, 0, 220), "deborde": (0, 140, 255)}[ln.statut]
        cv2.rectangle(vis, (x1, y1), (x2, y2), coul, 6)
        if ln.boite:
            cv2.rectangle(vis, ln.boite[:2], ln.boite[2:], coul, 3)
    ecrire_png(sortie, cv2.resize(vis, None, fx=0.4, fy=0.4, interpolation=cv2.INTER_AREA))


def decouper_photos(sortie: Path, photos, redacteur: str, retouche: str = "auto", serie_page=None, apercu: bool = False) -> dict:
    """Découpe les photos et met à jour le manifest. Renvoie un rapport {photos: [...], ajoutees: n}."""
    sortie = Path(sortie)
    if not re.fullmatch(r"[A-Za-z0-9_\-]{1,20}", redacteur):
        raise ValueError("--redacteur : lettres, chiffres, _ et - seulement (20 au plus), sans accent ni espace")
    textes = pd.read_csv(sortie / "textes.csv", encoding="utf-8").fillna("")
    vrai = {(r.serie, int(r.page), int(r.ligne)): r.text for r in textes.itertuples()}
    rapport, nouvelles = [], {}
    for ph in _photos(photos):
        info = {"photo": ph.name, "erreur": None}
        rapport.append(info)
        img = lire_image(ph)
        if img is None:
            info["erreur"] = "image illisible (format non pris en charge ? essayez .jpg ou .png)"
            continue
        try:
            serie, page, lignes, nette = fe.traiter_photo(img, retouche, serie_page)
        except fe.FeuilleIllisible as e:
            info["erreur"] = str(e)
            continue
        info.update(serie=serie, page=page, nettete=round(nette), ok=0, vides=[], debordent=[])
        if (serie, redacteur, page) in nouvelles:
            info["avertissement"] = "même page déjà vue dans ce lot : la dernière photo est gardée"
        lot = []
        for ln in lignes:
            if ln.statut == "vide":
                info["vides"].append(ln.ligne)
            elif ln.statut == "deborde":
                info["debordent"].append(ln.ligne)
            else:
                nom = f"{serie}_{redacteur}_p{page}_l{ln.ligne:02d}.png"
                ecrire_png(sortie / "lignes" / nom, ln.image)
                lot.append({"image": f"lignes/{nom}", "text": vrai[(serie, page, ln.ligne)], "split": SPLIT_DE_SERIE[serie],
                            "serie": serie, "redacteur": redacteur, "page": page, "ligne": ln.ligne, "photo": ph.name})
                info["ok"] += 1
        nouvelles[(serie, redacteur, page)] = lot
        if apercu:
            canon = fe.redresser(img)[0]
            _apercu(lignes, canon, sortie / "apercu" / f"{ph.stem}.png")
    man_p = sortie / "manifest.csv"
    man = pd.read_csv(man_p, encoding="utf-8") if man_p.exists() else pd.DataFrame(columns=COLS)
    for (serie, red, page), lot in nouvelles.items():       # une page re-photographiée REMPLACE ses anciennes lignes
        man = man[~((man.serie == serie) & (man.redacteur == red) & (man.page == page))]
        man = pd.concat([man, pd.DataFrame(lot, columns=COLS)], ignore_index=True)
    man.sort_values(["serie", "redacteur", "page", "ligne"]).to_csv(man_p, index=False, encoding="utf-8")
    return {"photos": rapport, "ajoutees": sum(len(v) for v in nouvelles.values())}


# ------------------------------------------------------------------------------------------------------------- contrôle
def verifier(sortie: Path) -> dict:
    """Contrôles anti-fuite. Renvoie {violations, avertissements, resume}."""
    sortie = Path(sortie)
    if not (sortie / "textes.csv").exists():
        return {"violations": [f"textes.csv absent de {sortie}"], "avertissements": [], "resume": []}
    textes = pd.read_csv(sortie / "textes.csv", encoding="utf-8").fillna("")
    if not (sortie / "manifest.csv").exists():
        return {"violations": [], "resume": [],
                "avertissements": ["manifest.csv absent : aucune photo n'a encore été découpée (commande `decouper`)"]}
    man = pd.read_csv(sortie / "manifest.csv", encoding="utf-8").fillna("")
    viol, avert = [], []
    for r in man.itertuples():
        if not (sortie / r.image).exists():
            viol.append(f"image absente : {r.image}")
        if SPLIT_DE_SERIE.get(r.serie) != r.split:
            viol.append(f"{r.image} : le jeu « {r.split} » ne correspond pas à la série {r.serie}")
    train_val = man[man.split.isin(["train", "val"])]
    test = man[man.split == "test"]
    if len(test) == 0:
        avert.append("aucune ligne de test : faites écrire la série T par d'AUTRES personnes avant de comparer les modèles")
    for w in sorted(set(test.redacteur) & set(train_val.redacteur)):
        viol.append(f"« {w} » écrit à la fois en test et en entraînement/validation : le test ne serait plus indépendant")
    for t, g in man.groupby(man.text.str.lower()):
        if g.split.nunique() > 1:
            viol.append(f"même texte dans plusieurs jeux : « {t} » ({', '.join(sorted(g.split.unique()))})")
    noms = textes.merge(man[["serie", "page", "ligne", "split"]], on=["serie", "page", "ligne"], suffixes=("_t", ""))
    noms = noms[noms.nom != ""]
    par_jeu = {s: set(noms[noms.split == s].nom.str.lower()) for s in ("train", "val", "test")}
    for a, b in (("train", "val"), ("train", "test"), ("val", "test")):
        for n in sorted(par_jeu[a] & par_jeu[b]):
            viol.append(f"le nom « {n} » est écrit en {a} et en {b}")
    attendu = textes.groupby("serie").size().to_dict()
    resume = []
    for (split, serie, red), g in man.groupby(["split", "serie", "redacteur"]):
        resume.append({"split": split, "serie": serie, "redacteur": red, "lignes": len(g), "attendues": int(attendu.get(serie, 0))})
    return {"violations": viol, "avertissements": avert, "resume": resume}


# ---------------------------------------------------------------------------------------------------------------- CLI
def developper_photos(motifs):
    """PowerShell ne remplace pas les jokers (*.jpg) : on le fait ici. Un motif sans fichier trouvé est gardé tel quel (erreur claire plus loin)."""
    out = []
    for m in motifs:
        trouves = sorted(glob.glob(m)) if any(c in m for c in "*?[") else []
        out.extend(trouves or [m])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("feuilles", help="génère les feuilles à imprimer (PDF) et textes.csv")
    f.add_argument("--sortie", required=True)
    f.add_argument("--seed", type=int, default=7)
    f.add_argument("--png", action="store_true", help="écrit aussi une image par page")
    d = sub.add_parser("decouper", help="découpe les photos de feuilles et met à jour manifest.csv")
    d.add_argument("--sortie", required=True)
    d.add_argument("--redacteur", required=True, help="identifiant de la personne qui a écrit (ex. RANIM, AMIE1)")
    d.add_argument("--retouche", default="auto", choices=["auto", "off"])
    d.add_argument("--serie")
    d.add_argument("--page", type=int)
    d.add_argument("--apercu", action="store_true", help="écrit une image de contrôle par photo (cadres colorés)")
    d.add_argument("photos", nargs="+")
    v = sub.add_parser("verifier", help="contrôles anti-fuite sur manifest.csv")
    v.add_argument("--sortie", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "feuilles":
        df = ecrire_feuilles(Path(a.sortie), seed=a.seed, png=a.png)
        print(df.groupby("serie").size().to_string())
        print(f"Feuilles et textes.csv écrits dans {a.sortie}")
        return 0
    if a.cmd == "decouper":
        sp = (a.serie, a.page) if a.serie and a.page else None
        rap = decouper_photos(Path(a.sortie), developper_photos(a.photos), a.redacteur, a.retouche, sp, a.apercu)
        for p in rap["photos"]:
            if p["erreur"]:
                print(f"{p['photo']} : REFUSÉE - {p['erreur']}")
                continue
            print(f"{p['photo']} : série {p['serie']}, page {p['page']} : {p['ok']} lignes gardées, vides {p['vides'] or '-'}, "
                  f"qui débordent {p['debordent'] or '-'} (netteté {p['nettete']})" + (f" [{p['avertissement']}]" if p.get("avertissement") else ""))
        print(f"{rap['ajoutees']} lignes ajoutées au manifest.")
        return 0 if all(not p["erreur"] for p in rap["photos"]) else 1
    r = verifier(Path(a.sortie))
    for x in r["resume"]:
        print(f"{x['split']:5s} série {x['serie']} {x['redacteur']:12s} {x['lignes']:3d} / {x['attendues']} lignes")
    for x in r["avertissements"]:
        print("ATTENTION :", x)
    for x in r["violations"]:
        print("ERREUR :", x)
    print("Contrôle", "ÉCHOUÉ" if r["violations"] else "OK")
    return 1 if r["violations"] else 0


if __name__ == "__main__":
    sys.exit(main())
