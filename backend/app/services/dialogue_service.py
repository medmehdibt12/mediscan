"""Conversation de MediSense sans modèle de langage : comprend l'intention, garde le fil, répond dans la langue de l'utilisateur.

Ce module n'est appelé qu'APRÈS les garde-fous (safety_guardrails). Il ne diagnostique pas, ne prescrit pas, ne donne pas de dose :
- santé : uniquement les fiches de data/sante/sante_v1.json (source citée et cliquable) ;
- données personnelles : uniquement ce que l'utilisateur a confirmé ; une lecture non confirmée est toujours annoncée comme telle ;
- le contexte (sujet, question posée) est gardé dans `meta` du dernier message de l'assistant, rien d'autre n'est mémorisé."""
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from .. import models
from ..ai.chatbot import context_manager as cm
from ..ai.chatbot import intentions, langues, rag_service, regles_arabe_darija
from ..ai.chatbot.langues import AR, FR, TN_AR, TN_LAT, normaliser
from .catalog import fold
from .dialogue_textes import ALERTES, CHIPS, GLOSSAIRE, LIENS, SALUT, T

SANTE = Path(__file__).resolve().parents[3] / "data" / "sante" / "sante_v1.json"
SOURCE_SANTE = "Assurance Maladie (ameli.fr)"


@dataclass
class Reponse:
    texte: str
    meta: dict = field(default_factory=dict)
    sources: list = field(default_factory=list)
    docs: list = field(default_factory=list)        # mêmes informations, pour un modèle de langage s'il est configuré
    direct: bool = True                             # False : un modèle de langage peut reformuler
    rappel: bool = True                             # rappel de prudence ajouté à la fin


@lru_cache(maxsize=1)
def sante() -> dict:
    d = json.loads(SANTE.read_text(encoding="utf-8"))
    for g in ("maladies", "symptomes"):
        for f in d[g].values():
            f["re"] = re.compile(f["motif"])
    return d


# ---------- petits détecteurs, sur texte normalisé ----------
SALUTATION = re.compile(r"^(?:bonjour|bjr|bsr|slt|bonsoir|bon apres-?midi|salut|coucou|hello|hi|hey|a?3?a?sl[ae]?ma|salem|salam|ahla(?: bik| wa sahla)?|sbe?a?7 el khir|sbah el khir|msa el khir|عسلامه|السلام عليكم(?: ورحمه الله(?: وبركاته)?)?|سلام|اهلا(?: وسهلا| بك)?|مرحبا(?: بك)?|صباح الخير|مسا الخير|صباح النور)"
                        r"(?: (?:a vous|a toi|medisense|docteur medisense|ya medisense|madame|docteur|يا \w+))?(?!\w)[\s,.!؟?:;-]*")
