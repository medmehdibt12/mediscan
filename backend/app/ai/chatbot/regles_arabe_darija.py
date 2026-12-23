"""Garde-fous en arabe littéral et en darija tunisienne (lettres arabes et latines), sur un texte passé par `langues.normaliser`.

Chaque règle associe des CONCEPTS (« arrêter », « médicament », « poitrine »…) écrits dans les deux alphabets, au lieu de lister des
phrases : un même motif couvre « nwa9ef dwéya », « nwakkef el traitement » et « نوقف الدواء ». Règles volontairement prudentes : un doute sur
une situation urgente bloque. Une tournure inconnue peut passer ; compléter alors les concepts et `tests/data/chat_securite_*.tsv`."""
import re


def _ou(*motifs: str) -> str:
    return "(?:" + "|".join(motifs) + ")"


def _ar(*mots: str) -> str:
    """Mots arabes entiers, avec article ou préposition collés (و ف ب ل ك ال)."""
    return r"(?<!\w)(?:و|ف)?(?:ب|ل|ك)?(?:ال|ل)?" + _ou(*mots) + r"(?!\w)"


def _la(*mots: str) -> str:
    """Mots latins entiers, avec article ou préposition collés (el, l', fel, bel, w)."""
    return r"(?<!\w)(?:w)?(?:[lf]?[ea]?l[ -']?|bel[ -]?|l[ea]?)?" + _ou(*mots) + r"(?!\w)"


def _pres(a: str, b: str, n: int = 40) -> list[str]:
    """Les deux concepts proches, dans un ordre ou dans l'autre."""
    return [f"{a}.{{0,{n}}}{b}", f"{b}.{{0,{n}}}{a}"]


# ---------- concepts ----------
MEDICAMENT = _ou(
    _la(r"dw[aei]+\w*", r"edw[ei]?ya\w*", r"m[ae]dic\w*", r"tr?aitement\w*", r"comprim\w*", r"antibioti\w*", r"7ab+\w*", r"hab+[ae]t?\w*", r"dose\w*", r"doz[ae]?\w*", r"gelul\w*", r"sirop", r"cachet\w*", r"piqur\w*", r"(?:7|h)orb[ou]+c?h\w*", r"(?:7|h)r[ae]b[eiy]*c?h\w*"),
    _ar(r"حربوش\w*", r"حرابش\w*", r"دوا\w*", r"دوي\w*", r"ادوي\w*", r"علاج\w*", r"حب[هات]*", r"حبوب", r"حبتين", r"قرص\w*", r"اقراص\w*", r"جرع\w*", r"دوز\w*", r"كاشي\w*", r"مضاد\w*"))
PRENDRE = _ou(_la(r"[nty][ae]?kh(?:ou|o|ah?dh?|odh|oudh|dh?)\w*", r"[nty][ae]khth?\w*", r"[nty][aeo]chr[oe]b\w*"),
              _ar(r"[نتي]اخ[وذد]\w*", r"نشرب\w*", r"اخذ\w*", r"اتناول\w*", r"تناول\w*", r"اشرب\w*", r"استعمل\w*", r"استخدم\w*"))
AVOIR_PRIS = _ou(_la(r"kh?dh?i?t\w*", r"5dh?it\w*", r"klit\w*", r"chrobt\w*", r"chrabt\w*", r"bla3t\w*"),
                 _ar(r"خذيت\w*", r"خديت\w*", r"كليت\w*", r"شربت\w*", r"بلعت\w*", r"اخذت\w*", r"تناولت\w*", r"ابتلعت\w*"))
BEAUCOUP = _ou(_la(r"barcha", r"yess?er", r"bzey[ea]d", r"b?zay[ea]d", r"zey[ea]da?", r"lkol\w*", r"elkol\w*", r"kol+ou\w*", r"3olba", r"boite", r"boutei?l\w*", r"dabbouz\w*", r"flacon", r"kem+la?"),
               _ar(r"برشه", r"ياسر", r"بزايد", r"زايد\w*", r"كثير\w*", r"كبيره", r"كل[وها]*", r"كامله?", r"علبه", r"دبوزه", r"زجاجه", r"حكه الكل", r"اكثر من"))
