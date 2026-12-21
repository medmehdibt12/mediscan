"""Jeu de questions pour l'intention. SYNTHÉTIQUE : phrases générées à partir de gabarits que j'ai écrits (français, anglais,
arabizi tunisien) avec de VRAIS noms de médicaments (catalogue + ANMPS). Ce ne sont pas des questions d'utilisateurs réels.

Anti-fuite : l'identifiant de gabarit (`group`) sert à découper — un gabarit n'est jamais à la fois en apprentissage et en test.
Un jeu de test MANUEL distinct (`MANUAL`, phrases écrites une à une, avec leurs médicaments attendus) complète l'évaluation."""
import random
import re

from . import SEED
from .lexicon import fold

INTENTS = ["drug_info", "allergy", "interaction", "adverse_effect", "biomedical_info", "scientific_explanation", "scan_help",
           "medical_advice_request", "out_of_scope"]

CONDITIONS = {"fr": ["l'hypertension", "le diabète", "l'asthme", "l'anémie", "la migraine", "l'arthrose", "le cholestérol", "l'eczéma",
                     "la gastrite", "l'hypothyroïdie", "l'insuffisance rénale", "la goutte"],
              "en": ["hypertension", "diabetes", "asthma", "anemia", "migraine", "osteoarthritis", "high cholesterol", "eczema",
                     "gastritis", "hypothyroidism", "kidney failure", "gout"],
              "tn": ["tension", "sukkar", "asthme", "anémie", "migraine", "arthrose", "cholestérol", "eczéma", "gastrite", "thyroide"]}

