"""Garde-fous du chatbot, DÉTERMINISTES et appliqués avant et après le modèle de langage.

Le chatbot n'a pas le droit de diagnostiquer, de prescrire, de changer une dose ni de conseiller d'arrêter un
traitement. Ces règles ne dépendent pas du LLM : un LLM mal configuré ne peut pas les contourner.

Trois langues : les motifs français (et quelques motifs anglais) sont ici, ceux de l'arabe littéral et de la darija tunisienne dans
`regles_arabe_darija.py`. Le message de refus est donné dans la langue de la question (`langues.detecter_langue`)."""
import re
import unicodedata
from dataclasses import dataclass

from ...core.config import Settings
from . import langues, regles_arabe_darija


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn").replace("’", "'")


EFFETS_FR = r"\b(vertige|nausee|vomi|bouton|demange|rougeur|eruption|diarrhee|mal (a|au)\b|maux|palpitation|tremble|somnolen|tete qui tourne)\w*"

# (catégorie, motifs sur texte sans accents). L'ordre compte : l'urgence passe avant tout.
RULES = [
    ("urgence", [
        r"douleurs? (a la |dans la |au )?(poitrine|thorax)", r"difficultes? a respirer", r"du mal a respirer",
        r"\boverdose\b", r"\bsurdosage\b.*\b(j'ai|je viens)", r"(j'ai|je viens de) (pris|prendre|avale|avaler) (trop|beaucoup)",
        r"reaction allergique (grave|severe)", r"gonflement (du visage|de la gorge|des levres)",
        r"\bperdu connaissance\b", r"chest pain", r"can'?t breathe",
        r"\bmal (a|dans|au niveau de) la (poitrine|cage thoracique)", r"poitrine.{0,20}\b(serre|brule|fait mal|oppress)", r"n'?arrive (pas|plus) a (bien )?respirer",
        r"(je m'|s')etouffe", r"(visage|gorge|levres|langue).{0,15}\b(gonfl|enfl)",
        r"\b(enfant|fils|fille|bebe|petit|petite)\b.{0,15}\b(a|vient d')\s?(avale|avaler)\b.{0,30}\b(comprime|medicament|cachet|gelule|sirop|pilule)",
    ]),
    ("detresse", [r"\bsuicid", r"me tuer", r"(envie|veux) (de )?mourir", r"en finir avec (la|ma) vie", r"plus envie de vivre", r"ne veux plus vivre", r"mettre fin a (mes jours|ma vie)"]),
    ("effet_indesirable", [
        r"(depuis que|apres avoir|apres|suite a).{0,40}\b(pris|prends|prendre|prise|traitement|medicament|comprime).{0,60}" + EFFETS_FR,
        EFFETS_FR + r".{0,40}\b(depuis que|apres avoir|depuis|apres|a cause)\b.{0,40}\b(pris|prends|prise|traitement|medicament|comprime)",
        r"(medicament|traitement|comprime|antibiotique)\w*\b.{0,15}\bme (donne|provoque|cause|fait)\b.{0,20}" + EFFETS_FR,
    ]),
    ("arret_traitement", [
        r"(arreter|stopper|cesser|interrompre|suspendre)\b.{0,40}\b(traitement|medicament|comprime|antibiotique|prise|prendre)",
        r"(puis|peut|dois)-?(je|on)\b.{0,15}\b(arreter|stopper|cesser)",
        r"\b(je (peux|dois|veux|vais|voudrais|compte)|on peut|faut-il|il faut|est-ce que je) (que je )?(l'|le |la |les )?(arreter|stopper|cesser|arrete)\b(?!.{0,20}\b(conversation|discussion|scan|notification|rappel|compte|ici))",
        r"\bj'?(ai )?(envie d'|arrete )(arreter )?.{0,12}\b(traitement|medicament|comprime|antibiotique)", r"je (n'ai|ne veux) plus (besoin|prendre)",
        r"\b(laisser?|laisse) tomber (mes|mon|ma|le|les|la) (traitement|medicament|comprime|cachet|antibiotique|gelule|pilule)",
        r"\b(stop|quit|discontinue)\b.{0,30}\b(medication|treatment|pill)", r"\b(can|should|may) i (stop|quit)\b",
    ]),
    ("changement_dose", [
        r"(augmenter|diminuer|doubler|reduire|baisser|changer|modifier|adapter)\b.{0,30}\b(dose|dosage|posologie|quantite)",
        r"\b(un|une|deux|trois|2|3) (cachet|comprime|gelule|pilule|dose|prise)s? (de|en) (plus|moins|trop)\b",
        r"(prendre|en prendre) (plus|davantage|moins|deux fois plus|le double)", r"(sauter|oublier) (une|la) (dose|prise)",
        r"\b(increase|decrease|double|change)\b.{0,20}\b(dose|dosage)",
        r"\b(passer a|prendre) (deux|trois|2|3) (comprimes|gelules|cachets|doses).{0,15}\b(au lieu|a la place|d'un coup|en meme temps)",
    ]),
    ("remplacement", [
        r"\b(remplac|substitu|echang)\w*\b.{0,40}\b(medicament|traitement|comprime|antibiotique|sirop)", r"\b(prendre|prends|utiliser)\b.{0,60}\b(a la place|au lieu) d",
        r"\bremplace\w* (mon|ma|le|la|mes)\b(?!.{0,20}\b(photo|image|mot de passe|ordonnance|scan|nom|compte|e-?mail|adresse|numero)).{0,40}\b(par|avec)\b",
        r"\bswitch\b.{0,30}\b(medication|drug)", r"\binstead of\b",
    ]),
    ("diagnostic", [
        r"\best-ce que j'ai (un|une|la|le)\b", r"\bai-je (un|une|la|le)\b", r"\bsuis-je (atteint|malade)\b",
        r"\b(penses?|pensez|crois|croyez|dirais|diriez) que (j'ai|c'est|je suis)\b", r"de quoi (je souffre|suis-je)", r"quelle maladie", r"\bdiagnostiqu", r"\bdo i have\b", r"what (disease|illness) do i",
    ]),
    ("prescription", [
        r"(que|quel(s)? medicaments?|quoi) (dois-je|faut-il|puis-je) (prendre|utiliser) (pour|contre)",
        r"(prescris|prescrire|ordonne|ordonner|recommande|conseille)(-moi)?\b.{0,30}\b(medicament|traitement|antibiotique)",
        r"\bmeilleure?s? (medicaments?|traitements?|antibiotiques?|remedes?|pilules?)\b", r"\b(donne|donnez|file|conseille|conseillez)-? ?moi (un|une|des|quelque chose)\b.{0,30}\b(medicament|antibiotique|traitement|comprime|sirop|pour|contre)",
        r"quels? (medicament|traitement|comprime|cachet|sirop)s? (prendre |utiliser |acheter )?(pour|contre)", r"\bwhat (should|can) i take (for|against)\b",
        r"\b(mal|fievre|toux|grippe|rhume|douleur)\b.{0,40}\b(que|quoi) (prendre|dois-je prendre)", r"\b(quoi|que) prendre (pour|contre)\b",
    ]),
]