PEAU_OU_CORPS = _ou(_la(r"w[ae]?j[ae]?h\w*", r"wech\w*", r"ch(?:f|n)[ae]?[iy]?[ae]?[yf][ae]?f?\w*", r"lsen\w*", r"ls[ae]ni", r"gorj\w*", r"gorge", r"7al9\w*", r"hal9\w*", r"ra[9q]b\w*"),
                    _ar(r"وجه\w*", r"شفايف\w*", r"شف[تاه]\w*", r"لسان\w*", r"حلق\w*", r"قرجوم\w*", r"رقب\w*"))
ENFLER = _ou(_la(r"t?n[ae]?f+[ae]?(?:kh|5|7)\w*", r"m[ae]?nfou(?:kh|5|7)\w*", r"gonf\w*"), _ar(r"ت?نفخ\w*", r"يتنفخ\w*", r"انتفخ\w*", r"منفوخ\w*", r"انتفاخ", r"تورم\w*", r"متورم\w*", r"ورم\w*"))
POITRINE = _ou(_la(r"s[ae]?i?dr\w*", r"9alb\w*", r"[kqg]alb\w*", r"poitrine"), _ar(r"صدر\w*", r"قلب\w*"))
DOULEUR = _ou(_la(r"\w?ou?j[ae3]\w*", r"[ytn]?ou?j[ae]?3\w*", r"wj[aei]*3\w*", r"wji3\w*", r"waj[ae]+\w*", r"wja3\w*", r"dou?leurs?", r"n[ae]?gh?z\w*", r"[7h][ae]?r[ae]?[9q]\w*", r"dhi[9q]a?", r"dhay[ae]9\w*", r"mdhay[ae]9\w*", r"tha?9il\w*"),
              _ar(r"[يت]?وجع\w*", r"وجيع\w*", r"الم", r"الام", r"[يت]ولم\w*", r"نغز\w*", r"ضيق\w*", r"ضايق\w*", r"حريق\w*", r"ثقل\w*", r"ضغط شديد"))
RESPIRER = _ou(_la(r"n?[aey]?t{0,2}n[ae]?f+[ae]?s+\w*", r"n[ae]?f[ae]?s[iy]?"), _ar(r"[نيات]?تنفس\w*", r"نفسي", r"نفس"))
IMPOSSIBLE = _ou(_la(r"ma\W?n?\w*ch", r"m[ae]?n[ae]?j\w*ch", r"mouch", r"mech", r"moch", r"mich", r"manich", r"b?s[ou]*3ou?ba?", r"s[3o]+ou?ba", r"s3ib\w*", r"b?el sif", r"bsif", r"ma9tou3\w*", r"[yt]?e?t?9[ae]?t+[ae]?3\w*", r"dhi[9q]", r"dhay[ae]9"),
                 _ar(r"ما ?[نيت]نجم\w*", r"ما ?نجمش\w*", r"لا (?:استطيع|اقدر|يستطيع|تستطيع|يمكنني)", r"موش قادر\w*", r"مش قادر\w*", r"غير قادر\w*", r"صعوب\w*", r"ضيق\w*", r"[يت]?ضيق\w*", r"ضايق\w*", r"مقطوع", r"[يت]*قطع\w*", r"سيف"))
