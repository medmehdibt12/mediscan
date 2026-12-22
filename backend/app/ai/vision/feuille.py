"""Feuilles de collecte d'écriture manuscrite : génération, redressement de la photo et découpage en lignes.

But : fabriquer des lignes d'écriture RÉELLE dont le texte est connu d'avance (la personne recopie un texte imprimé), pour
affiner le TrOCR sans rien annoter à la main. Une feuille A4 porte :
  - 4 carrés noirs aux coins (le 4e, en bas à droite, est plus grand : il donne l'orientation de la photo) ;
  - un code de 8 cases (série + page) pour reconnaître la feuille automatiquement ;
  - 12 lignes : le texte à recopier (imprimé, au-dessus) et un cadre clair où écrire.
La photo est redressée grâce aux carrés, chaque cadre est découpé, puis recadré sur l'encre. Rien ici n'a besoin de torch."""
from __future__ import annotations

import hashlib
import itertools
import random
import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

DPI = 300


def mm(v: float) -> int:
    return int(round(v * DPI / 25.4))


PAGE_W, PAGE_H = mm(210), mm(297)
MARGE = mm(14)                       # distance du centre des carrés aux bords
REPERE, REPERE_BR = mm(11), mm(15)   # côté des carrés ; le 4e (bas droite) est plus grand
LIGNES_PAR_PAGE = 12
Y0, PAS, H_INVITE, H_CADRE = mm(58), mm(18), mm(5), mm(12.5)
X0, X1 = mm(20), mm(190)
INSET = mm(1.5)                      # on ne découpe pas le trait du cadre
CODE_X0, CODE_Y, CELL, GAP = mm(134), mm(24), mm(5), mm(1.5)
MAX_CAR = 42                         # au-delà, une écriture normale ne tient plus dans le cadre
# série -> (nombre de lignes, split). A et B servent à entraîner, C à choisir le meilleur modèle, T à tester (autres personnes).
SERIES = {"A": (60, "train"), "B": (60, "train"), "C": (36, "val"), "T": (60, "test")}
SERIE_IDX = "ABCT"

CENTRES = {"TL": (MARGE, MARGE), "TR": (PAGE_W - MARGE, MARGE), "BR": (PAGE_W - MARGE, PAGE_H - MARGE),
           "BL": (MARGE, PAGE_H - MARGE)}


class FeuilleIllisible(Exception):
    """La photo ne peut pas servir (carrés des coins introuvables, feuille déformée...). Le message dit quoi refaire."""


# ---------------------------------------------------------------------------------------------------------------- textes
DOSES_TYPIQUES = ["5 mg", "10 mg", "20 mg", "40 mg", "50 mg", "100 mg", "200 mg", "250 mg", "400 mg", "500 mg", "625 mg",
                  "850 mg", "1000 mg", "1 g", "100 µg", "0,1 %"]
QTE = ["1 cp", "2 cp", "1/2 cp", "1 gélule", "2 gélules", "1 sachet", "1 c. à café", "1 c. à soupe", "2 bouffées",
       "1 ampoule", "10 gouttes", "1 comprimé", "2 comprimés"]
FREQ = ["1 fois/jour", "2 fois/jour", "3 fois/jour", "matin et soir", "le soir", "le matin", "toutes les 8 h",
        "toutes les 6 h", "toutes les 12 h", "3 fois par jour", "au coucher", "midi et soir", "après les repas",
        "avant les repas", "si besoin", "si douleur", "si fièvre", "4 fois/jour"]
DUREE = ["pendant 3 jours", "pendant 5 jours", "pendant 7 jours", "7 jours", "10 jours", "pendant 14 jours", "pendant 1 mois",
         "pendant 2 semaines", "15 j", "5 j", "3 mois", "pendant 10 jours"]