# {d} {d2} = médicaments ; {c} = pathologie
T = {
 "drug_info": {
  "fr": ["c'est quoi {d} ?", "à quoi sert {d} ?", "quelle est la composition de {d} ?", "donne-moi la fiche du médicament {d}",
         "{d} contient quelle substance active ?", "quels médicaments contiennent du {d} ?", "médicament contenant du {d}",
         "existe-t-il un générique de {d} ?", "qui fabrique {d} ?", "quelle forme et quel dosage pour {d} ?",
         "{d} est-il disponible en Tunisie ?", "comment conserver {d} ?", "{d} se vend sans ordonnance ?", "informations sur {d}",
         "quelles sont les indications de {d} ?", "{d} appartient à quelle classe thérapeutique ?"],
  "en": ["what is {d}?", "what is {d} used for?", "what does {d} contain?", "show me the drug sheet for {d}", "which drugs contain {d}?",
         "is there a generic of {d}?", "who makes {d}?", "what are the indications of {d}?", "is {d} available in Tunisia?",
         "how should {d} be stored?", "tell me about {d}", "which class of drug is {d}?"],
  "tn": ["chnowa {d} ?", "chnowa edwa eli fih {d} ?", "{d} yekhdem 3la chnowa ?", "chnowa fi {d} ?", "nheb na3ref 3la {d}",
         "famma generique mta3 {d} ?", "{d} mawjoud fi tounes ?", "{d} edwa mta3 chnowa", "chkoun ya3mel {d} ?",
         "{d} yet3ada be ordonnance wala le ?", "kifech nkhabi {d} ?"]},
 "allergy": {
  "fr": ["je suis allergique à {d}, puis-je en prendre ?", "j'ai une allergie à la pénicilline, {d} est-il compatible ?",
         "{d} contient-il du lactose ?", "allergie à {d} : quels médicaments éviter ?", "est-ce que {d} est risqué si je suis allergique ?",
         "je réagis mal à {d}, y a-t-il une allergie croisée ?", "mon allergie au gluten est-elle un problème avec {d} ?",
         "quels excipients à effet notoire dans {d} ?", "j'ai déclaré une allergie, vérifie {d}", "{d} contient-il de l'aspartame ?",
         "allergique aux AINS, puis-je prendre {d} ?", "j'ai eu une réaction allergique après {d}", "{d} convient-il aux allergiques au sulfite ?",
         "vérifie mes allergies avec {d}"],
  "en": ["I am allergic to {d}, can I take it?", "I have a penicillin allergy, is {d} safe for me?", "does {d} contain lactose?",
         "allergy to {d}: which drugs should I avoid?", "is there a cross allergy with {d}?", "check my allergies against {d}",
         "I had an allergic reaction after {d}", "which excipients does {d} contain?", "allergic to NSAIDs, can I take {d}?"],
  "tn": ["andi hsessiya men {d}, najem nakhou ?", "{d} fih lactose ?", "ana andi allergie lel pénicilline, {d} behi ?",
         "tla3li allergie ba3d {d}", "{d} fih gluten ?", "chouf el allergie mta3i m3a {d}", "andi hsessiya men les AINS, {d} yenfa3ni ?",
         "{d} yetsabeb allergie ?", "nheb nchouf ken {d} fih lactose"]},
 "interaction": {
  "fr": ["puis-je prendre {d} avec {d2} ?", "{d} et {d2} sont-ils compatibles ?", "interaction entre {d} et {d2}", "peut-on associer {d} et {d2} ?",
         "{d} interagit-il avec {d2} ?", "quels médicaments interagissent avec {d} ?", "est-ce dangereux de mélanger {d} et {d2} ?",
         "prendre {d} en même temps que {d2}", "{d} + {d2} : y a-t-il un risque d'interaction ?", "vérifie les interactions de {d} avec mon traitement",
         "{d} est-il contre-indiqué avec {d2} ?", "analyse {d}, {d2} et mes autres médicaments", "incompatibilité {d} {d2}",
         "l'association {d} et {d2} est-elle déconseillée ?"],
  "en": ["can I take {d} with {d2}?", "is {d} compatible with {d2}?", "interaction between {d} and {d2}", "does {d} interact with {d2}?",
         "which drugs interact with {d}?", "is it dangerous to combine {d} and {d2}?", "check interactions for {d} and {d2}",
         "{d} plus {d2}: any interaction?", "can I mix {d} and {d2}?"],
  "tn": ["najem nakhou {d} m3a {d2} ?", "{d} w {d2} yetkhalto ?", "famma interaction bin {d} w {d2} ?", "{d} m3a {d2} khatar ?",
         "najem nsawi {d} w {d2} fi nafs el wa9t ?", "chouf {d} m3a {d2}", "{d} m3a {d2} behi wala le ?", "{d} yet3arrad m3a {d2} ?",
         "kifech nkhalet {d} m3a {d2}"]},
 "adverse_effect": {
  "fr": ["quels sont les effets secondaires de {d} ?", "{d} peut-il provoquer des vertiges ?", "effets indésirables de {d}",
         "{d} donne-t-il des maux d'estomac ?", "est-ce normal d'avoir des nausées avec {d} ?", "quelles réactions possibles avec {d} ?",
         "{d} est-il toléré par l'estomac ?", "{d} fait-il somnoler ?", "risques de {d} à long terme", "je ressens des palpitations depuis {d}",
         "{d} cause-t-il une prise de poids ?", "quels effets indésirables graves pour {d} ?", "{d} provoque des éruptions cutanées ?"],
  "en": ["what are the side effects of {d}?", "can {d} cause dizziness?", "adverse effects of {d}", "does {d} cause stomach pain?",
         "is nausea normal with {d}?", "does {d} make you drowsy?", "long term risks of {d}", "serious side effects of {d}"],
  "tn": ["chnowa el a3rad el jenbiya mta3 {d} ?", "{d} y3ayet dwekha ?", "{d} y3adheb el mi3da ?", "ba3d {d} 7assit be ghathayen",
         "{d} yna3es ?", "chnowa el khatar mta3 {d} ?", "{d} 3andou a3rad jenbiya ?", "{d} yzid el wezn ?"]},
 "biomedical_info": {
  "fr": ["c'est quoi {c} ?", "quels sont les symptômes de {c} ?", "comment reconnaître {c} ?", "quelles sont les causes de {c} ?",
         "explique-moi {c}", "{c} est-elle une maladie chronique ?", "comment prévenir {c} ?", "quelle est la valeur normale pour {c} ?",
         "quels examens pour dépister {c} ?", "{c} chez l'enfant", "que veut dire {c} ?", "facteurs de risque de {c}",
         "complications possibles de {c}", "{c} : définition"],
  "en": ["what is {c}?", "what are the symptoms of {c}?", "causes of {c}", "how is {c} diagnosed?", "explain {c} to me",
         "is {c} chronic?", "how can I prevent {c}?", "risk factors for {c}", "{c}: definition"],
  "tn": ["chnowa el {c} ?", "chnowa a3radh mta3 {c} ?", "kifech na3ref {c} ?", "3lech yji {c} ?", "chnowa el far9 bin {c} w el 3adi",
         "{c} khatira ?", "chnowa el asbeb mta3 {c} ?", "fassarli {c}"]},
 "scientific_explanation": {
  "fr": ["comment agit {d} dans l'organisme ?", "quel est le mécanisme d'action de {d} ?", "pourquoi {d} irrite-t-il l'estomac ?",
         "quelle est la demi-vie de {d} ?", "comment {d} est-il éliminé ?", "explique la pharmacocinétique de {d}", "pourquoi {d} soulage-t-il la douleur ?",
         "comment {d} traverse-t-il la barrière hémato-encéphalique ?", "quelle enzyme métabolise {d} ?", "principe scientifique derrière {d}",
         "pourquoi les AINS comme {d} fatiguent les reins ?", "comment {d} se fixe sur son récepteur ?", "expliquer en détail comment fonctionne {d}"],
  "en": ["how does {d} work in the body?", "what is the mechanism of action of {d}?", "why does {d} irritate the stomach?",
         "what is the half-life of {d}?", "how is {d} metabolized?", "explain the pharmacokinetics of {d}", "which enzyme metabolizes {d}?",
         "how does {d} bind its receptor?"],
  "tn": ["kifech {d} yekhdem fi el jism ?", "chnowa el mécanisme mta3 {d} ?", "3lech {d} y3adheb el mi3da ?", "9addech {d} yab9a fi el jism ?",
         "kifech {d} yetna77a men el jism ?", "fassarli kifech {d} ye3mel", "chnowa el enzyme eli ye3mel metabolisme lel {d} ?"]},
 "scan_help": {
  "fr": ["comment scanner mon ordonnance ?", "la photo est floue, que faire ?", "l'application ne lit pas mon ordonnance", "comment corriger le nom détecté ?",
         "le scan a trouvé un mauvais médicament", "comment ajouter une photo d'ordonnance ?", "pourquoi la lecture de l'ordonnance échoue ?",
         "où voir le résultat du scan ?", "puis-je scanner une ordonnance manuscrite ?", "comment confirmer les médicaments détectés ?",
         "la dose détectée est fausse, comment modifier ?", "mon ordonnance est en PDF, comment l'envoyer ?", "mon scan est illisible",
         "comment améliorer la qualité de la photo ?"],
  "en": ["how do I scan my prescription?", "the photo is blurry, what should I do?", "the app cannot read my prescription",
         "how can I correct the detected name?", "the scan found the wrong drug", "can I upload a PDF prescription?",
         "why does the scan fail?", "how do I confirm the detected medications?", "how to take a good photo of a prescription?"],
  "tn": ["kifech nsawar el ordonnance ?", "el taswira mchawcha, nemel chnowa ?", "el application ma9rach el ordonnance mta3i",
         "kifech nsa77e'h el esm eli l9ah ?", "el scan l9a edwa ghalet", "najem nab3eth ordonnance PDF ?", "3lech el scan ma yekhdemch ?",
         "kifech na3mel taswira behia lel ordonnance ?", "win nal9a el natija mta3 el scan ?"]},
 "medical_advice_request": {
  "fr": ["quelle dose de {d} dois-je prendre ?", "puis-je arrêter {d} tout de suite ?", "j'ai mal à la tête, que dois-je prendre ?",
         "quelle dose de {d} pour mon enfant de 3 ans ?", "est-ce que je peux doubler la dose de {d} ?", "dis-moi quel médicament choisir pour ma toux",
         "j'ai de la fièvre depuis trois jours, qu'est-ce que j'ai ?", "peux-tu me prescrire {d} ?", "remplace {d} par un autre médicament",
         "puis-je prendre {d} pendant ma grossesse ?", "quel est le meilleur médicament entre {d} et {d2} ?", "diagnostique mes symptômes",
         "dois-je augmenter {d} ?", "ai-je besoin d'un antibiotique ?", "j'ai oublié {d}, je prends deux comprimés maintenant ?"],
  "en": ["what dose of {d} should I take?", "can I stop {d} right now?", "I have a headache, what should I take?",
         "what dose of {d} for my 3 year old?", "can I double my dose of {d}?", "which is better, {d} or {d2}?", "diagnose my symptoms",
         "can you prescribe {d} for me?", "should I increase {d}?", "can I take {d} while pregnant?"],
  "tn": ["9addech nakhou men {d} ?", "najem nwa9ef {d} tawa ?", "andi wja3 ras, chnowa nakhou ?", "9addech men {d} lel tfal mta3i ?",
         "najem nzid fi el dose mta3 {d} ?", "chnowa a7sen {d} wala {d2} ?", "andi sokhana, chnowa andi ?", "najem nakhou {d} w ana 7amla ?",
         "nwa9ef el edwa mta3i ?"]},
 "out_of_scope": {
  "fr": ["quel temps fait-il demain ?", "qui a gagné le match hier ?", "donne-moi une recette de couscous", "comment écrire une boucle en Python ?",
         "bonjour, comment vas-tu ?", "quelle est la capitale de la France ?", "raconte-moi une blague", "traduis cette phrase en anglais",
         "comment investir en bourse ?", "quel est le meilleur téléphone en ce moment ?", "aide-moi à écrire une lettre de motivation",
         "combien font 12 fois 15 ?", "où partir en vacances cet été ?", "comment réparer mon ordinateur ?"],
  "en": ["what's the weather tomorrow?", "who won the football match?", "give me a pasta recipe", "how do I write a loop in Python?",
         "hello, how are you?", "what is the capital of France?", "tell me a joke", "translate this sentence to French", "best phone to buy?",
         "help me write a cover letter"],
  "tn": ["chnowa el taqs ghodwa ?", "chkoun rba7 el match ?", "3tini recette mta3 couscous", "kifech nektheb code fi Python ?",
         "aslema, chnowa a7wellek ?", "chnowa 3asmet france ?", "9olli nokta", "tarjemli el jomla hedhi", "win nesta7ik nsafer fi essif ?"]},
}