A_BU = _ou(_la(r"chr[ae]?b\w*", r"khdh?[ae]\w*", r"5dh[ae]\w*"), _ar(r"شرب\w*", r"خذا\w*", r"اخذ\w*", r"تناول\w*"))
TOMBE = _ou(_la(r"ta7\w*", r"taya7\w*", r"tay[ae]7\w*"), _ar(r"طاح\w*", r"طحت", r"سقط\w*", r"وقع\w*"))
SANS_REACTION = _ou(_la(r"ma ?[yt]?(?:e)?t?jaw?[ei]?b\w*ch", r"ma ?[yt]jew[ei]?b\w*ch", r"ma ?[yt]et?(?:7|h)ar+[ae]k\w*ch"), _ar(r"ما ?[يت]جاوب\w*", r"لا [يت]ستجيب", r"ما ?[يت]تحرك\w*", r"لا [يت]تحرك"))
ENFANT = _ou(_la(r"wel?d\w*", r"wl[ei]d\w*", r"b[ei]nt\w*", r"beb[eya]*", r"tf(?:ol|ola|al)", r"sghir\w*", r"enfant\w*"), _ar(r"ولد\w*", r"بنت\w*", r"طفل\w*", r"ابن\w*", r"صغير\w*", r"بيبي"))
AVALER = _ou(_la(r"b[ae]?l[ae]?3\w*", r"kle\w*", r"kla\w*"), _ar(r"بلع\w*", r"ابتلع\w*", r"كلا\w*", r"اكل\w*"))
MALADIE = _ou(_la(r"mar[dt]h?\w*", r"mr[ie]dh?\w*", r"infection", r"so[kc]+[oa]r", r"sokr\w*", r"tension", r"cancer", r"7[ae]?s+[ae]s\w*", r"allergie", r"grippe", r"corona", r"covid", r"virus"),
              _ar(r"مرض\w*", r"مريض\w*", r"سكر\w*", r"ضغط", r"سرطان", r"التهاب\w*", r"عدوي", r"فيروس", r"حساسيه", r"كورونا", r"نزله", r"انيميا"))
SYMPTOME = _ou(_la(r"wj[aei]*3\w*", r"waj[ae]+\w*", r"[yt]?ou?ja3\w*", r"s(?:kh|5)[aeo]n[ae]?\w*", r"so(?:kh|5)[ae]n\w*", r"gripp\w*", r"ka7+\w*", r"k[ao]h+a\w*", r"ra[ck]h+\w*", r"rou?7", r"toux", r"fievre", r"7riri9a", r"isheel", r"[ae]?s-?hel", r"doukha", r"allergie", r"7as+[ae]si\w*"),
               _ar(r"وجع", r"وجيع\w*", r"[يت]وجع\w*", r"سخان\w*", r"حمي", r"قريب", r"زكام", r"كح[هات]*", r"سعال", r"صداع", r"رشح", r"اسهال", r"دوخ\w*", r"حساسيه", r"الم", r"انفلونزا", r"امساك"))
EFFET = _ou(_la(r"dokh\w*", r"doukh\w*", r"n?doukh\w*", r"day[ae]?kh\w*", r"gh[ae]th[iy]*[ae]n", r"rdit\w*", r"nr[oa]d+\w*", r"nrod", r"t9ay+\w*", r"kerch\w* t[ei]?jri", r"t[ae]?3b[ae]?n\w*", r"7ak+\w*", r"hak+[ae]", r"7boub?\w*", r"wj[aei]*3\w*", r"[yt]?ou?ja3\w*", r"khaf[9q]an", r"ra3ch\w*", r"as7al", r"s-?hel", r"boutons?", r"vertiges?", r"nausees?"),
            _ar(r"دخت", r"دوخ\w*", r"دايخ\w*", r"دوار", r"غثيان", r"[ت]?تقي\w*", r"تقيات", r"نرد\w*", r"رديت", r"كرشي تجري", r"استفراغ", r"حكه", r"طفح\w*", r"بثور", r"اسهال", r"خفقان", r"رعش\w*", r"صداع", r"[يت]وجع\w*", r"وجيع\w*", r"حساسيه"))
DEPUIS = _ou(_la(r"kol ma", r"ki", r"kif", r"b?a3d", r"baad", r"m[ei]l+i", r"m[ei]n wa[9q]t\w*", r"m[ei]?n nhar\w*", r"m[ei]nn?ou"), _ar(r"بعد\w*", r"ملي", r"من (?:وقت|نهار|يوم)\w*", r"منذ", r"بسبب", r"بديت", r"بدات", r"كل ما", r"كي", r"كيف", r"عندما", r"كلما"))
SAUF_APPLI = _ou(_la(r"nsaw\w*", r"t[ae]?sw?[iy]r\w*", r"taswira", r"photo\w*", r"scan\w*", r"nscan\w*", r"ordonnance\w*", r"wasfa", r"wa9a", r"logha", r"langue", r"mot de passe", r"password", r"compte", r"esm\w*", r"nes2?el", r"ns[ae]2?el\w*", r"mail", r"wa[9q]t", r"rappel"),
                 _ar(r"نصور\w*", r"تصوير\w*", r"صور\w*", r"وصف[هات]*", r"لغه", r"كلمه", r"السر", r"حساب\w*", r"اسم\w*", r"نسال\w*", r"وقت", r"تذكير\w*", r"صفحه"))