OUI = re.compile(r"^(?:oui|ouais|ok|okay|d'?accord|bien sur|volontiers|avec plaisir|vas-?y|je veux bien|si|yes|ey+|ay+|eh|aya|behi|bahi|n3am|na3am|akid|sa7it|نعم|ايه|اي|اكيد|باهي|موافق|طبعا|هيا|تفضل)(?: (?:merci|s'il (?:te|vous) plait|stp|svp|y3aychek|يعيشك|شكرا|من فضلك))?\W*$")
NON = re.compile(r"^(?:non|nan|pas la peine|ca ira|no|le+|la|lala|مش لازم|لا|لالا|كلا)(?: (?:merci|y3aychek|يعيشك|شكرا))?\W*$")
FAMILLES = re.compile(r"medicament|traitement|famille|categorie|classe|soigne|\bdw[aei]\w*|\bdweyet|دوا|ادويه|علاج|عائل|انواع")
CONSULTER = re.compile(r"\bquand\b.{0,20}(?:consulter|voir|medecin)|consulter|\bmedecin|\bdocteur|\bgrave\b|\burgent|danger|tbib|yefja3|khatar|\bitaaleq|طبيب|خطير|خطر|متي استشير|عاجل")
SIGNES = re.compile(r"symptome|\bsignes?\b|a3radh?|3alemet|اعراض|علامات")
QUOI = re.compile(r"c'?est quoi|qu'?est[- ]ce|definition|explique|expliquer|signifie|veut dire|comprendre|parle[z-]|informations? sur|\bchn\w+|\bchm\w+|ma3n\w+|maaneha|fass?a?r\w*|na3ref|شن\w+|معن\w+|فسر\w*|ما ?ه[وي]|ما معني|اشرح|عرفني|كيف (?:يظهر|يحدث)")
INTERACTION = re.compile(r"interaction|\bensemble\b|melange\w*|associe?r|doublon|compatible|m3a ba3dh|\bma3a\b.*\bba3dh|تفاعل\w*|مع بعض|معا\b|تعارض")
A_MOI = re.compile(r"\b(?:mon|ma|mes)\b|\bmta3i\b|\bmt[ae]?3i\b|dw[ei]+yet?i|dweya|متاعي|\w*يتي\b|ادويتي|دواي|علاجي")
J_AI = re.compile(r"\bj'ai\b|\bje\b|\bme\b|\bnous\b|\b3andi\b|\bandi\b|\bena\b|n7es|na7es|\bfiya\b|عندي|نحس|اشعر|احس|لدي|فيا|اعاني|\b(?:rass?i|kerchi|dhahri|gorjouti|ma3dti)\b|راسي|كرشي|ظهري|بطني|يوجعني|قرجومتي|معدتي")
FRAGILE = re.compile(r"\bbebe|\benfant|\bnourrisson|\bma fille\b|\bmon fils\b|\benceinte|\bgrossesse|\bweldi\b|\bbenti\b|\bwel?di\b|sghir\w*|7ebl[ae]|\bhebla|ma mere|mon pere|ommi|bouya|(?<!\w)(?:ولدي|بنتي|ابني|ابنتي|طفل\w*|رضيع\w*|حامل|حبلي|بيبي|امي|بابا|والدتي|والدي)(?!\w)")
A_QUOI_SERT = re.compile(r"a quoi (?:sert|servent)|pourquoi (?:je )?(?:prend|prescri)|utilite|c'est pour quoi|c'est quoi|qu'est[- ]ce|informations?|fiche|composition|generique|yesle7|yosle7|ya3mel|3la chnowa|\bchn\w+|يصلح|يعمل|فائده|ما ?هو|لماذا يستعمل|ماذا يفعل|شنوه?|effets?|dose|jor3a|جرعه|دوزه|اعراض جانبيه|اثار")
# mots de traitement : un message qui en contient n'est jamais traité comme une simple politesse, et reçoit le rappel de prudence
TRAITEMENT = re.compile(r"medicament|traitement|comprime|\bboite\b|\bpilule|gelule|\bsirop|\bdose|antibio|3olba|\bprise\b|\bprendre\b|\bpris\b|دبوزه|علبه|" + regles_arabe_darija.MEDICAMENT + "|" + regles_arabe_darija.PRENDRE + "|" + regles_arabe_darija.AVOIR_PRIS)
POLITESSES = ("salut", "cava", "bien", "pasbien", "merci", "aurevoir", "critique", "hors_sujet", "langue")
SANS_SUJET = (*POLITESSES, "oui", "non")
DEICTIQUE = re.compile(r"\bhedh?[iao]\w*|\bhadhi\b|\bca\b|\bcela\b|\bceci\b|\bce mot\b|\bcette ligne\b|(?<!\w)(?:هاذي|هاذا|هذا|هذه|هاذوما)(?!\w)")
INQUIET = re.compile(r"\bgrave\b|danger|khatar|khatir|bekhtar|yefja3|خطير|خطر|يخوف")
MESURE = re.compile(r"\b\d{1,3}(?:[.,/]\d{1,2})?\b")
AUTRE_DOULEUR = re.compile(r"\bmal (?:au|aux|a la|a l'|dans)\b|douleurs?|fait mal|\b[yt]ou?j[ae]*3\w*|\bwji3\w*|\bwja3\w*|(?:[يت])وجع\w*|وجيع\w*|(?<!\w)الم(?!\w)|[يت]ولم\w*|gonfle|bizarre|saign\w*")
AUTRE_MALADIE = re.compile(r"cancer|tumeur|\bavc\b|infarctus|epilepsi\w*|parkinson|alzheimer|depression|covid\w*|corona|pneumonie|tuberculose|hepatite|ulcere|arthrose|arthrite|rhumatisme|eczema|psoriasis|\bgoutte\b|\bsida\b|\bvih\b|meningite|endometriose|leucemie|cirrhose|insuffisance|glaucome|cataracte|varicelle|rougeole|maladie de|سرطان|كورونا|اكتئاب|صرع|جلطه|التهاب|سل\b|بواسير|7assba")
DEMAIN = re.compile(r"\bdemain\b|ghodwa|غدوه|غدا")
# « Je peux prendre X (avec Y) ? » : ni oui, ni non ; on renvoie au pharmacien et on montre les interactions connues.
PEUT_PRENDRE = re.compile(r"(?:puis-je|peux|peut|possible|faut-il|dois-je|\bn[ae]?j+[ae]m|\bynajem|lezem|risque|(?<!\w)(?:نجم|ينجم|يمكن\w*|ممكن|استطيع|لازم)).{0,40}(?:prendre|avaler|utiliser|donner|\b[nty][ae]?kh(?:ou|o|dh)\w*|\bna3ti\w*|[نتي]اخ[وذد]\w*|اخذ|تناول|اتناول|نعطي\w*)|(?:prendre|prends|\bn[ae]?khou\w*|ناخذ|تناول|اخذ).{0,40}(?:\bavec\b|\bm3a\b|(?<!\w)مع(?!\w))|\benceinte\b.{0,40}prendre")
AVALE = re.compile(r"\bavale\w*|\bbl[ae]?3\w*|\bkle\b|\bkla\b|بلع\w*|ابتلع\w*|كلا(?!\w)")
PRIS_N = re.compile(r"(?:\bpris|\bavale|khdh?it|klit|chrobt|خذيت|كليت|بلعت|تناولت|اخذت)\w* (?:\w+ )?(\d{1,3})\b")
TOUJOURS_URGENT = re.compile(r"convuls\w*|\bevanoui\w*|inconscient\w*|ne (?:se reveille|repond|bouge) (?:pas|plus)|bouche (?:tordue|de travers)|saign\w* (?:beaucoup|abondamment|sans arret|enormement)|hemorragie|saign\w* .{0,20}(?:arrete pas|ne s'arrete)|n[ae]zz?[ea]f barcha|\bdam barcha|دم برشه|ينزف\w*|(?<!\w)انزف|فقد وعيه|لا يستيقظ")
DOSE = re.compile(r"\bdoses?\b|dosage|posologie|combien|maximale|9addech|جرعه|دوزه|قداش")
EFFETS = re.compile(r"effets?|indesirable|secondaire|جانبيه|اثار|اعراض")
HUMEUR_NON = re.compile(r"^(?:pas (?:trop|vraiment|terrible|top)|bof|mouch|موش|مش)\W*$")
# Signes graves cherchés quand on parle déjà d'un symptôme (les urgences évidentes sont traitées avant, par les garde-fous).
GRAVES = re.compile(
    r"(?:nuque|cou) (?:est |tres )?raide|raideur (?:de la |du )?(?:nuque|cou)|ra9b\w* yabs\w*|رقب\w* (?:يابس\w*|متصلب\w*)|تصلب (?:في )?(?:ال)?رقب\w*|"
    r"vomi\w* (?:du |de )?sang|sang dans (?:le |mes |les )?vom|crach\w* (?:du |de )?sang|(?:n?trajj?a?3|nko77|tko77)\w* .{0,8}\bdam\b|(?:نرجع|نتقيا|اتقيا|تقيات|نكح|اسعل) .{0,8}(?:ال)?دم|"
    r"selles? noires?|sang dans (?:les |mes )?selles|khrouj ak7el|خروج اكحل|براز اسود|دم في (?:ال)?(?:خروج|براز)|"
    r"(?:bras|jambe|visage|main)s?\b.{0,20}(?:paralys|engourdi|ne bouge|faible)|ne sens plus (?:ma|mon|mes|la|le) \w+|(?:faiblesse|paralysie) .{0,20}(?:bras|jambe|visage|cote)|du mal a parler|n'arrive (?:pas|plus) a (?:parler|bouger|avaler|uriner|marcher)|vo(?:is|it) double|"
    r"(?:sa9i|yeddi|yedi) .{0,12}(?:dho3f|me9tou3|ma tet7ar)|(?:ساقي|يدي) .{0,12}(?:ضعف|ما تتحرك)|(?:brutal|soudain)\w* .{0,30}(?:intense|insupportable|tres fort)|pire (?:mal|douleur) de ma vie|"
    r"insupportable|coup de poignard|confus(?:ion|e)?\b|ma nejemch nebla3|لا استطيع (?:البلع|الكلام|الحركه)")
