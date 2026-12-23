"""Langue d'un message et mise en forme de l'arabe et de la darija tunisienne, écrite en lettres arabes ou latines.

Fonctions pures, sans modèle ni réseau. `normaliser` réunit les variantes d'écriture d'un même mot (hamza, tachkil, lettres
allongées, chiffres arabes, mots qui mélangent les deux alphabets) ; `detecter_langue` sert à répondre dans la langue employée."""
import re
import unicodedata

FR, AR, TN_AR, TN_LAT = "fr", "ar", "tn_ar", "tn_lat"
LANGUES = (FR, AR, TN_AR, TN_LAT)

_ARABE = re.compile(r"[\u0621-\u064a\u066e-\u06d3]")
_LETTRES_AR = str.maketrans({"ى": "ي", "ة": "ه", "ـ": "", "ء": "", "ڨ": "ق", "ڤ": "ف", "پ": "ب", "گ": "ق", "چ": "ش", "ک": "ك", "ی": "ي", "،": ",", "؟": "?", "؛": ";", "’": "'", "`": "'"})
# Un mot écrit dans les deux alphabets (« nعاود ») est ramené à l'arabe.
_LATIN_VERS_AR = {"a": "ا", "b": "ب", "t": "ت", "j": "ج", "d": "د", "r": "ر", "z": "ز", "s": "س", "f": "ف", "k": "ك", "l": "ل", "m": "م",
                  "n": "ن", "h": "ه", "w": "و", "y": "ي", "i": "ي", "o": "و", "u": "و", "e": "", "3": "ع", "7": "ح", "9": "ق", "5": "خ"}


def _mot_mixte(m: re.Match) -> str:
    mot = m.group(0)
    if _ARABE.search(mot) and re.search(r"[a-z]", mot):
        return "".join(_LATIN_VERS_AR.get(c, c) for c in mot)
    return mot


def normaliser(texte: str) -> str:
    """Minuscules, sans accents ni tachkil, lettres arabes unifiées, chiffres 0-9, lettres allongées réduites (« barchaaa »)."""
    t = unicodedata.normalize("NFD", unicodedata.normalize("NFKC", texte).lower())
    t = "".join(c for c in t if unicodedata.category(c) not in ("Mn", "Cf")).translate(_LETTRES_AR)
    t = "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() else c for c in t)
    t = re.sub(r"([^\W\d_])\1{2,}", r"\1", t)
    t = re.sub(r"\w+", _mot_mixte, t)
    return re.sub(r"\s+", " ", t).strip()


# Mots propres à la darija : aucun n'existe en français ni en arabe littéral sous cette forme.
_TN_LATIN = re.compile(
    r"\b(?:ch?n(?:owa|oua|iya|ia|ouma|ou|iyya|awa)|chnow|chn[ao3]3?mel|chkoun|ch(?:bi|bih|biha|bini|biya|bik)|a?3?asl(?:e|a)ma|aaslema|salem|labes|lab[ae]s|barcha|yess?er|"
    r"n[ae]j+[ae]m\w*|ma ?n[ae]j+[ae]mch\w*|n(?:7|h)eb\w*|t(?:7|h)eb\w*|n[ae]?kh(?:ou|o|ah?dh?|dh?)\w*|khdh?i?t\w*|bdit|mta3\w*|mt[ae]?3\w*|e?lli|eli|houni|hn[ae]|hedh[aei]\w*|hedh?a|"
    r"kif[ae]ch|3?l[ae]ch|wa9t[ae]ch|wa[9q]t\w*|win|wi?nou|9add?[ae]ch|kadd?[ae]ch|fama|famma|mouch|mech|moch|tawa|taw|ghodwa|lbere7|lyoum|zaama|za3ma|dw[ae]\w*|edw[ae]\w*|"
    r"fass?arl[iy]|fasserli|n(?:w|ou)a?[9kq]+[ei]?f\w*|nzid\w*|nbadd?[ae]l\w*|nsit\w*|weldi|benti|bouya|ommi|rou7i|3ay?chek\w*|y3ay?chek|bel|fel|mel|wja3|wji3a|3andi|andi|ma3neha|maaneha|wl[ei]di|nafasi|kemla|wejhi|marti|rajli|ma nejemch|manajamch|ghalta|n(?:remplac|doubl|arret|augment)\w*|ch(?:fey|nay)ef\w*|chfeyfi|gorjti|sadri|sedri|9albi|m[ae]?nfoukh\w*|tnafkh\w*|ne?khtn\w*|[a-z]+oukh(?:a|in)|w[ea]lla|okhra|ekher|sbe7)\b"
    r"|\b(?:b[ei]slema|ahla|sbe?a?7|yalla|aslema|hamdoul+ah?|hamdoulilah|behi\w*|bahi|chokran|kif[ae][cs]h|chni?a|chma\w*|n[ae]fas+[ae]kh\w*|nsaw[ae]?r\w*|mafhemt\w*|ma ?fhemt\w*|rou7ek|y3a?y+[ei]?[cs]h\w*|yaatik|ey|wasfa|taswira|skhana|kerch\w*|rass?i|doukha|nal[9k]a|nemchi|ghathayen|ka77a|gorjouma|ta3b[ae]na?|dhhar\w*)\b"
    r"|\b[a-z]*[a-z][379][a-z]+\b|\b[379][a-z]{3,}\b")