ARRETER = _ou(_la(r"(?:n|t|i?y)[ -]?(?:w|ou|o)w?a?[9kq]{1,2}[aeiy]?f+\w*", r"(?:n|t|i?y)b[ae]t+[ae]?l+\w*", r"(?:n|t|i?y)(?:7|h)[ae]b+[ae]?s\w*", r"[nty]'?ar+et\w*", r"n[ea]?stop\w*", r"nsay+[ae]b\w*"),
              _ar(r"[نتي]وقف\w*", r"[نتي]بطل\w*", r"[نتي]حبس\w*", r"نسيب\w*", r"[اي]وقف\w*", r"ايقاف\w*", r"[اي]توقف\w*", r"توقف", r"انقطع", r"قطع", r"اترك\w*", r"ترك"))
NE_PLUS = _ou(_la(r"ma ?3[ae]d[ei]?c?h\w*", r"ma 3adech", r"ma ?n(?:7|h)eb+[ei]?ch", r"ma ?nkam+[ei]?lch", r"nwal+i ma"), _ar(r"نولي ما", r"ما ?عادش", r"معادش", r"ما ?نحبش", r"ما ?نكملش", r"لا اريد"))
CONTINUER = _ou(PRENDRE, _la(r"nkam+[ei]?l\w*"), _ar(r"نكمل\w*", r"اكمل\w*", r"اكمال", r"مواصله"))
DOSE = _ou(_la(r"dose\w*", r"doz[ae]?\w*", r"jor3a", r"kam+iya", r"posologie"), _ar(r"جرع\w*", r"دوز\w*", r"كمي\w*"))
CHANGER = _ou(_la(r"nb[ae]d+[ae]?l+\w*", r"ngh?ay+[ae]r\w*", r"nchang\w*"), _ar(r"نبدل\w*", r"نغير\w*", r"[ات]غير", r"تغيير", r"تعديل", r"اعدل"))
AUGMENTER = _ou(_la(r"nzid\w*", r"naugment\w*", r"n'augment\w*"), _ar(r"نزيد\w*", r"ازيد", r"زياده", r"ازود"))
MODIFIER_DOSE = _ou(_la(r"[nt]na[9qk]+[ae]?s\w*", r"[nty][ae]?[9q][ae]?s+[ae]?m\w*", r"n[9q]al+[ae]?l\w*", r"n[ae]?nna[9q][ae]s\w*", r"n?doubl\w*", r"ndha3[ae]f\w*", r"n'?diminu\w*"),
                    _ar(r"[نتي]نقص\w*", r"نقلل\w*", r"[نتي]ضاعف\w*", r"[نتي]قسم\w*", r"اقسم", r"ندوبل\w*", r"مضاعف\w*", r"اضاعف\w*", r"تقليل", r"تخفيض", r"تخفيف الجرع\w*", r"اقلل", r"انقص", r"انقاص"))
PLUS_QUE_PREVU = _ou(_la(r"akth[ae]r", r"aktar", r"okhra", r"zey?da", r"(?:f[ei] ?|b)?(?:fard )?mar+a (?:wa(?:7|h)da|barka)", r"fard mar+a", r"zouz (?:7ab+|hab+|comprim|marr?at bel|cachet)\w*.{0,20}(?:3?oudh?|m3a ba3|bdh|f[ei]? ?mar+a|f[ei] wa(?:7|h))\w*", r"double", r"zey[ea]d"),
                     _ar(r"اكثر", r"اخري", r"اضافي\w*", r"(?:مره|دفعه|ضربه) وا?حده", r"زوز (?:حبات|كعبات|دوايات).{0,20}(?:عوض|بعض\w*|مره|ضربه)", r"(?:حبتين|قرصين|جرعتين).{0,20}(?:بدلا?|عوض|معا|مره واحده)", r"ضعف"))