# (modèle, poids). Les modèles reprennent la forme des lignes d'ordonnance réelles, numéro de liste compris (« 2) Aerius 5 mg »).
MODELES = [("{nom} {dose}", 25), ("{nom} {dose} {qte} {freq}", 18), ("{nom} {dose} {duree}", 8), ("{qte} {freq}", 15),
           ("{qte} {freq} {duree}", 14), ("{duree}", 4), ("{n}) {nom} {dose}", 12), ("{n}) {nom} {qte} {freq}", 4)]
_DOSE_RE = re.compile(r"^(\d+(?:[.,]\d+)?)\s*(mg|g|µg|mcg|%)$", re.I)
_NOM_RE = re.compile(r"^[A-Za-zÀ-ÿ\-]{4,15}( [A-Za-zÀ-ÿ\-]{2,10})?$")
NOMS_DE_SECOURS = ["Doliprane", "Spasfon", "Efferalgan", "Augmentin", "Clamoxyl", "Voltarène", "Smecta", "Aerius", "Inexium",
                   "Ventoline", "Mopral", "Zyrtec", "Nurofen", "Gaviscon", "Flagyl", "Bepanthen", "Rhinathiol", "Hextril"]


def pool_du_nom(nom: str) -> str:
    """Un nom appartient À VIE à un seul groupe, par son empreinte : les noms de val et de test ne sont jamais écrits dans
    les feuilles d'entraînement."""
    h = int(hashlib.sha1(nom.strip().lower().encode("utf-8")).hexdigest(), 16) % 6
    return "test" if h == 0 else ("val" if h == 1 else "train")


def _dose_simple(s) -> str | None:
    m = _DOSE_RE.match(str(s or "").strip())
    return f"{m.group(1).replace('.', ',')} {m.group(2).lower().replace('mcg', 'µg')}" if m else None


def charger_noms(racine: Path) -> list[tuple[str, str | None]]:
    """(nom, dose) de médicaments vendus en Tunisie (répertoire ANMPS, marques de référence) + catalogue de départ."""
    import pandas as pd
    out: dict[str, str | None] = {}
    p = Path(racine) / "data" / "tunisia" / "anmps_generiques_2024.csv"
    if p.exists():
        d = pd.read_csv(p).fillna("")
        for _, r in d[d["role"] == "R"].iterrows():
            b = str(r["brand"]).strip()
            if _NOM_RE.match(b):
                b = " ".join(w.capitalize() for w in b.split())
                out.setdefault(b, _dose_simple(r["strength"]))
    p = Path(racine) / "data" / "drugs" / "drugs_v1.csv"
    if p.exists():
        for b in pd.read_csv(p)["brand_name"].astype(str):
            nom, dose = re.sub(r"\s*\d.*$", "", b).strip(), _dose_simple(re.sub(r"^\D+?\s*(?=\d)", "", b).replace("mg", " mg"))
            if _NOM_RE.match(nom):
                out.setdefault(nom, dose)
    if not out:
        out = {n: None for n in NOMS_DE_SECOURS}
    return sorted(out.items())


def generer_textes(noms: list[tuple[str, str | None]], seed: int = 7) -> dict[str, list[dict]]:
    """Textes de toutes les séries, déterministes et DISJOINTS (aucun texte ne se retrouve dans deux séries).
    A, B : noms du groupe « train » ; C : groupe « val » ; T : groupe « test »."""
    rng = random.Random(seed)
    groupes = {g: [x for x in noms if pool_du_nom(x[0]) == g] for g in ("train", "val", "test")}
    for g, lst in groupes.items():
        if not lst:
            raise ValueError(f"aucun nom dans le groupe « {g} » : liste de médicaments trop courte")
    deja, res = set(), {}
    for serie, (n, split) in SERIES.items():
        pool = list(groupes[split])
        rng.shuffle(pool)
        k, lignes = 0, []
        modeles, poids = zip(*MODELES)
        while len(lignes) < n:
            for _ in range(200):
                mod = rng.choices(modeles, poids)[0]
                nom = dose_nom = None
                if "{nom}" in mod:
                    nom, dose_nom = pool[k % len(pool)]
                dose = dose_nom if (dose_nom and rng.random() < 0.6) else rng.choice(DOSES_TYPIQUES)
                txt = mod.format(nom=nom, dose=dose, qte=rng.choice(QTE), freq=rng.choice(FREQ), duree=rng.choice(DUREE),
                                 n=rng.choice([1, 2, 3]))
                if len(txt) <= MAX_CAR and txt.lower() not in deja:
                    break
            else:
                continue
            if nom:
                k += 1
            deja.add(txt.lower())
            lignes.append({"text": txt, "split": split, "nom": nom or ""})
        res[serie] = lignes
    return res