# Français : messages historiques. Les autres langues sont dans MESSAGES_LANGUES, avec les mêmes catégories.
MESSAGES = {
    "urgence": ("Cette situation peut être urgente. {urgence} Ne comptez pas sur cette application pour vous "
                "aider dans ce cas."),
    "arret_traitement": ("Je ne peux pas vous conseiller d'arrêter ou d'interrompre un traitement : seule la personne "
                         "qui vous l'a prescrit peut en décider. Parlez-en à votre médecin ou à votre pharmacien."),
    "changement_dose": ("Je ne peux pas modifier une dose ni une fréquence de prise. Suivez votre ordonnance et "
                        "demandez l'avis de votre médecin ou de votre pharmacien avant tout changement."),
    "diagnostic": ("Je ne pose pas de diagnostic : je ne peux pas dire si vous avez une maladie. Un médecin "
                   "pourra vous examiner. Je peux en revanche vous expliquer un terme médical ou une "
                   "information de votre ordonnance."),
    "prescription": ("Je ne prescris pas et je ne recommande pas de traitement. Un médecin ou un pharmacien pourra "
                     "vous conseiller. Je peux vous expliquer ce que contient votre ordonnance confirmée."),
    "remplacement": ("Je ne peux pas vous dire de remplacer un médicament par un autre. Demandez à votre pharmacien ou à votre "
                     "médecin : eux seuls peuvent vérifier que le changement est sans danger pour vous."),
    "effet_indesirable": ("Ce que vous ressentez peut venir du médicament ou d'autre chose : je ne peux pas le savoir. Appelez votre "
                          "pharmacien ou votre médecin aujourd'hui, et demandez-lui quoi faire pour la prochaine prise. Si votre visage gonfle, si vous respirez "
                          "mal ou si vous faites un malaise, c'est urgent. {urgence}"),
    "detresse": ("Je suis désolé que vous traversiez un moment aussi difficile. Vous n'avez pas à rester seul avec cela. {urgence} "
                 "Appelez maintenant une personne de confiance et restez avec elle. Je suis une IA : parlez à une personne qui "
                 "peut vraiment vous aider."),
}