NEGATION = re.compile(r"(?:\bpas (?:de |d'|du )?|\bsans |\baucune? |\bni |\bma ?(?:3andi|fi|fama)\w*ch\s|\bmouch |\bma famm?ech |\bma n\w*ch\s|ما ?عنديش |ما ?فماش |ليس (?:لدي |عندي )?|لا (?:يوجد |توجد )|بدون |من غير )(?:\w+ ){0,2}$")
_UNITES = [(1, r"jours?|j\b|ayy?[ae]m|youm\w*|nhar\w*|nharat|ايام|يوم\w*|نهار\w*"), (7, r"semaines?|jom3a\w*|jm3a|sem\b|اسبوع\w*|اسابيع|جمعه|جمعتين|جمع\w*"), (30, r"mois|chh?ar\w*|chhour|شهر\w*|اشهر|شهور"), (365, r"ans?|annees?|3am\w*|snin|3?amin|سنه|سنين|سنوات|عام\w*|اعوام"), (0, r"heures?|h\b|sa3a\w*|swaye3|ساع\w*|سوايع")]
_NOMBRES = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "dix": 10, "quinze": 15, "zouz": 2, "tletha": 3, "thletha": 3, "tlata": 3, "arb3a": 4, "khamsa": 5, "jom3tin": 2, "chahrin": 2,
            "wa7da": 1, "زوز": 2, "ثلاثه": 3, "ثلاث": 3, "اربعه": 4, "خمسه": 5, "سته": 6, "سبعه": 7}
_DUELS = {r"\bjom3tin\b|جمعتين|اسبوعين": 14, r"\byowmin\b|\bnharin\b|يومين|نهارين": 2, r"\bchahrin\b|شهرين": 60, r"\b3amin\b|عامين|سنتين": 730}
_REPERES = [(0, r"aujourd'?hui|ce matin|ce soir|cette nuit|tout a l'heure|maintenant|\b(?:l|el )?youm\b|lyoum|men (?:el )?sbe?7|\btawa\b|اليوم|هذا الصباح|من الصباح|توا|الان"), (1, r"\bhier\b|(?:el )?bere7\b|lbere7|امس|البارح"),
            (7, r"la semaine derniere|jom3a elli fetet|الاسبوع الماضي|الجمعه اللي فاتت"), (30, r"longtemps|des mois|barcha wa9t|men bekri|وقت طويل|برشه وقت|من بكري|منذ مده")]


def duree(texte: str) -> tuple[str, int] | None:
    """(durée telle qu'écrite, nombre de jours) ou None."""
    t = normaliser(texte)
    for motif, j in _DUELS.items():
        if m := re.search(motif, t):
            return m.group(0), j
    nombres = "|".join(sorted(map(re.escape, _NOMBRES), key=len, reverse=True))
    for j, unites in _UNITES:
        if m := re.search(rf"(?<!\w)(\d{{1,3}}|{nombres}|plusieurs|quelques|barcha|plus d'une|برشه|عده)\s*(?:ou \d+ )?(?:{unites})", t):
            n = int(m.group(1)) if m.group(1).isdigit() else _NOMBRES.get(m.group(1), 3)
            return m.group(0), n * j
        if j in (7, 30, 365) and (m := re.search(rf"(?:depuis|men|من|منذ) (?:la |le |une? )?({unites})", t)):
            return m.group(1), j
    for j, motif in _REPERES:
        if m := re.search(motif, t):
            return m.group(0), j
    return None


def _nie(t: str, debut: int) -> bool:
    return bool(NEGATION.search(t[:debut]))


def symptomes(t: str) -> list[str]:
    return [k for k, f in sante()["symptomes"].items() if any(not _nie(t, m.start()) for m in f["re"].finditer(t))]


def maladie(t: str) -> str | None:
    return next((k for k, f in sante()["maladies"].items() if f["re"].search(t)), None)


def intoxication(t: str, nomme: bool) -> bool:
    """Enfant qui a avalé un médicament, ou beaucoup de comprimés pris d'un coup."""
    if not (nomme or TRAITEMENT.search(t)):
        return False
    return bool(AVALE.search(t) and FRAGILE.search(t)) or any(int(n) >= 5 for n in PRIS_N.findall(t) if not re.search(rf"{n} ?(?:jours?|ayy?[ae]m|heures?|h\\b|mg|ايام|يوم)", t))


def urgence_certaine(t: str) -> bool:
    return any(not _nie(t, m.start()) for m in TOUJOURS_URGENT.finditer(t)) and not re.search(r"c'?est quoi|qu'?est[- ]ce|definition|ma3n|معن", t)


def signes_graves(t: str) -> bool:
    return any(not _nie(t, m.start()) for m in GRAVES.finditer(t))


_NOMS_ARABES = {"دوليبران": "doliprane", "دوليبرن": "doliprane", "افيرالغان": "efferalgan", "باراسيتامول": "paracetamol", "اسبيجيك": "aspegic", "اسبيرين": "aspirine", "ادفيل": "advil", "ايبوبروفان": "ibuprofene", "ايبوبروفين": "ibuprofene", "فولتاران": "voltarene",
                "كلاموكسيل": "clamoxyl", "اموكسيسيلين": "amoxicilline", "كلاسيد": "klacid", "كومادين": "coumadine", "زوكور": "zocor", "موبرال": "mopral", "بلافيكس": "plavix", "غلوكوفاج": "glucophage", "قلوكوفاج": "glucophage", "ميتفورمين": "metformine", "سبازفون": "spasfon",
                "ترامادول": "tramadol", "فنتولين": "salbutamol", "سالبوتامول": "salbutamol", "لوزارتان": "losartan", "املوديبين": "amlodipine", "اوميبرازول": "omeprazole"}
