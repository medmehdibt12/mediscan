const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const parseISO = (s: string) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
export const addDays = (d: Date, n: number) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
export const dayLabel = (s: string) => cap(parseISO(s).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" }));
export const shortDay = (s: string) => cap(parseISO(s).toLocaleDateString("fr-FR", { weekday: "short", day: "numeric" }));
export const monthLabel = (d: Date) => cap(d.toLocaleDateString("fr-FR", { month: "long", year: "numeric" }));
export const greeting = (h = new Date().getHours()) => (h < 5 ? "Bonne nuit" : h < 18 ? "Bonjour" : "Bonsoir");
export const minutesOf = (hhmm: string) => { const [h, m] = hhmm.split(":").map(Number); return h * 60 + m; };

export const LEVEL_LABEL: Record<string, string> = { danger: "Important", attention: "Attention", info: "Information" };
export const TYPE_LABEL: Record<string, string> = {
  doublon: "Doublon de substance", interaction: "Interaction", dose_max: "Dose maximale", pas_de_donnees: "Pas de données",
  a_confirmer: "À confirmer", dose_non_verifiable: "Dose non vérifiable", allergie: "Allergie", non_verifie: "Produit non vérifié",
};
export const fileSize = (n: number) => (n < 1024 * 1024 ? `${Math.round(n / 1024)} Ko` : `${(n / 1024 / 1024).toFixed(1)} Mo`);