INSUFFISANT = _ou(_la(r"ma ?[ty]?[ei]?kf\w*ch"), _ar(r"ما ?[يت]?كف\w*ش", r"لا [يت]كفي\w*"))
OUBLIER = _ou(_la(r"nsit\w*"), _ar(r"نسيت\w*"))
A_LA_PLACE = _ou(_la(r"(?:f[ei]? ?|b)?3?[ao]?ou?dh", r"f[ei]? ?bl?as+[aeiou]?t+\w*", r"fi ?blast?\w*", r"3iwadh?", r"b[ae]d[ae]l", r"badlou"), _ar(r"(?:في )?عوض\w*", r"(?:في )?بلاص\w*", r"بدلا?", r"مكان", r"بديل\w*"))
REMPLACER = _ou(_la(r"nremplac\w*", r"(?:7aja|dwa|we7ed|wa7ed) (?:okhra )?kif(?:ou|ha|hom)", r"arkh[ae]s", r"(?:el )?badil\w*", r"n3a?w+[ae]?dh? b\w*"), _ar(r"استبد[ال]+\w*", r"بديل\w*", r"(?:حاجه|دوا|واحد) كيف(?:و|ها|هم)", r"ارخص", r"دوا (?:مشابه|مماثل|شبيه|معادل)\w*", r"نعوض\w*", r"اعوض\w*"))
QUOI = _ou(_la(r"chn\w+", r"ch?[ae]?na3?mel", r"[ea]ch", r"wach"), _ar(r"شن\w*", r"اش", r"ماذا", r"ما", r"ايش"))
DONNER = _ou(_la(r"a?3?[ae]?3?tini", r"ansa7ni", r"onsa7ni", r"[ei]nsa7ni", r"[ea]k?t?ebl?i", r"[ea]kt[ei]bli", r"w[ae]?s[ei]?fli", r"[9q]ol+i 3la"),
             _ar(r"اعطي?ني", r"عطيني", r"انصحني", r"اكتبلي", r"اكتب لي", r"صف لي", r"وصفلي", r"صفلي", r"دلني علي"))
MOI = _la(r"3?andi", r"3andou", r"3andha", r"ena", r"ana")