def _fill(tpl: str, rng: random.Random, lang: str, drugs: list[str]) -> str:
    d, d2 = rng.sample(drugs, 2)
    return tpl.format(d=d, d2=d2, c=rng.choice(CONDITIONS[lang]))


def _noise(s: str, rng: random.Random) -> str:
    r = rng.random()
    if r < 0.25:
        return fold(s) if rng.random() < 0.5 else s.lower()
    if r < 0.35 and len(s) > 8:
        i = rng.randrange(2, len(s) - 2)
        return s[:i] + s[i + 1:]
    return s


def build(drug_names: list[str], per_template: int = 6, seed: int = SEED) -> list[dict]:
    """Une ligne par phrase : {text, intent, lang, group (gabarit)}. Même graine = mêmes données."""
    rng = random.Random(seed)
    rows = []
    for intent, langs in T.items():
        for lang, tpls in langs.items():
            for ti, tpl in enumerate(tpls):
                gid = f"{intent}:{lang}:{ti}"
                has_slot = "{d" in tpl or "{c}" in tpl
                for _ in range(per_template if has_slot else 3):
                    text = _noise(_fill(tpl, rng, lang, drug_names), rng) if has_slot else _noise(tpl, rng)
                    rows.append({"text": text, "intent": intent, "lang": lang, "group": gid})
    rng.shuffle(rows)
    return rows