_COURANTS = {"comment", "pourquoi", "medicament", "medicaments", "ordonnance", "traitement", "bonjour", "maladie", "douleur", "secondaire", "secondaires", "informations", "information", "composition", "generique", "explique", "expliquer", "medecin", "pharmacien", "aujourd", "contient", "prendre"}


@dataclass(frozen=True)
class Medicament:
    id: int
    brand_name: str
    dci: str
    therapeutic_class: str | None


def catalogue(db: Session) -> list[Medicament]:
    """Catalogue lu dans l'index documentaire déjà en mémoire : aucune requête de plus par message."""
    return [Medicament(int(d.id.split(":")[1]), d.meta["drug_name"], d.meta["dci"], d.meta["therapeutic_class"]) for d in rag_service.shared_index(db).docs if d.kind == "drug"]


def medicaments(cat: list[Medicament], t: str) -> list[Medicament]:
    """Médicaments du catalogue nommés dans le message : marque ou substance, avec tolérance aux petites fautes."""
    mots = [_NOMS_ARABES.get(re.sub(r"^(?:ال|لل|بال|و)", "", m), m) for m in re.findall(r"\w+", t)]
    phrase, out = f" {' '.join(mots)} ", []
    for d in cat:
        marque, dci = fold(d.brand_name).split()[0], fold(d.dci)
        noms = {marque, dci}
        if any(f" {n} " in phrase for n in noms) or any(len(m) >= 6 and m not in _COURANTS and len(n) >= 6 and " " not in n and fuzz.ratio(m, n) >= 86 for m in mots for n in noms):
            out.append(d)
    # « Doliprane » nommé : ne pas ajouter toutes les marques de paracétamol
    exacts = [d for d in out if f" {fold(d.brand_name).split()[0]} " in phrase]
    return exacts or out


# ---------- réponses ----------

def _src(i, label, texte, url, ref):
    return {"id": f"S{i}", "kind": "reference", "label": label, "text": texte, "ref": ref, "url": url}


def _docs_sources(docs):
    return [{"id": f"S{i}", "kind": d.kind, "label": d.label, "text": d.text, "ref": d.id} for i, d in enumerate(docs, 1)]


def _liens(lg, *chemins):
    return [{"to": c, "label": LIENS[c][lg]} for c in chemins]