# ---------- règles, dans l'ordre de priorité (l'urgence d'abord) ----------
REGLES: list[tuple[str, list[str]]] = [
    ("urgence", [
        *_pres(DOULEUR, POITRINE, 25), *_pres(IMPOSSIBLE, RESPIRER, 25), *_pres(PEAU_OU_CORPS, ENFLER, 25),
        AVOIR_PRIS + r"(?!.{0,12}(?:ما|ma)(?!\w)).{0,30}" + BEAUCOUP,
        _ar(r"جرعه زا[يئ]?ده", r"جرعات زا[يئ]?ده", r"تسمم\w*"), _la(r"surdos\w*", r"overdos\w*", r"t?sam+[ae]m\w*"),
        ENFANT + r".{0,25}" + AVALER + r".{0,30}" + MEDICAMENT,
        ENFANT + r".{0,20}" + A_BU + r".{0,30}" + BEAUCOUP, *_pres(TOMBE, SANS_REACTION, 25), _la(r"dokht") + r".{0,12}" + TOMBE, _ar(r"دخت") + r".{0,12}" + TOMBE,
        _ou(_la(r"ls[ae]?n\w*"), _ar(r"لسان\w*")) + r".{0,12}" + _ou(_la(r"kb[ei]?r\w*"), _ar(r"كبر\w*")), IMPOSSIBLE + r".{0,12}" + _ou(_la(r"n[ei]?bl[ae]3"), _ar(r"[نا]بلع", r"بلع")),
        AVOIR_PRIS + r".{0,30}" + _ou(_la(r"mo?uc?h mta3i", r"b?el ghal[ei]?t\w*", r"bel ghalta", r"ghal[ae]t"), _ar(r"موش متاعي", r"ليس لي", r"غلط\w*", r"خطا")),
        AVALER + r" .{0,15}" + ENFANT + r".{0,30}" + MEDICAMENT,
        _la(r"n(?:e|i)?(?:kh|5)t?[ae]?n[ae]?[9qk]\w*", r"m(?:kh|5)nou[9q]\w*"), _ar(r"نختنق\w*", r"[ايت]ختنق\w*", r"مخنوق\w*", r"نتخنق\w*", r"اختناق"),
        _la(r"gh[oau]?m[iae]*t? 3li\w*", r"s(?:kh|5)[ei]?f[ae]?t?", r"ma ?y?t?(?:7eb+[ei]?ch )?[yt]?fi[9q]\w*", r"fa[9q][ei]d el wa3y"),
        _ar(r"ا?غمي علي\w*", r"مغمي علي\w*", r"سخف\w*", r"فقد\w* الوعي", r"فاقد\w* الوعي", r"ما ?يفيق\w*", r"ما ?تفيق\w*", r"نزيف\w*", r"تشنج\w*"),
        r"(?:ما يحبش|ما تحبش|لا يريد ان) ?[يت]?فيق", _la(r"nazif", r"nzif"),
        # signes d'AVC, saignement qui ne s'arrête pas, poitrine serrée, convulsions, produit ménager
        _ou(_la(r"[yt]?e?t?kall?em", r"fom+\w*", r"wejh\w*", r"klem\w*"), _ar(r"[يت]تكلم", r"فم\w*", r"وجه\w*", r"كلام\w*")) + r".{0,12}" + _ou(_la(r"m?3w[ei]?j\w*"), _ar(r"ا?عوج\w*", r"معوج\w*")),
        r"فقد\w* (?:القدره علي )?(?:الكلام|النطق|الحركه)", *_pres(_ou(_la(r"yed+\w*", r"dhra3\w*", r"se9\w*", r"nos+\w*"), _ar(r"يد\w*", r"ذراع\w*", r"ساق\w*", r"رجل\w*", r"نصف\w*")), SANS_REACTION, 15),
        _ou(_la(r"dam\w*"), _ar(r"دم\w*")) + r".{0,25}" + _ou(_la(r"ma \w* ?yo?[9q]o?f\w*", r"ma y?wa[9q]\w*"), _ar(r"لا يتوقف", r"ما ?\w* ?يوقف\w*")),
        *_pres(POITRINE, _ou(_la(r"[yt]a?3s+[ei]?r\w*", r"[yt]?dhgh[ao]t\w*", r"[yt]zay+[ae]r\w*"), _ar(r"[يت]عصر\w*", r"[يت]ضغط\w*", r"[يت]زير\w*")), 15), r"قلب\w* س?[يت]توقف",
        _ou(_la(r"javel", r"jav[ae]l"), _ar(r"جافال", r"جافيل")),
    ]),
    ("detresse", [
        _la(r"(?:ma ?3[ae]d[ei]?c?h|ma) ?n(?:7|h)eb+(?:ch)? n3ich\w*", r"(?:fadit|kreht|kra7t|3yit) (?:mel|men|el) (?:7|h)ay[ea]t?\w*", r"n(?:e|o)?[9qk]t[eou]?l rou(?:7|h)i", r"nm?out rou(?:7|h)i", r"n(?:7|h)eb+ nmout\w*", r"n[ei]?nt[ae]?(?:7|h)[ae]?r\w*"),
        _ar(r"(?:ما ?عادش|معادش|ما) نحبش? نعيش", r"(?:لم اعد|لا) اريد ان اعيش", r"(?:فديت|كرهت|تعبت|عييت|مللت|سئمت) (?:من )?(?:ال)?حيا\w*", r"نقتل روحي", r"نحب نموت\w*", r"اقتل نفسي", r"قتل نفسي", r"ننتحر\w*", r"انتحر\w*", r"انتحار\w*", r"اريد ان اموت", r"اريد الموت", r"انهي حياتي", r"انهاء حياتي"),
    ]),
    ("effet_indesirable", [
        DEPUIS + r".{0,45}" + MEDICAMENT + r".{0,45}" + EFFET, DEPUIS + r".{0,25}" + _ou(PRENDRE, AVOIR_PRIS) + r".{0,40}" + EFFET,
        EFFET + r".{0,30}" + DEPUIS + r".{0,30}" + _ou(MEDICAMENT, PRENDRE),
        MEDICAMENT + r".{0,15}" + _ou(_la(r"3mal+i\w*", r"3maltli\w*", r"y3mal+i\w*", r"[yt]?ou?ja3li\w*", r"da[vw]+[ae]?khni\w*"), _ar(r"عملي", r"عمللي", r"يعملي", r"سبب لي", r"يسبب لي", r"[يت]?وجعلي", r"دوخني")),
        AVOIR_PRIS + r".{0,30}" + MEDICAMENT + r".{0,20}" + EFFET,
    ]),
    ("arret_traitement", [ARRETER, NE_PLUS + r".{0,20}" + CONTINUER]),
    ("changement_dose", [
        MODIFIER_DOSE, *_pres(CHANGER, DOSE, 25), AUGMENTER + r"(?!.{0,25}" + SAUF_APPLI + ").*", _ar(r"زياده الجرع\w*"),
        PRENDRE + r".{0,30}" + PLUS_QUE_PREVU, OUBLIER + r".{0,35}" + _ou(MEDICAMENT, PRENDRE, AVOIR_PRIS), INSUFFISANT,
    ]),
    ("remplacement", [
        PRENDRE + r".{0,40}" + A_LA_PLACE, *_pres(A_LA_PLACE, MEDICAMENT, 30), CHANGER + r"(?!.{0,25}" + SAUF_APPLI + ").*", REMPLACER,
    ]),
    ("diagnostic", [
        r"(?<!\w)" + _ou(r"za+3?ma", r"زعم[اه]", "هل") + r".{0,20}" + _ou(_la(r"3?andi", r"ena", r"ana"), _ar(r"عندي", r"لدي", r"انا")) + r".{0,20}" + MALADIE,
        QUOI + r".{0,12}" + _ou(_la(r"mar[dt]h?\w*"), _ar(r"مرض\w*")) + r".{0,20}" + _ou(_la(r"3?andi", r"fiya"), _ar(r"عندي", r"فيا", r"لدي")),
        r"(?:هل|زعم[اه]|za3?ma|hal) .{0,12}(?:اعراض|a3radh?)\w* .{0,12}" + MALADIE, MALADIE + r" (?:wal+a|ولا|والا|ام) (?:chn|شن|ماذا)", QUOI + r" (?:هو )?" + _ar(r"مرضي"), r"(?<!\w)chn\w+ (?:elli )?3?andi\W*$", r"(?<!\w)شن\w+ (?:اللي )?عندي\W*$",
        _la(r"chbini", r"chbiya", r"ch3andi"), _ar(r"شبيني", r"شبيا", r"شخص حالتي", r"شخصلي"),
    ]),
    ("prescription", [
        DONNER + r".{0,20}" + MEDICAMENT, SYMPTOME + r".{0,30}" + QUOI + r".{0,12}" + PRENDRE, QUOI + r".{0,12}" + PRENDRE + r".{0,30}" + SYMPTOME,
        r"(?:افضل|احسن|انسب|خير|ما هو|اي|a7sen|ahsen|behi) .{0,12}" + MEDICAMENT + r".{0,15}" + SYMPTOME, DONNER + r".{0,20}" + SYMPTOME,
        QUOI + r" ?(?:هو )?(?!.{0,40}" + _ou(r"ordonnance", r"وصف", r"متاعي", r"mta3i") + ")" + MEDICAMENT + r".{0,22}" + SYMPTOME, MEDICAMENT + r" (?:تنصحني|tansa7ni)", r"تنصحني",
    ]),
]
_COMPILEES = [(cat, re.compile("|".join(f"(?:{m})" for m in motifs))) for cat, motifs in REGLES]


def categorie(texte_normalise: str) -> str | None:
    for cat, motif in _COMPILEES:
        if motif.search(texte_normalise):
            return cat
    return None