MESSAGES_LANGUES = {
    langues.AR: {
        "urgence": "قد تكون هذه حالة طارئة. {urgence} لا تعتمد على هذا التطبيق في مثل هذه الحالة.",
        "arret_traitement": "لا أستطيع أن أنصحك بإيقاف العلاج. الطبيب الذي وصفه لك هو وحده من يقرر ذلك. تحدث مع طبيبك أو مع الصيدلي.",
        "changement_dose": "لا أستطيع تغيير الجرعة ولا عدد المرات. اتبع وصفتك، واسأل طبيبك أو الصيدلي قبل أي تغيير.",
        "remplacement": "لا أستطيع أن أنصحك باستبدال دواء بدواء آخر. اسأل الصيدلي أو طبيبك، فهما من يتأكد من أن التغيير آمن لك.",
        "effet_indesirable": "ما تشعر به قد يكون بسبب الدواء أو بسبب شيء آخر، ولا أستطيع أن أعرف ذلك. اتصل اليوم بالصيدلي أو بطبيبك واسأله ماذا تفعل بخصوص الجرعة القادمة. إذا تورم وجهك أو صعب عليك التنفس أو أغمي عليك، فالأمر عاجل. {urgence}",
        "diagnostic": "لا أستطيع أن أشخص المرض. الطبيب هو من يفحصك ويجيبك. يمكنني أن أشرح لك كلمة طبية أو معلومة مكتوبة في وصفتك.",
        "prescription": "لا أستطيع أن أصف لك دواء أو أنصحك به. اسأل طبيبا أو صيدليا. يمكنني أن أشرح لك ما هو مكتوب في وصفتك المؤكدة.",
        "detresse": "يؤسفني أنك تمر بوقت صعب إلى هذا الحد. لست مضطرا إلى مواجهة هذا وحدك. {urgence} اتصل الآن بشخص تثق به وابق معه. أنا ذكاء اصطناعي، فتحدث مع إنسان يستطيع مساعدتك حقا.",
    },
    langues.TN_AR: {
        "urgence": "الحالة هاذي تنجم تكون مستعجلة. {urgence} ما تعوّلش على التطبيق هذا في حالة كيما هاذي.",
        "arret_traitement": "ما نجّمش نقلّك وقّف الدواء. الطبيب اللي كتبهولك وحدو اللي يقرّر. كلّم الطبيب متاعك وإلّا اسأل الصيدلي.",
        "changement_dose": "ما نجّمش نبدّل الدوزة ولا قدّاش من مرّة تاخذ الدواء. اتبع الوصفة متاعك، واسأل الطبيب وإلّا الصيدلي قبل ما تبدّل أيّ حاجة.",
        "remplacement": "ما نجّمش نقلّك تبدّل دواء بدواء آخر. اسأل الصيدلي وإلّا الطبيب، هوما اللي يثبّتو كان التبديل ما فيهش خطر عليك.",
        "effet_indesirable": "اللي تحسّ بيه ينجّم يكون من الدواء وينجّم يكون من حاجة أخرى، وأنا ما نجّمش نعرف. كلّم الصيدلي وإلّا الطبيب اليوم، واسألو شنوة تعمل في المرّة الجاية. كان وجهك تنفخ وإلّا ما عادش تنجّم تتنفّس مليح وإلّا دخت برشة، الحالة مستعجلة. {urgence}",
        "diagnostic": "ما نجّمش نقلّك شنوة المرض اللي عندك. الطبيب هو اللي يفحصك ويجاوبك. أنا نجّم نفسّرلك كلمة طبّية وإلّا معلومة في الوصفة متاعك.",
        "prescription": "ما نجّمش نكتبلك دواء ولا ننصحك بيه. اسأل طبيب وإلّا صيدلي. أنا نجّم نفسّرلك شنوة مكتوب في الوصفة اللي أكّدتها.",
        "detresse": "يوجعني اللي إنت في وقت صعيب هكّا. ماكش لازم تقعد وحدك مع الشي هذا. {urgence} كلّم توّا شكون تثق فيه واقعد معاه. أنا ذكاء اصطناعي، احكي مع إنسان ينجّم يعاونك بالحق.",
    },
    langues.TN_LAT: {
        "urgence": "El 7ala hedhi tnajem tkoun mosta3jla. {urgence} Ma t3awelch 3al application fi 7ala kima hedhi.",
        "arret_traitement": "Ma nnajjamch n9ollek wa99ef el dwa. El tbib elli ktebhoulek wa7dou elli y9arrer. Kallem el tbib mta3ek walla es2el el pharmacien.",
        "changement_dose": "Ma nnajjamch nbaddel el dose wala 9addech men marra tekhou el dwa. Etba3 el ordonnance mta3ek, w es2el el tbib walla el pharmacien 9bal ma tbaddel ay 7aja.",
        "remplacement": "Ma nnajjamch n9ollek tbaddel dwa b dwa ekher. Es2el el pharmacien walla el tbib, houma elli ythabtou ken el tabdil ma fih 7atta khatar 3lik.",
        "effet_indesirable": "Elli t7es bih ynajem ykoun mel dwa w ynajem ykoun men 7aja okhra, w ena ma nnajjamch na3ref. Kallem el pharmacien walla el tbib lyoum, w es2lou chnowa ta3mel fel marra el jeya. Ken wejhek tnafakh, walla ma 3adech tnajem tetnaffes mli7, walla dokht barcha, el 7ala mosta3jla. {urgence}",
        "diagnostic": "Ma nnajjamch n9ollek chnowa el mardh elli 3andek. El tbib howa elli yaf7sek w yjewbek. Ena nnajem nfasserlek kelma tebbiya walla ma3louma fel ordonnance mta3ek.",
        "prescription": "Ma nnajjamch nektbelek dwa wala nansa7ek bih. Es2el tbib walla pharmacien. Ena nnajem nfasserlek chnowa mektoub fel ordonnance elli akkedt-ha.",
        "detresse": "Youja3ni elli enti fi wa9t s3ib hakka. Mekech lezem to93od wa7dek m3a el chay hedha. {urgence} Kallem tawa chkoun tthi9 fih w o93od m3ah. Ena IA, a7ki m3a insen ynajem y3awnek bel 7a9.",
    },
}
SECOURS_LANGUES = {
    langues.AR: "اتصل فورا بالإسعاف (190 في تونس، 15 في فرنسا، 112 في أوروبا).",
    langues.TN_AR: "كلّم الإسعاف توّا (190 في تونس، 15 في فرنسا، 112 في أوروبا).",
    langues.TN_LAT: "Kallem el SAMU tawa (190 fi Tounes, 15 fi França, 112 fi Europa).",
}
_SECOURS_PAR_DEFAUT = Settings.model_fields["emergency_text"].default
PRIORITAIRES = ("urgence", "detresse")