def nb_pages(serie: str) -> int:
    return -(-SERIES[serie][0] // LIGNES_PAR_PAGE)


# --------------------------------------------------------------------------------------------------------------- dessin
def _police(px: int):
    for p in ("C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", "DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(p, px)
        except OSError:
            continue
    return ImageFont.load_default(size=px)


def code_page(serie: str, page: int) -> int:
    s, p = SERIE_IDX.index(serie), page - 1
    if not 0 <= p < 8:
        raise ValueError("une série ne dépasse pas 8 pages")
    return (s << 6) | (p << 3) | ((s * 5 + p * 3 + 1) % 8)


def lire_code(v: int):
    s, p, c = (v >> 6) & 3, (v >> 3) & 7, v & 7
    return (SERIE_IDX[s], p + 1) if c == (s * 5 + p * 3 + 1) % 8 else None


def _cases_code():
    return [(CODE_X0 + i * (CELL + GAP), CODE_Y) for i in range(8)]


def boite_ligne(i: int) -> tuple[int, int, int, int]:
    """Cadre d'écriture de la ligne i (0..11) en pixels de la feuille redressée, sans le trait du cadre."""
    y = Y0 + i * PAS + H_INVITE
    return X0 + INSET, y + INSET, X1 - INSET, y + H_CADRE - INSET


def rendre_page(serie: str, page: int, textes: list[str]) -> np.ndarray:
    """Image BGR d'une page (300 dpi). `textes` : les textes de CETTE page (12 au plus)."""
    im = Image.new("RGB", (PAGE_W, PAGE_H), "white")
    d = ImageDraw.Draw(im)
    for nom, (cx, cy) in CENTRES.items():
        c = (REPERE_BR if nom == "BR" else REPERE) // 2
        d.rectangle([cx - c, cy - c, cx + c, cy + c], fill="black")
    d.text((mm(20), mm(22)), "MediScan · collecte d'écriture", fill=(30, 30, 30), font=_police(mm(5.5)))
    d.text((mm(20), mm(31)), f"Série {serie} · page {page}/{nb_pages(serie)}", fill=(30, 30, 30), font=_police(mm(4.5)))
    consigne = ("Recopiez à la main chaque texte entre guillemets, dans le cadre juste en dessous, au stylo noir ou bleu, à votre "
                "écriture habituelle, sans les guillemets ni le numéro gris du bord. Un texte par cadre ; ne dépassez pas du cadre. "
                "Ne cachez aucun des 4 carrés noirs. Textes fictifs : ils servent à entraîner la lecture, ils n'ont aucune valeur médicale.")
    mots, ligne, y = consigne.split(), "", mm(38)
    for w in mots:
        if d.textlength(ligne + " " + w, font=_police(mm(3.4))) > mm(170):
            d.text((mm(20), y), ligne.strip(), fill=(70, 70, 70), font=_police(mm(3.4)))
            ligne, y = "", y + mm(5)
        ligne += " " + w
    d.text((mm(20), y), ligne.strip(), fill=(70, 70, 70), font=_police(mm(3.4)))
    v = code_page(serie, page)
    for i, (x, y) in enumerate(_cases_code()):
        d.rectangle([x, y, x + CELL, y + CELL], outline=(90, 90, 90), width=2, fill="black" if (v >> (7 - i)) & 1 else "white")
    pol = _police(mm(3.8))
    for i, t in enumerate(textes[:LIGNES_PAR_PAGE]):
        y = Y0 + i * PAS
        d.text((mm(9), y + mm(0.6)), str((page - 1) * LIGNES_PAR_PAGE + i + 1), fill=(150, 150, 150), font=_police(mm(3)))
        d.text((X0, y), f"« {t} »", fill=(40, 40, 40), font=pol)
        d.rectangle([X0, y + H_INVITE, X1, y + H_CADRE + H_INVITE - mm(1)], outline=(165, 165, 165), width=3)
    return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)


# ------------------------------------------------------------------------------------------------------- redressement
def _candidats(gray):
    """Carrés noirs entourés de papier clair. Le fond de la photo (table, tissu) peut être sombre : on ne cherche donc pas
    « ce qui est sombre » mais un bloc plein et carré dont l'entourage est au moins 1,6 fois plus clair (photos sombres : le noir imprimé sort à ~70 sur un papier à ~150)."""
    h, w = gray.shape
    k = max(15, (min(h, w) // 8) | 1)
    bg = cv2.GaussianBlur(cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))),
                          (k | 1, k | 1), 0)
    norm = np.clip(gray.astype(np.float32) / np.maximum(bg, 1) * 255, 0, 255).astype(np.uint8)
    mask = (norm < 140).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    cnts, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    out, aire_img = [], float(h * w)
    for c in cnts:
        a = cv2.contourArea(c)
        if not 0.0002 * aire_img <= a <= 0.02 * aire_img:
            continue
        (cx, cy), (rw, rh), _ = cv2.minAreaRect(c)
        if min(rw, rh) < 1 or min(rw, rh) / max(rw, rh) < 0.7 or a / (rw * rh) < 0.82:
            continue
        hull = cv2.contourArea(cv2.convexHull(c))
        if hull <= 0 or a / hull < 0.9:
            continue
        x, y, bw, bh = cv2.boundingRect(c)
        t = max(bw, bh)
        x0, y0, x1, y1 = max(x - t, 0), max(y - t, 0), min(x + bw + t, w), min(y + bh + t, h)
        zone = gray[y0:y1, x0:x1].astype(np.float32)
        anneau = np.ones(zone.shape, bool)
        anneau[max(y - y0 - t // 5, 0):y + bh - y0 + t // 5, max(x - x0 - t // 5, 0):x + bw - x0 + t // 5] = False
        plein = np.zeros(gray.shape, np.uint8)
        cv2.drawContours(plein, [c], -1, 255, -1)
        dedans = float(gray[plein > 0].mean())
        autour = float(np.median(zone[anneau])) if anneau.any() else 0.0
        if autour < 1.6 * max(dedans, 10) or autour - dedans < 40:
            continue
        out.append({"c": (cx, cy), "taille": float(np.sqrt(a)), "q": (a / (rw * rh)) * (min(rw, rh) / max(rw, rh))})
    return sorted(out, key=lambda r: -r["q"])[:10]


def _ordre_horaire(pts):
    """TL, TR, BR, BL dans l'ordre des aiguilles d'une montre (axe y vers le bas), à une rotation près."""
    c = pts.mean(0)
    return pts[np.argsort(np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0]))]


