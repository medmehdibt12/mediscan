"""Sens de la page : une photo prise téléphone à l'horizontale, sans information EXIF, arrive couchée à 90°.

Sans correction, chaque « ligne » détectée est une colonne de lettres couchées : EasyOCR lit « 3 », « 8 »... et le TrOCR invente
« 3 cp ». `deskew` ne corrige que quelques degrés. Deux étapes, de la moins chère à la plus chère :
  1. géométrie : dans un texte droit, les lettres se suivent de près horizontalement (mots) et de loin verticalement (interlignes) ;
     le rapport s'inverse si la page est couchée. Dans le doute, on ne touche à rien.
  2. page couchée seulement : les deux sens possibles sont lus par l'OCR, on garde celui où il reconnaît le plus de lettres.
Une page à l'envers (180°) a la même géométrie qu'une page droite : seule la lecture peut trancher. `a_l_envers` compare donc, APRÈS la
première lecture, les mêmes lignes lues telles quelles puis retournées. Limite : si l'écriture est illisible dans les deux sens, on ne
conclut pas et la page reste comme elle est."""
import cv2
import numpy as np

COTE = 1000            # analyse à résolution fixe
RAPPORT_COUCHE = 0.65  # ordonnances droites mesurées : 1,59 à 2,80 ; couchées : l'inverse, 0,36 à 0,63 ; feuilles lignées : ~1
MIN_MORCEAUX = 12      # trop peu d'encre : aucune conclusion

# Page à l'envers : une photo droite ne doit JAMAIS être retournée, donc les trois conditions sont exigées ensemble.
# Mesures (docs/PIPELINE_OCR.md) : pages droites, rapport retournée / telle quelle de 0,03 à 0,40 ; pages à l'envers, 3,4 à 19.
LETTRES_MIN = 20.0     # lettres reconnues (pondérées par la confiance) une fois retournée : en dessous, rien de fiable
RAPPORT_ENVERS = 2.5   # retournée, la page doit donner au moins 2,5 fois plus de lettres


def encre(img) -> tuple[np.ndarray, int]:
    """Masque des traits fins (lettres), sans les grands objets ni ce qui touche le bord. Renvoie (masque, nombre de morceaux)."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    s = COTE / max(g.shape)
    g = cv2.resize(g, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    bh = cv2.morphologyEx(cv2.GaussianBlur(g, (3, 3), 0), cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25)))
    seuil = max(18, cv2.threshold(bh, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0])
    _, lab, st, _ = cv2.connectedComponentsWithStats((bh > seuil).astype(np.uint8), connectivity=8)
    H, W = g.shape
    x, y, w, h, a = (st[:, i] for i in range(5))
    grand = np.maximum(w, h)
    garde = (a >= 12) & (grand >= 5) & (grand <= 0.15 * COTE) & (x > 8) & (y > 8) & (x + w < W - 8) & (y + h < H - 8)
    garde[0] = False
    return garde[lab].astype(np.uint8), int(garde.sum())


def rapport_lignes(masque) -> float:
    """> 1 : lettres rapprochées horizontalement (texte droit) ; < 1 : rapprochées verticalement (texte couché)."""
    base = int(masque.sum())
    h = int(cv2.morphologyEx(masque, cv2.MORPH_CLOSE, np.ones((1, 25), np.uint8)).sum()) - base
    v = int(cv2.morphologyEx(masque, cv2.MORPH_CLOSE, np.ones((25, 1), np.uint8)).sum()) - base
    return (h + 1) / (v + 1)


def est_couchee(img) -> bool:
    masque, n = encre(img)
    return n >= MIN_MORCEAUX and rapport_lignes(masque) < RAPPORT_COUCHE


def _haut_rempli(img) -> float:
    """Part de l'encre située vers le haut (0 à 1) : une ordonnance se remplit à partir du haut."""
    ys = np.nonzero(encre(img)[0])[0]
    return 1.0 - float(ys.mean()) / COTE if ys.size else 0.5


def redresser(img, lire_lettres=None):
    """Renvoie (image, rotation appliquée en degrés dans le sens horaire : 0, 90 ou 270).
    `lire_lettres(image) -> nombre` : quantité de lettres reconnues par l'OCR. Absent ou en échec : mise en page seule."""
    if not est_couchee(img):
        return img, 0
    choix = []
    for degres, code in ((90, cv2.ROTATE_90_CLOCKWISE), (270, cv2.ROTATE_90_COUNTERCLOCKWISE)):
        droite = cv2.rotate(img, code)
        lettres = lire_lettres(droite) if lire_lettres else None
        choix.append((degres, droite, lettres, _haut_rempli(droite)))
    ocr = all(c[2] is not None for c in choix) and any(c[2] > 0 for c in choix)
    degres, droite, _, _ = max(choix, key=lambda c: (c[2] * c[3]) if ocr else c[3])
    return droite, degres


def a_l_envers(mesures) -> bool:
    """`mesures` : [(lettres telles quelles, lettres une fois la ligne retournée)] pour quelques lignes de la page.
    Vrai seulement si l'ensemble ET la majorité des lignes lisibles désignent nettement le sens retourné."""
    telle, tournee = sum(m[0] for m in mesures), sum(m[1] for m in mesures)
    votes = [b > a for a, b in mesures if max(a, b) > 0]
    return tournee >= LETTRES_MIN and tournee >= RAPPORT_ENVERS * telle and len(votes) >= 2 and 2 * sum(votes) > len(votes)