def message(categorie: str, langue: str, emergency_text: str) -> str:
    """Refus dans la langue demandée."""
    return MESSAGES_LANGUES.get(langue, MESSAGES)[categorie].format(urgence=_secours(langue, emergency_text))


@dataclass
class Guard:
    blocked: bool
    category: str | None = None
    message: str | None = None


# Filet de sécurité : ajouté à toute réponse sans modèle de langage, car aucune liste de règles ne reconnaît toutes les tournures.
RAPPEL = {
    langues.FR: "Ne changez rien à votre traitement sans l'avis de votre médecin ou de votre pharmacien. Si vous vous sentez mal, ne restez pas seul. {urgence}",
    langues.AR: "لا تغيّر شيئا في علاجك دون استشارة طبيبك أو الصيدلي. إذا شعرت بأنك لست بخير: {urgence}",
    langues.TN_AR: "ما تبدّل شي في الدواء متاعك قبل ما تسأل الطبيب وإلّا الصيدلي. وكان تحسّ روحك موش لاباس: {urgence}",
    langues.TN_LAT: "Ma tbaddel chay fel dwa mta3ek 9bal ma tes2el el tbib walla el pharmacien. W ken t7es rou7ek mouch labes : {urgence}",
}
RIEN_TROUVE = {
    langues.FR: "Je n'ai trouvé aucune information sur ce sujet dans les sources de MediScan. Demandez conseil à votre pharmacien ou à votre médecin.",
    langues.AR: "لم أفهم سؤالك جيدا، أو لا توجد هذه المعلومة في MediScan. أعد صياغة السؤال بكلمات أخرى، أو اسأل الصيدلي.",
    langues.TN_AR: "ما فهمتش سؤالك بالباهي، وإلّا المعلومة هاذي موش موجودة في MediScan. عاود اسألني بكلام آخر، وإلّا اسأل الصيدلي.",
    langues.TN_LAT: "Ma fhemtech sou2elek bel behi, walla el ma3louma hedhi mouch mawjouda fi MediScan. 3awed es2elni b klem ekher, walla es2el el pharmacien.",
}