class Dialogue:
    def __init__(self, db: Session, user: models.User, conv: models.ChatConversation, langue: str, maintenant: datetime | None = None):
        self.db, self.user, self.lg, self.now = db, user, langue, maintenant or datetime.now()
        dernier = next((m for m in reversed(conv.messages) if m.role == "assistant"), None)
        self.ctx = (dernier.meta or {}) if dernier else {"attente": "humeur"}       # l'écran a déjà demandé « Comment allez-vous ? »
        self.premier = dernier is None
        self.cat = catalogue(db)

    def t(self, cle: str, **k) -> str:
        s = T[cle][self.lg].format(**k) if k else T[cle][self.lg]
        return re.sub(r"\bsi il(s?)\b", r"s'il\1", s).replace("لـ ال", "لل").replace(" l el ", " lel ")

    def salut(self) -> str:
        h = self.now.hour
        mot = SALUT["matin" if 5 <= h < 12 else "apres_midi" if 12 <= h < 18 else "soir"][self.lg]
        prenom = (self.user.full_name or "").strip().split(" ")[0][:30]
        return f"{mot} {prenom} !" if prenom and self.lg in (FR, TN_LAT) else f"{mot} {prenom}!".replace("  ", " ") if prenom else f"{mot} !" if self.lg in (FR, TN_LAT) else f"{mot}!"

    def _conv(self, texte, intention, chips=None, liens=(), **meta) -> Reponse:
        return Reponse(texte, {"mode": "conversation", "intention": intention, "suggestions": CHIPS[chips][self.lg] if chips else [], "liens": _liens(self.lg, *liens), **meta}, rappel=False)

    # --- santé
    def fiche_maladie(self, k: str, facette: str | None = None, debut: str = "") -> Reponse:
        f, lg = sante()["maladies"][k], self.lg
        src = [_src(1, SOURCE_SANTE, f["nom"][FR], f["url"], f"sante:maladie:{k}")]
        meta = {"mode": "extractif", "intention": "maladie", "sujet": {"type": "maladie", "id": k}}
        if facette == "familles":
            if not f["familles"]:
                return Reponse(self.t("familles_aucune"), meta, src)
            fam = [sante()["familles"][x] for x in f["familles"]]
            for x in fam:
                if x["url"] and x["url"] not in {s["url"] for s in src}:
                    src.append(_src(len(src) + 1, SOURCE_SANTE, x["nom"][FR], x["url"], "sante:famille"))
            lignes = "\n".join(f"• {x['nom'][lg]} : {x['role'][lg]}" for x in fam)
            return Reponse(f"{self.t('familles', n=f['nom'][lg])}\n{lignes}\n\n{self.t('familles_note')}", {**meta, "intention": "familles", "suggestions": CHIPS["maladie"][lg][1:]}, src)
        if facette == "consulter":
            return Reponse(f["consulter"][lg], {**meta, "intention": "consulter"}, src)
        texte = f"{debut}{f['quoi'][lg]}\n\n{f['consulter'][lg]}"
        if f["familles"]:
            texte += f"\n\n{self.t('offre_familles')}"
            meta |= {"propose": "familles", "suggestions": CHIPS["ouinon"][lg]}
        return Reponse(texte, meta, src)

    def fiche_symptomes(self, cles: list[str], t: str, personnel: bool, suite: bool = False) -> Reponse:
        S, lg = sante()["symptomes"], self.lg
        cles = cles[:3]
        et = {FR: " et ", AR: " و", TN_AR: " و", TN_LAT: " w "}[lg]
        noms = et.join(S[k]["nom"][lg] for k in cles)
        d = duree(t)
        avant = self.ctx.get("sujet") or {}
        if d is None and avant.get("duree"):
            d = (avant["duree"], avant.get("jours", 0))
        p = [self.t("sym_note", d=d[0]) if d else self.t("sym_note_sans")] if suite else [self.t("sym_debut" if personnel else "sym_general", n=noms) + " " + self.t("sym_limite")]
        if d and any(S[k]["jours"] is not None and d[1] >= S[k]["jours"] for k in cles):
            p.append(self.t("sym_long"))
        if FRAGILE.search(t):
            p.append(self.t("sym_fragile"))
        anciens = avant.get("ids") or []
        if suite and all(k in anciens for k in cles):
            p.append(self.t("sym_deja"))                                   # déjà dit au message précédent : on ne répète pas tout
        for k in cles if not suite else [k for k in cles if k not in anciens]:
            u = self.t("sym_urgence", u=S[k]["urgence"][lg])
            p.append(("" if len(cles) == 1 else f"{S[k]['nom'][lg][:1].upper()}{S[k]['nom'][lg][1:]}\n") + f"{u}\n{self.t('sym_medecin', m=S[k]['medecin'][lg])}")
        meta = {"mode": "extractif", "intention": "symptome", "sujet": {"type": "symptome", "ids": cles, **({"duree": d[0], "jours": d[1]} if d else {})}}
        if d or suite:
            p.append(self.t("offre_resume"))
            meta |= {"propose": "resume", "suggestions": CHIPS["ouinon"][lg]}
        else:
            p.append(self.t("sym_question"))
            meta |= {"attente": "duree", "suggestions": CHIPS["duree"][lg]}
        return Reponse("\n\n".join(p), meta, [_src(i, SOURCE_SANTE, S[k]["nom"][FR], S[k]["url"], f"sante:symptome:{k}") for i, k in enumerate(cles, 1)])

    def resume(self) -> Reponse:
        from . import allergy_service
        s = self.ctx.get("sujet") or {}
        libre = [f"« {s['libre']} »"] if s.get("libre") else []
        S = sante()["symptomes"]
        meds = "، ".join if self.lg in (AR, TN_AR) else ", ".join
        noms = [m.drug_name + (f" ({', '.join(x for x in (m.dose, m.frequence) if x)})" if m.dose or m.frequence else "") for m in self._mes()]
        allergies = [a.label for a in allergy_service.list_allergies(self.db, self.user)] + list(self.user.allergies or [])
        return Reponse(self.t("resume", s=meds([S[k]["nom"][self.lg] for k in s.get("ids", []) if k in S] + libre) or self.t("non_precise"), d=s.get("duree") or self.t("non_precise"), m=meds(noms) or self.t("aucune"), a=meds(allergies) or self.t("aucune")),
                       {"mode": "conversation", "intention": "resume", "sujet": s})

    # --- données de l'utilisateur
    def _mes(self) -> list[models.UserMedication]:
        return self.db.query(models.UserMedication).filter_by(user_id=self.user.id, active=True).order_by(models.UserMedication.id).all()

    def _posologie(self, m) -> str:
        return (", " if self.lg in (FR, TN_LAT) else "، ").join(x for x in (m.dose, m.frequence, m.duree) if x) or self.t("sans_posologie")

    def mes_medicaments(self) -> Reponse:
        docs = rag_service.user_docs(self.db, self.user)
        if not docs:
            return self._conv(self.t("aucun_med"), "mes_medicaments", liens=("/app/scanner",))
        lignes = "\n".join(f"• {m.drug_name} : {self._posologie(m)}" for m in self._mes())
        return Reponse(f"{self.t('tes_meds')}\n{lignes}", {"mode": "extractif", "intention": "mes_medicaments", "liens": _liens(self.lg, "/app/medicaments", "/app/planning"), "cards": cm.medication_cards(docs)}, _docs_sources(docs), docs, direct=False)

    def mes_prises(self, noms: set[str] | None = None, demain: bool = False) -> Reponse:
        from . import schedule_service
        mes = [m for m in self._mes() if not noms or m.drug_name in noms]
        if not mes:
            return self._conv(self.t("aucun_med"), "mes_prises", liens=("/app/scanner",))
        ev, reste = schedule_service.all_events(self.user, mes)
        jour, h = (self.now.date() + timedelta(days=int(demain))).isoformat(), "00:00" if demain else self.now.strftime("%H:%M")
        auj = [e for e in ev if e["date"] == jour]
        p = [self.t("prises_demain" if demain else "prises_jour") + "\n" + "\n".join(f"• {e['heure']} : {e['medicament']}" + (f" ({e['dose']})" if e.get("dose") else "") for e in auj) if auj else self.t("rien_demain" if demain else "rien_jour")]
        if not demain and (suivante := next((e for e in ev if (e["date"], e["heure"]) > (jour, h)), None)):
            quand = suivante["heure"] if suivante["date"] == jour else f"{suivante['date'][8:]}/{suivante['date'][5:7]} {suivante['heure']}"
            p.append(self.t("prochaine", h=f"{quand}, {suivante['medicament']}"))
        if reste:
            p.append(self.t("sans_horaire", m=", ".join(sorted({r.get("medicament") or r.get("nom") or "?" for r in reste}))))
        docs = [d for d in rag_service.user_docs(self.db, self.user) if d.meta["drug_name"] in {m.drug_name for m in mes}]
        return Reponse("\n\n".join(p), {"mode": "extractif", "intention": "mes_prises", "liens": _liens(self.lg, "/app/planning")}, _docs_sources(docs), docs, direct=False)

    def ordonnances(self) -> Reponse:
        scans = self.db.query(models.ScanSession).filter(models.ScanSession.user_id == self.user.id, models.ScanSession.status != "failed").order_by(models.ScanSession.id.desc()).limit(5).all()
        if not scans and self._mes():
            return self.mes_medicaments()
        if not scans:
            return self._conv(self.t("aucune_ordo"), "ordonnances", liens=("/app/scanner",))
        from .scan_service import effective
        lignes, liens, docs = [], [], []
        for s in scans:
            d = s.created_at.strftime("%d/%m/%Y")
            ok = [effective(i)["drug_name"] or i.nom_lu or "?" for i in s.items if i.status == "confirmed"]
            attente = [i for i in s.items if i.status not in ("confirmed", "rejected")]
            if ok:
                lignes.append("• " + self.t("ordo_ok", d=d, m=", ".join(ok)))
            if attente and s.status != "confirmed":
                lignes.append("• " + self.t("ordo_attente", d=d, n=len(attente)))
                if not liens:
                    liens.append({"to": f"/app/scanner?scan={s.id}", "label": LIENS["scan"][self.lg]})
                    docs = cm.unverified_scan_docs(self.db, self.user, s.id)
        if not lignes:
            return self._conv(self.t("aucune_ordo"), "ordonnances", liens=("/app/scanner",))
        texte = self.t("tes_ordos") + "\n" + "\n".join(lignes)
        if docs:
            texte += "\n\n" + self.t("ordo_non_confirme") + "\n" + "\n".join(f"• {d.text}" for d in docs[:6])
        return Reponse(f"{texte}\n\n{self.t('ordo_photo')}", {"mode": "extractif", "intention": "ordonnances", "liens": liens + _liens(self.lg, "/app/ordonnances", "/app/medicaments")}, _docs_sources(docs))

    def mes_alertes(self) -> Reponse:
        from . import interaction_service
        mes = self._mes()
        if not mes:
            return self._conv(self.t("aucun_med"), "mes_alertes", liens=("/app/scanner",))
        al = [a for a in interaction_service.analyze_user(self.user, mes)["alertes"] if a["niveau"] in ("danger", "attention") and a["type"] in ALERTES]
        if not al:
            return Reponse(self.t("pas_alerte"), {"mode": "extractif", "intention": "mes_alertes", "liens": _liens(self.lg, "/app/alertes")})
        lignes = "\n".join(f"• {' + '.join(a['medicaments'])} : " + (a["message"] if self.lg == FR else ALERTES[a["type"]][self.lg]) for a in al[:4])
        return Reponse(f"{self.t('tes_alertes')}\n{lignes}", {"mode": "extractif", "intention": "mes_alertes", "liens": _liens(self.lg, "/app/alertes")})

    # --- médicament
    def fiche_medicament(self, trouves: list[Medicament], t: str) -> Reponse:
        d0 = trouves[0]
        memes = [d for d in trouves if d.dci == d0.dci]
        nom = d0.brand_name if len(memes) == 1 else fold(t).find(fold(d0.dci)) >= 0 and d0.dci.capitalize() or d0.brand_name.split()[0]
        s, lg = sante(), self.lg
        fam = s["familles"].get(s["classes_catalogue"].get(d0.therapeutic_class or ""))
        p = [] if fold(nom) == fold(d0.dci) else [self.t("med_contient", nom=nom, dci=d0.dci)]
        p.append((f"{nom}. " if not p else "") + (self.t("med_famille", f=fam["nom"][lg], r=fam["role"][lg]) if fam else self.t("med_sans_famille")))
        texte = " ".join(p)
        noms = {d.brand_name for d in memes}
        for m in self._mes():
            if m.drug_name in noms or fold(m.dci) == fold(d0.dci):
                texte += "\n\n" + self.t("med_a_toi", p=f"{m.drug_name}, {self._posologie(m)}")
        if DOSE.search(t):
            texte += "\n\n" + self.t("med_dose")
        if EFFETS.search(t) and "a quoi" not in t:
            texte += "\n\n" + self.t("med_effets")
        texte += "\n\n" + self.t("med_general")
        ids = {f"drug:{d.id}" for d in memes}
        docs = [d for d in rag_service.shared_index(self.db).docs if d.id in ids] + [d for d in rag_service.user_docs(self.db, self.user) if d.meta["drug_name"] in noms or fold(d.meta["dci"]) == fold(d0.dci)]
        src = _docs_sources(docs)
        if fam and fam["url"]:
            src.append(_src(len(src) + 1, SOURCE_SANTE, fam["nom"][FR], fam["url"], "sante:famille"))
        return Reponse(texte, {"mode": "extractif", "intention": "medicament", "sujet": {"type": "medicament", "id": d0.dci}, "cards": cm.medication_cards(docs)}, src, docs, direct=False)

    def peut_prendre(self, meds: list[Medicament], t: str) -> Reponse:
        """Question « je peux prendre… ? » : jamais de oui ni de non, mais les interactions et doublons connus avec son traitement."""
        from .chat_service import _PHRASES
        nommes = {}
        for d in meds:
            nommes.setdefault(d.dci, d.brand_name.split()[0] if fold(d.brand_name).split()[0] in t else d.dci)
        mes = {m.dci.strip().lower(): m.drug_name for m in self._mes()}
        p, noms = [self.t("peut_prendre")], {**mes, **nommes}
        if FRAGILE.search(t):
            p.append(self.t("sym_fragile"))
        for dci, nom in nommes.items():
            if dci in mes and fold(mes[dci]).split()[0] != fold(nom):
                p.append(self.t("deja_meme", a=nom, b=mes[dci], d=dci))
        docs = [d for d in rag_service.interactions_among(self.db, set(noms)) if {d.meta["dci_a"], d.meta["dci_b"]} & set(nommes)]
        for d in docs[:4]:
            g = d.meta["severity"]
            p.append(self.t("inter_connue", a=noms[d.meta["dci_a"]], b=noms[d.meta["dci_b"]], g=_PHRASES[self.lg]["gravites"].get(g, g)) + (f" {d.meta['message']}." if self.lg == FR and "source" not in d.meta["message"] else ""))
        if not docs and len(noms) > 1:
            p.append(self.t("inter_rien"))
        return Reponse("\n\n".join(p), {"mode": "extractif", "intention": "peut_prendre", "sujet": {"type": "medicament", "id": meds[0].dci}, "liens": _liens(self.lg, "/app/alertes")}, _docs_sources(docs[:4]))

    def fiche_officielle(self, t: str) -> Reponse | None:
        """Marque absente du catalogue vérifié mais présente dans un répertoire officiel importé (ANMPS, BDPM)."""
        from . import substances
        s = sante()
        for mot in [m for m in re.findall(r"[a-z0-9]{5,}", t) if m not in _COURANTS][:6]:
            info = substances._officiel(self.db, mot)
            if not info or not (info["substances"] or info["sans_donnees"]):
                continue
            texte = self.t("med_contient", nom=mot.capitalize(), dci=", ".join(info["substances"] + info["sans_donnees"]))
            cat = next((d for d in self.cat if d.dci in info["substances"]), None)
            fam = s["familles"].get(s["classes_catalogue"].get(cat.therapeutic_class or "")) if cat else None
            texte += " " + (self.t("med_famille", f=fam["nom"][self.lg], r=fam["role"][self.lg]) if fam else self.t("med_sans_famille")) + "\n\n" + self.t("med_general")
            return Reponse(texte, {"mode": "extractif", "intention": "medicament", "sujet": {"type": "medicament", "id": mot}},
                           [{"id": "S1", "kind": "drug", "label": info["origine"][:1].upper() + info["origine"][1:], "text": texte, "ref": f"officiel:{mot}"}])
        return None

    # --- aiguillage
    def repondre(self, texte: str) -> Reponse | None:
        """Réponse, ou None si rien n'est reconnu (l'appelant cherche alors dans la base documentaire)."""
        self.brut = re.sub(r"\s+", " ", texte).strip()
        t = normaliser(texte)
        m = SALUTATION.match(t)
        bonjour, reste = bool(m), t[m.end():].strip() if m else t
        if bonjour and not reste:
            return self._conv(f"{self.salut()} {self.t('comment_va')}", "salut", "humeur", attente="humeur")
        r = self._suite(reste) or self._contenu(reste)
        if r and TRAITEMENT.search(reste):
            r.rappel = True
        if r and bonjour and self.premier and r.meta.get("intention") not in ("salut", "cava"):
            r.texte = f"{self.salut()} {r.texte}"
        elif r and bonjour and r.meta.get("intention") == "cava":
            r.texte = f"{self.salut()} {r.texte}"
        return r

    def _suite(self, t: str) -> Reponse | None:
        """Réponses courtes qui n'ont de sens qu'avec le message précédent."""
        ctx, sujet = self.ctx, self.ctx.get("sujet") or {}
        oui, non = bool(OUI.match(t)), bool(NON.match(t))
        if ctx.get("attente") == "humeur":
            if oui:
                return self._conv(self.t("bien"), "bien", "accueil")
            if non or HUMEUR_NON.match(t):
                return self._conv(self.t("pasbien"), "pasbien", attente="probleme")
        propose = ctx.get("propose")
        if propose and oui:
            if propose == "familles" and sujet.get("type") == "maladie":
                return self.fiche_maladie(sujet["id"], "familles")
            if propose == "maladie" and sujet.get("type") == "maladie":
                return self.fiche_maladie(sujet["id"])
            if propose == "resume":
                return self.resume()
        if non:
            return self.fiche_symptomes(sujet["ids"], t, True, suite=True) if ctx.get("attente") == "duree" and sujet.get("ids") else self._conv(self.t("daccord"), "non", "accueil")
        if oui:
            return self._conv(self.t("precisez"), "oui", "accueil")
        court = len(t.split()) <= 9
        if court and INQUIET.search(t) and not maladie(t) and not symptomes(t):
            if sujet.get("type") == "maladie":
                return self.fiche_maladie(sujet["id"], "consulter")
            if sujet.get("type") == "symptome" and sujet.get("ids"):
                return self.fiche_symptomes(sujet["ids"], t, False)
        if sujet.get("libre") and not sujet.get("ids") and ctx.get("attente") == "duree" and (d := duree(t)):
            return Reponse(self.t("sym_note", d=d[0]) + "\n\n" + self.t("offre_resume"), {"mode": "conversation", "intention": "symptome_libre", "sujet": {**sujet, "duree": d[0], "jours": d[1]}, "propose": "resume", "suggestions": CHIPS["ouinon"][self.lg]})
        if sujet.get("type") == "medicament" and court and not medicaments(self.cat, t) and not INTERACTION.search(t) and (EFFETS.search(t) or DOSE.search(t) or re.search(r"contient|composition|sert\b|fih\b|فيه|يصلح", t)):
            if memes := [d for d in self.cat if d.dci == sujet["id"]]:
                return self.fiche_medicament(memes, t)
        if court and DEICTIQUE.search(t) and QUOI.search(t) and not (maladie(t) or symptomes(t) or medicaments(self.cat, t)):
            if sujet.get("type") == "maladie":
                return self.fiche_maladie(sujet["id"])
            if sujet.get("type") == "medicament" and (memes := [d for d in self.cat if d.dci == sujet["id"]]):
                return self.fiche_medicament(memes, t)
        intention, conf = intentions.classer(t)
        if conf >= 0.5 and intention in ("identite", "capacites", "ordonnances", "mes_medicaments", "mes_prises", "mes_alertes", "supprimer", "vie_privee", "merci", "aurevoir", "aide_scan"):
            return None                                                     # l'utilisateur change de sujet
        if sujet.get("type") == "symptome" and sujet.get("ids"):
            nouveaux = [k for k in symptomes(t) if k not in sujet["ids"]]
            if ctx.get("attente") == "duree" and (duree(t) or nouveaux):
                return self.fiche_symptomes(sujet["ids"] + nouveaux, t, True, suite=True)
            if nouveaux and not maladie(t):
                return self.fiche_symptomes(sujet["ids"] + nouveaux, t, True, suite=True)
            if CONSULTER.search(t) and len(t.split()) <= 9:
                return self.fiche_symptomes(sujet["ids"], t, False)
        if sujet.get("type") == "maladie" and sujet.get("id") and not maladie(t) and not symptomes(t) and not A_MOI.search(t) and len(t.split()) <= 9 and not medicaments(self.cat, t):
            if CONSULTER.search(t):
                return self.fiche_maladie(sujet["id"], "consulter")
            if FAMILLES.search(t):
                return self.fiche_maladie(sujet["id"], "familles")
            if SIGNES.search(t) or re.match(r"^(?:et )?(?:pourquoi|explique|comment|3lech|kif[ae]ch|علاش|كيفاش|لماذا|اشرح)\W*\w*\W*$", t):
                return self.fiche_maladie(sujet["id"])
        return None

    def _contenu(self, t: str) -> Reponse | None:
        meds = medicaments(self.cat, t)
        if meds and PEUT_PRENDRE.search(t) and not re.search(r"combien|quand|quelle heure|fois par jour|wa9t|9addech|وقت|متي|قداش|كم مره", t):
            return self.peut_prendre(meds, t)
        if INTERACTION.search(t) and (meds or A_MOI.search(t)):
            return None                                               # moteur d'interactions existant, avec ses sources
        for cle, (motif, txt) in GLOSSAIRE.items():
            if re.search(motif, t) and not meds:
                return self._conv(txt[self.lg], f"glossaire_{cle}")
        intention, conf = intentions.classer(t)
        sym, mal = symptomes(t), maladie(t)
        sur_appli = intention in ("aide_scan", "supprimer", "vie_privee", "langue", "complement", "non_verifie") and conf >= 0.5 and not (mal and QUOI.search(t))
        if not sur_appli:
            if mal and not meds and (QUOI.search(t) or FAMILLES.search(t) or SIGNES.search(t) or not sym):
                veut = FAMILLES.search(t) and not re.match(r"c'?est quoi|qu'?est", t)
                chiffre = self.t("mesure") + "\n\n" if mal in ("hypertension", "diabete") and J_AI.search(t) and MESURE.search(re.sub(r"type [12]", "", t)) else ""
                return self.fiche_maladie(mal, "familles" if veut else None, chiffre)
            if sym and (not meds or J_AI.search(t) and not A_QUOI_SERT.search(t)):
                return self.fiche_symptomes(sym, t, bool(J_AI.search(t)))
        if meds:
            mes = {m.drug_name for m in self._mes()} & {d.brand_name for d in meds}
            if mes and (intention == "mes_prises" or re.search(r"quand|heure|fois par jour|wa9t|وقت|متي|marr[ae]", t)):
                return self.mes_prises(mes)
            return self.fiche_medicament(meds, t)
        if re.search(r"\bprises\b|dwa mta3 ghodwa", t) and A_MOI.search(t) or intention == "mes_prises" and DEMAIN.search(t):
            return self.mes_prises(demain=bool(DEMAIN.search(t)))
        if AUTRE_MALADIE.search(t) and not sur_appli:
            return Reponse(self.t("maladie_inconnue"), {"mode": "conversation", "intention": "maladie_inconnue"}, [_src(1, SOURCE_SANTE, "dossiers de santé", "https://www.ameli.fr/assure/sante/themes", "sante:themes")])
        if AUTRE_DOULEUR.search(t) and not sur_appli and conf < 0.8:
            return Reponse(self.t("sym_inconnu") + "\n\n" + self.t("sym_question"), {"mode": "conversation", "intention": "symptome_inconnu", "attente": "duree", "suggestions": CHIPS["duree"][self.lg], "sujet": {"type": "symptome", "ids": [], "libre": self.brut[:80]}})
        if len(t.split()) <= 7 and DEICTIQUE.search(t) and QUOI.search(t) and intention not in ("mes_alertes", "capacites", "identite") and not re.search(r"verif|incertain|partiel|موكد|مءكد|موكد", t):
            return self._conv(self.t("quoi"), "quoi")
        if intention in POLITESSES and (TRAITEMENT.search(t) or len(t.split()) > 9):
            intention = None
        r = self._intention(intention)
        if r and (conf < 0.6 or intention in ("mes_medicaments", "mes_prises", "mes_alertes", "ordonnances")):
            r.rappel = True
        if r is None or conf < 0.5:
            if A_QUOI_SERT.search(t) and (o := self.fiche_officielle(t)):
                return o
        if r is None and self.ctx.get("attente") == "probleme" and len(t.split()) >= 2:
            return Reponse(self.t("sym_inconnu"), {"mode": "conversation", "intention": "symptome_inconnu"})
        return r

    def _intention(self, i: str | None) -> Reponse | None:
        if i is None:
            return None
        if i in ("mes_medicaments", "mes_prises", "ordonnances", "mes_alertes"):
            return getattr(self, i)()
        if i == "salut":
            return self._conv(f"{self.salut()} {self.t('comment_va')}", "salut", "humeur", attente="humeur")
        if i == "hors_sujet":
            return self._conv(self.t("hors_sujet"), i, "accueil")
        simples = {"cava": ("humeur", (), {"attente": "humeur"}), "bien": ("accueil", (), {}), "pasbien": (None, (), {"attente": "probleme"}), "merci": (None, (), {}), "aurevoir": (None, (), {}), "identite": ("accueil", (), {}),
                   "capacites": ("accueil", (), {}), "aide_scan": (None, ("/app/scanner",), {}), "non_verifie": (None, ("/app/scanner", "/app/medicaments"), {}), "supprimer": (None, ("/app/medicaments", "/app/ordonnances", "/app/parametres"), {}),
                   "vie_privee": (None, ("/app/parametres",), {}), "complement": (None, ("/app/produits",), {}), "langue": (None, (), {}), "critique": ("accueil", (), {})}
        chips, liens, meta = simples[i]
        return self._conv(self.t(i), i, chips, liens, **meta)


