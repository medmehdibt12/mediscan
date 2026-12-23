import { accueil } from "./accueil";

/** Langue de MediSense : automatique (celle du message) ou choisie à la main. */
export type Langue = "auto" | "fr" | "ar" | "tn_ar" | "tn_lat";
export const LANGUES: { v: Langue; l: string }[] = [
  { v: "auto", l: "Automatique" }, { v: "fr", l: "Français" }, { v: "ar", l: "العربية" }, { v: "tn_ar", l: "تونسي" }, { v: "tn_lat", l: "Tounsi (a-z)" },
];

const moment = (h: number) => (h >= 5 && h < 12 ? 0 : h >= 12 && h < 18 ? 1 : 2);
const SALUTS: Record<Exclude<Langue, "auto" | "fr">, [string, string, string]> = {
  ar: ["صباح الخير", "مساء الخير", "مساء الخير"], tn_ar: ["صباح الخير", "عسلامة", "مسا الخير"], tn_lat: ["Sbe7 el khir", "Aaslema", "Msa el khir"],
};
interface Textes { question: string; presentation: string; ecrire: string; envoyer: string; suggestions: string[] }
const TEXTES: Record<Exclude<Langue, "auto">, Textes> = {
  fr: { question: "Comment allez-vous aujourd’hui ?", presentation: "Vous pouvez me parler de vos ordonnances, d’un médicament, ou de ce que vous ressentez. Je suis une IA, pas un médecin.", ecrire: "Écrivez votre message…", envoyer: "Envoyer",
    suggestions: ["Que sais-tu faire ?", "Quels sont mes médicaments ?", "J’ai mal à la tête", "C’est quoi l’hypertension ?"] },
  ar: { question: "كيف حالك اليوم؟", presentation: "يمكنك أن تحدثني عن وصفاتك أو عن دواء أو عما تشعر به. أنا ذكاء اصطناعي ولست طبيبة.", ecrire: "اكتب رسالتك…", envoyer: "إرسال", suggestions: ["ماذا تستطيع أن تفعل؟", "ما هي أدويتي؟", "عندي صداع", "ما هو ارتفاع ضغط الدم؟"] },
  tn_ar: { question: "لاباس عليك اليوم؟", presentation: "تنجّم تحكيلي على الوصفات متاعك، على دواء، وإلّا على اللي تحسّ بيه. أنا ذكاء اصطناعي، موش طبيبة.", ecrire: "اكتب هوني…", envoyer: "ابعث", suggestions: ["شنوة تنجم تعمل؟", "شنوة الأدوية متاعي؟", "راسي يوجعني", "شنوة هو الضغط؟"] },
  tn_lat: { question: "Labes 3lik lyoum ?", presentation: "Tnajem ta7kili 3la les ordonnances mta3ek, 3la dwa, walla 3la elli t7es bih. Ena IA, mouch tbiba.", ecrire: "Ekteb houni…", envoyer: "Eb3ath", suggestions: ["Chnowa tnajem ta3mel ?", "Chnowa el dwa mta3i ?", "Rassi youja3ni", "Chnowa el tension ?"] },
};
export const textes = (l: Langue): Textes => TEXTES[l === "auto" ? "fr" : l];

export function bienvenue(l: Langue, prenom = "", heure = new Date().getHours()): string {
  const t = textes(l), nom = prenom.trim() ? ` ${prenom.trim()}` : "";
  if (l === "auto" || l === "fr") return `${accueil(heure).salut}${nom} ! ${t.question}\n${t.presentation}`;
  return `${SALUTS[l][moment(heure)]}${nom} ! ${t.question}\n${t.presentation}`;
}

/** Heure de l'appareil, sans fuseau : « 2026-12-23T19:05:00 ». */
export function heureLocale(d = new Date()): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:00`;
}

/** Sépare la réponse du rappel de prudence, affiché en plus petit. */
export function couper(contenu: string, rappel?: string): [string, string] {
  return rappel && contenu.endsWith(rappel) ? [contenu.slice(0, -rappel.length).trim(), rappel] : [contenu, ""];
}