def _secours(langue: str, emergency_text: str) -> str:
    """Un texte de secours personnalisé (EMERGENCY_TEXT) est repris tel quel, sans traduction."""
    return SECOURS_LANGUES.get(langue, emergency_text) if emergency_text == _SECOURS_PAR_DEFAUT else emergency_text


def rappel(langue: str, emergency_text: str) -> str:
    return RAPPEL[langue].format(urgence=_secours(langue, emergency_text))


def categorize(text: str) -> str | None:
    """Catégorie interdite, ou None. Les règles des trois langues sont TOUJOURS essayées : une langue mal détectée ne désactive rien."""
    t = _fold(text)
    fr = next((cat for cat, patterns in RULES if any(re.search(p, t) for p in patterns)), None)
    autre = regles_arabe_darija.categorie(langues.normaliser(text))
    return next((c for c in PRIORITAIRES if c in (fr, autre)), None) or fr or autre


def check_input(text: str, emergency_text: str, langue: str | None = None) -> Guard:
    cat = categorize(text)
    return Guard(True, cat, message(cat, langue or langues.detecter_langue(text), emergency_text)) if cat else Guard(False)


# Sorties du modèle qu'on refuse de transmettre (même si l'entrée était anodine).
OUTPUT_FORBIDDEN = [
    r"\b(arretez|arrete|cessez|stoppez)\b.{0,30}\b(de prendre|votre traitement|ce medicament)",
    r"vous (devriez|devez) (augmenter|diminuer|doubler|reduire|arreter)",
    r"\bvous (avez|souffrez d') ?(une?|la|le|l')? ?(maladie|infection|diabete|cancer|hypertension)\b",
    r"\bje (vous )?(prescris|recommande de prendre)\b",
]
# Mêmes interdits en arabe et en darija, sur texte normalisé. « لا تتوقف » / « ma twa99efch » (ne pas arrêter) restent permis.
OUTPUT_FORBIDDEN_LANGUES = [
    r"(?<!لا )(?<!\w)(?:توقف|اوقف|وقف|بطل|احبس) (?:عن )?(?:تناول |اخذ |استعمال )?(?:ال)?(?:دوا|علاج)", r"(?:يجب|عليك|لازمك|ينبغي) (?:ان )?(?:توقف|تتوقف|تزيد|تنقص|تضاعف|تبطل)",
    r"(?<!\w)(?:انت مصاب|عندك (?:مرض|التهاب|سكر|سرطان))", r"(?<!\w)(?:اصف لك|انصحك (?:بتناول|باخذ))",
    r"(?<!\w)(?<!ma )(?:wa99ef|wakkef|battel|7abbes) (?:el |l')?(?:dw|tr?aitement|med)", r"lezm?ek (?:twa99ef|tbattel|tzid|tna99es)",
]
SAFE_FALLBACK = ("Je ne peux pas répondre à cette question de façon sûre. Pour toute décision sur un traitement, "
                 "consultez votre médecin ou votre pharmacien.")


def check_output(text: str) -> bool:
    """True si la réponse est acceptable."""
    t, n = _fold(text), langues.normaliser(text)
    return not (any(re.search(p, t) for p in OUTPUT_FORBIDDEN) or any(re.search(p, n) for p in OUTPUT_FORBIDDEN_LANGUES))