def _lectures_possibles(img_bgr) -> list[dict]:
    """Toutes les façons plausibles de poser les 4 carrés sur (TL, TR, BR, BL) : choix de 4 carrés parmi ceux vus, puis 4 rotations.
    On ne s'appuie PAS sur la taille du grand carré pour l'orientation (la perspective la fausse) : c'est le contenu de la feuille
    redressée qui tranche (voir `_score`). Seules sont gardées les lectures dont les proportions sont celles d'une feuille A4."""
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    s = min(1.0, 1600.0 / max(gray.shape))
    petit = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else gray
    cands = _candidats(petit)
    attendu = (PAGE_W - 2 * MARGE) / (PAGE_H - 2 * MARGE)
    res = []
    for combo in itertools.combinations(cands, 4):
        tailles = [c["taille"] for c in combo]
        if max(tailles) / min(tailles) > 2.2:
            continue
        pts = _ordre_horaire(np.array([c["c"] for c in combo], np.float32))
        if not cv2.isContourConvex(pts.reshape(-1, 1, 2)):
            continue
        for r in range(4):
            q = np.roll(pts, -r, axis=0)                      # q = TL, TR, BR, BL
            haut, bas = np.hypot(*(q[1] - q[0])), np.hypot(*(q[2] - q[3]))
            gauche, droite = np.hypot(*(q[3] - q[0])), np.hypot(*(q[2] - q[1]))
            ecart = abs((haut + bas) / (gauche + droite) / attendu - 1)
            if ecart <= 0.25:
                res.append({"ecart": ecart, "pts": {k: (p[0] / s, p[1] / s) for k, p in zip(("TL", "TR", "BR", "BL"), q)}})
    return sorted(res, key=lambda r: r["ecart"])