_FR_COURANT = re.compile(r"\b(?:je|j'|tu|vous|nous|est|suis|ai|les|des|une|un|mon|ma|mes|dans|pour|avec|quel(?:le)?s?|comment|puis|dois|le|la|du|que|qui|et|sont|ce|cette)\b")
_TN_ARABE = re.compile(
    r"(?<!\w)(?:[وفبل])?(?:ال)?(?:شنو\w*|شنيه?|شني\w*|شكون|شبي\w*|شنعمل|وقتاش|وين|كيفاش|علاش|قداش|فما|فمه|متاع\w*|متع\w*|برشه|ياسر|توا|توه|تو|هوني|هاذي|هاذا|هاذوم|اللي|نجم\w*|ما ?نجم\w*|نحب\w*|تحب|نحبش|موش|مش|"
    r"ناخ[وذ]\w*|خذيت\w*|خديت|كليت|زوز|عسلامه|لاباس|يعيشك|زعم[اه]|باهي\w*|بلاصه|ملي|ماعادش|معادش|عادش|غدوه|البارح|دخت|دايخ|روحي|نبدل\w*|نزيد\w*|ننقص\w*|نوقف\w*|نبطل\w*|نحبس\w*|نعاود\w*|نصور\w*|نلقي\w*|نفسخ\w*|"
    r"فسرلي\w*|اعطيني|اكتبلي|بابا|ولدي|بنتي|امي|يوجع\w*|توجع\w*|وجيعه|تنفخ\w*|سخف\w*|راجلي|مرتي|دبوزه|سيرو|طاح\w*|يجاوبش|دخت|شفايف\w*|منفوخ\w*|سيف|مغمي|شويه|كيما|نلوج\w*|بالسلامه|كحه|سخانه|كرشي|توجعني|قرجومت\w*|قرجومه|وريني|شبيه|كان|عملي|فيا|هكا\w*)(?!\w)")
# « ولدي », « بنتي », « امي », « كان » et « يوجع » existent aussi en arabe littéral : ils ne suffisent pas à eux seuls.
_TN_AMBIGU = re.compile(r"(?:[وفبل])?(?:ولدي|بنتي|امي|بابا|كان|يوجع\w*|توجع\w*|ملي|روحي|تو|تحب|متع\w*|مش)")


def detecter_langue(texte: str) -> str:
    """« fr », « ar », « tn_ar » (darija en lettres arabes) ou « tn_lat » (darija en lettres latines). Sans indice : « fr »."""
    t = normaliser(texte)
    n_ar, n_lat = len(_ARABE.findall(t)), len(re.findall(r"[a-z]", t))
    if n_ar and n_ar >= n_lat:
        return TN_AR if any(not _TN_AMBIGU.fullmatch(m) for m in _TN_ARABE.findall(t)) else AR
    indices = len(_TN_LATIN.findall(t))
    if n_ar and not indices:
        return TN_AR if _TN_ARABE.search(t) else AR
    return TN_LAT if indices and indices >= len(_FR_COURANT.findall(t)) / 2 else FR