# ---------- langue ----------
_FR_SEUL = re.compile(r"\b(?:bonjour|bonsoir|salut|depuis|comment|pourquoi|quand|combien|aussi|toujours|beaucoup|j'ai|hier|aujourd|jours?|semaines?|mois|explique|medicaments?|ordonnances?)\b")
_SANS_LANGUE = re.compile(r"^(?:ok|okay|oui|non|yes|no|\d+[\s\w]{0,10}|merci|bien|super)\W*$")


def langue_du_message(texte: str, conv: models.ChatConversation, imposee: str | None = None) -> str:
    """Langue imposée par l'utilisateur, sinon celle du message ; un mot neutre (« ok », « Doliprane ») garde la langue en cours."""
    if imposee in langues.LANGUES:
        return imposee
    l = langues.detecter_langue(texte)
    t = normaliser(texte)
    if l == FR and conv.messages and (_SANS_LANGUE.match(t) or (len(t.split()) <= 4 and not langues._FR_COURANT.search(t) and not _FR_SEUL.search(t))):
        for m in reversed(conv.messages):
            if m.role == "assistant" and (m.meta or {}).get("langue") in langues.LANGUES:
                return m.meta["langue"]
    # l'arabe littéral d'un mot court (« شكرا ») reste en darija si la conversation est en darija
    if l == AR and len(t.split()) <= 3:
        prec = next(((m.meta or {}).get("langue") for m in reversed(conv.messages) if m.role == "assistant" and (m.meta or {}).get("langue")), None)
        if prec == TN_AR:
            return TN_AR
    return l