def _remettre_a_plat(img_bgr, reperes, echelle: float = 1.0):
    src = np.float32([reperes["TL"], reperes["TR"], reperes["BR"], reperes["BL"]])
    dst = np.float32([CENTRES["TL"], CENTRES["TR"], CENTRES["BR"], CENTRES["BL"]]) * echelle
    m = cv2.getPerspectiveTransform(src, dst)
    return cv2.warpPerspective(img_bgr, m, (int(PAGE_W * echelle), int(PAGE_H * echelle)), flags=cv2.INTER_LINEAR,
                               borderValue=(255, 255, 255))


def _score(canon_bgr, echelle: float):
    """Une feuille bien redressée et bien orientée montre ses cadres d'écriture aux bonnes places et un code valide.
    Renvoie (nombre de cadres retrouvés sur 12, (série, page) ou None)."""
    g = cv2.cvtColor(canon_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    x1, x2 = int((X0 + mm(5)) * echelle), int((X1 - mm(5)) * echelle)
    trouves = 0
    for i in range(LIGNES_PAR_PAGE):
        yt = int((Y0 + i * PAS + H_INVITE) * echelle)
        if yt - 10 < 0 or yt + 12 >= g.shape[0]:
            continue
        ligne = g[yt - 2:yt + 3, x1:x2].mean(axis=1).min()
        dessus, dessous = g[yt - 8:yt - 4, x1:x2].mean(), g[yt + 5:yt + 10, x1:x2].mean()
        trouves += int(max(dessus, dessous) - ligne >= 15)
    sc = int(echelle * 100) / 100
    v = 0
    for x, y in _cases_code():
        x, y, c4 = int(x * sc), int(y * sc), max(int(CELL * sc / 4), 1)
        v = (v << 1) | int(g[y + c4:y + 3 * c4, x + c4:x + 3 * c4].mean() < 128)
    return trouves, lire_code(v)


def redresser(img_bgr):
    """Feuille remise à plat (PAGE_W x PAGE_H, 300 dpi), quelle que soit l'orientation de la photo.
    Renvoie (image, repères, (série, page) ou None). Plusieurs lectures des carrés sont possibles (rotation de la photo, objet
    noir carré sur la table) : on garde celle qui fait apparaître les cadres d'écriture et un code de feuille valide."""
    lectures = _lectures_possibles(img_bgr)[:12]
    meilleur, score_max = None, -1
    for q in lectures:
        trouves, code = _score(_remettre_a_plat(img_bgr, q["pts"], 0.25), 0.25)
        score = trouves + (20 if code else 0)
        if score > score_max:
            meilleur, score_max = q, score
    if meilleur is None or score_max < 6:
        raise FeuilleIllisible("Les 4 carrés noirs des coins n'ont pas été retrouvés. Refaites la photo : feuille entière, à plat, "
                               "bien éclairée, sans ombre, et sans cacher aucun des 4 carrés.")
    canon = _remettre_a_plat(img_bgr, meilleur["pts"])
    return canon, meilleur["pts"], decoder_page(canon)


def decoder_page(canon_bgr):
    """(série, page) lus dans les 8 cases du code, ou None si illisible."""
    g = cv2.cvtColor(canon_bgr, cv2.COLOR_BGR2GRAY)
    v = 0
    for x, y in _cases_code():
        c = g[y + CELL // 4:y + 3 * CELL // 4, x + CELL // 4:x + 3 * CELL // 4]
        v = (v << 1) | int(c.mean() < 128)
    return lire_code(v)


# ------------------------------------------------------------------------------------------------------------ découpage
@dataclass
class Ligne:
    ligne: int                  # 1..12 sur la page
    statut: str                 # ok | vide | deborde
    image: np.ndarray | None    # recadrée sur l'encre (BGR)
    boite: tuple | None         # (x1, y1, x2, y2) de l'encre dans la feuille redressée
    encre: int                  # pixels d'encre


def _encre(gray, bandes=None, coeur=None):
    """Masque d'encre d'un cadre : relatif au fond (médiane) et au plus sombre. Renvoie (masque, contraste).
    `bandes` : masque (même taille) des traits du cadre imprimé, exclus de l'encre."""
    # Fond de papier estimé localement (fermeture + flou) : une ombre ou un dégradé de lumière n'est pas de l'encre.
    k = 41
    fond_local = cv2.blur(cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))), (k, k))
    rel = np.clip(fond_local.astype(np.float32) - gray.astype(np.float32), 0, 255)
    ref = rel[coeur > 0] if coeur is not None and (coeur > 0).any() else rel.ravel()   # le texte imprimé voisin ne fixe pas le seuil
    contraste = float(np.percentile(ref, 99.5))
    m = (rel > 0.4 * contraste).astype(np.uint8)
    if bandes is not None:
        # Les traits du cadre ne sont ni parfaitement droits ni exactement où on les attend (photo à la main, feuille légèrement
        # gondolée) : dans une bande élargie autour d'eux, on retire les segments longs et fins (horizontaux en haut/en bas,
        # verticaux à gauche/à droite). Les lettres, elles, n'y ont que de courts segments.
        large = cv2.dilate(bandes, np.ones((9, 9), np.uint8))
        longs = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((1, 41), np.uint8)) | cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((41, 1), np.uint8))
        longs = cv2.dilate(longs, np.ones((5, 5), np.uint8))
        m[(large > 0) & (longs > 0)] = 0
        m[bandes > 0] = 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    garde = np.zeros_like(m)
    h, w = gray.shape
    for i in range(1, n):
        x, y, bw, bh, aire = st[i]
        if aire < 12:
            continue
        colle = x <= 3 or y <= 3 or x + bw >= w - 3 or y + bh >= h - 3
        if colle and min(bw, bh) <= 7 and max(bw, bh) >= 80:     # reste de trait du cadre
            continue
        if colle and aire > 15000 and aire / float(max(bw * bh, 1)) > 0.8:        # carré de repère voisin, pas de l'écriture
            continue
        if colle and min(bw, bh) <= 3:                           # éclat du texte imprimé voisin qui touche la fenêtre
            continue
        garde[lab == i] = 1
    return garde, contraste


def _cadre_reel(gris, rect, tol: int = 30):
    """Position réelle du cadre imprimé (x1, y1, x2, y2) autour de `rect` attendu. Le cadre est un trait fin qui court sur
    toute la largeur (ou la hauteur) : l'écriture, elle, n'en couvre qu'une partie. Repli sur `rect` si rien de net."""
    x1, y1, x2, y2 = rect
    H, W = gris.shape
    ya, yb, xa, xb = max(y1 - tol - 20, 0), min(y2 + tol + 20, H), max(x1 - tol - 20, 0), min(x2 + tol + 20, W)
    g = gris[ya:yb, xa:xb].astype(np.float32)
    d = g - cv2.blur(g, (41, 41))
    sombre = d < -6
    ox, oy = x1 - xa, y1 - ya
    wl, hl = x2 - x1, y2 - y1

    def meilleur(score, centre, fenetre):
        lo = max(int(centre - fenetre), 0)
        hi = min(int(centre + fenetre) + 1, len(score))
        if hi <= lo:
            return None
        k = int(np.argmax(score[lo:hi])) + lo
        return k if score[k] >= 0.55 else None

    lignes = sombre[:, ox + int(0.1 * wl):ox + int(0.9 * wl)].mean(axis=1)
    cols = sombre[oy + int(0.2 * hl):oy + int(0.8 * hl), :].mean(axis=0)
    ht, bs = meilleur(lignes, oy, tol), meilleur(lignes, oy + hl, tol)
    gc, dr = meilleur(cols, ox, tol), meilleur(cols, ox + wl, tol)
    return (xa + (gc if gc is not None else ox), ya + (ht if ht is not None else oy),
            xa + (dr if dr is not None else ox + wl), ya + (bs if bs is not None else oy + hl))


EXCES = 12          # px (≈ 1 mm) : distance au-delà du cadre où l'on cherche de l'encre qui le traverse
BANDE = 3           # demi-épaisseur (px) des traits du cadre retirés de l'encre


def decouper_lignes(canon_bgr, nb: int = LIGNES_PAR_PAGE, retouche: str = "auto") -> list[Ligne]:
    """Découpe les `nb` cadres d'une feuille redressée. La retouche (celle de l'application) est appliquée à la page entière,
    comme à la lecture réelle, pour que les lignes d'entraînement ressemblent à ce que verra le modèle.
    Le cadre réel de chaque ligne est retrouvé sur la photo (le redressement n'est jamais parfait) ; l'encre est « débordée »
    si elle sort de ce cadre de plus de EXCES px."""
    page = canon_bgr
    if retouche != "off":
        from app.ai.vision import enhance
        page, _ = enhance.enhance(canon_bgr, retouche)
        if page.shape[:2] != canon_bgr.shape[:2]:
            page = cv2.resize(page, (PAGE_W, PAGE_H), interpolation=cv2.INTER_AREA)
    gris = cv2.cvtColor(page, cv2.COLOR_BGR2GRAY)
    H, W = gris.shape
    res = []
    for i in range(nb):
        ex1, ey1, ex2, ey2 = boite_ligne(i)
        fx1, fy1, fx2, fy2 = _cadre_reel(gris, (ex1 - INSET, ey1 - INSET, ex2 + INSET, ey2 + INSET))
        x1, y1, x2, y2 = max(fx1 - EXCES, 0), max(fy1 - EXCES, 0), min(fx2 + EXCES, W), min(fy2 + EXCES, H)
        zone = gris[y1:y2, x1:x2]
        bandes = np.zeros(zone.shape, np.uint8)
        for (a, b, c, d) in ((fx1, fy1, fx2, fy1), (fx1, fy2, fx2, fy2), (fx1, fy1, fx1, fy2), (fx2, fy1, fx2, fy2)):
            cv2.rectangle(bandes, (a - x1 - BANDE, b - y1 - BANDE), (c - x1 + BANDE, d - y1 + BANDE), 255, -1)
        # on ne retire que les traits eux-mêmes, pas l'intérieur du cadre
        interieur = np.zeros(zone.shape, np.uint8)
        cv2.rectangle(interieur, (fx1 - x1 + BANDE + 1, fy1 - y1 + BANDE + 1), (fx2 - x1 - BANDE - 1, fy2 - y1 - BANDE - 1), 255, -1)
        bandes[interieur > 0] = 0
        cœur = np.zeros(zone.shape, np.uint8)             # intérieur strict : un trait de cadre mal retiré ne fait pas une « ligne écrite »
        cv2.rectangle(cœur, (fx1 - x1 + BANDE + 6, fy1 - y1 + BANDE + 6), (fx2 - x1 - BANDE - 6, fy2 - y1 - BANDE - 6), 1, -1)
        masque, contraste = _encre(zone, bandes, cœur)
        # Encre dans le cadre (+ son trait) / encre qui en sort. L'encre qui sort ne compte comme « débordement » que si elle
        # est assez grosse et collée à l'écriture : le texte imprimé voisin (consigne juste au-dessus du cadre) n'y touche pas.
        dedans_cadre = np.zeros(zone.shape, np.uint8)
        cv2.rectangle(dedans_cadre, (fx1 - x1 - BANDE - 1, fy1 - y1 - BANDE - 1), (fx2 - x1 + BANDE + 1, fy2 - y1 + BANDE + 1), 1, -1)
        encre_dedans = masque & dedans_cadre
        dehors = masque & (1 - dedans_cadre)
        deborde = False
        if dehors.any():
            proche = cv2.dilate(encre_dedans, np.ones((2 * BANDE + 9, 2 * BANDE + 9), np.uint8))
            n_d, lab_d, st_d, _ = cv2.connectedComponentsWithStats(dehors, connectivity=8)
            for k in range(1, n_d):
                if st_d[k, cv2.CC_STAT_AREA] >= 80 and proche[lab_d == k].any():
                    deborde = True
                    break
        masque = encre_dedans
        pixels = int(masque.sum())
        if int((masque & cœur).sum()) < 120 or contraste < 40:
            res.append(Ligne(i + 1, "vide", None, None, pixels))
            continue
        ys, xs = np.where(masque > 0)
        bx1, bx2, by1, by2 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        marge = max(8, int(0.15 * (by2 - by1)))
        # le découpage reste à l'intérieur du cadre (pas de trait imprimé dans l'image)
        i1x, i1y = fx1 - x1 + BANDE + 4, fy1 - y1 + BANDE + 4
        i2x, i2y = fx2 - x1 - BANDE - 4, fy2 - y1 - BANDE - 4
        cx1, cx2 = max(bx1 - marge, min(i1x, bx1), 0), min(bx2 + marge, max(i2x, bx2), x2 - x1)
        cy1, cy2 = max(by1 - marge, min(i1y, by1), 0), min(by2 + marge, max(i2y, by2), y2 - y1)
        crop = page[y1 + cy1:y1 + cy2, x1 + cx1:x1 + cx2].copy()
        # le trait du cadre qui traverse la marge est effacé (couleur du papier) là où il n'y a pas d'encre
        fond = np.median(page[y1:y2, x1:x2].reshape(-1, 3), axis=0)
        b = bandes[cy1:cy2, cx1:cx2] > 0
        sans_encre = masque[cy1:cy2, cx1:cx2] == 0
        crop[b & sans_encre] = fond.astype(np.uint8)
        res.append(Ligne(i + 1, "deborde" if deborde else "ok", crop,
                         (x1 + int(bx1), y1 + int(by1), x1 + int(bx2), y1 + int(by2)), pixels))
    return res


def traiter_photo(img_bgr, retouche: str = "auto", serie_page: tuple | None = None):
    """Photo -> (série, page, lignes, netteté). `serie_page` impose la série et la page si le code n'est pas lisible."""
    canon, _, code = redresser(img_bgr)
    sp = code or serie_page
    if sp is None:
        raise FeuilleIllisible("Le code de la feuille (8 cases en haut à droite) est illisible : indiquez la série et la page "
                               "avec --serie et --page.")
    serie, page = sp
    reste = SERIES[serie][0] - (page - 1) * LIGNES_PAR_PAGE
    if reste <= 0:
        raise FeuilleIllisible(f"La série {serie} n'a pas de page {page}.")
    nette = float(cv2.Laplacian(cv2.cvtColor(canon, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
    return serie, page, decouper_lignes(canon, min(LIGNES_PAR_PAGE, reste), retouche), nette
