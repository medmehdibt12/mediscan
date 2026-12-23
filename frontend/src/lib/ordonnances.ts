import type { Resume } from "./types";

export const s = (n: number) => (n > 1 ? "s" : "");

/** État d'une ordonnance en mots simples. « a_verifier » : il reste au moins un médicament ni confirmé ni écarté. */
export function etat(o: Pick<Resume, "status" | "items" | "a_verifier" | "confirmes">): { ton: "ok" | "warn" | "none"; texte: string; aVerifier: boolean } {
  if (o.items === 0 || o.status === "failed") return { ton: "none", texte: "Aucun médicament lu", aVerifier: false };
  if (o.status !== "confirmed" && o.a_verifier > 0)
    return { ton: "warn", texte: `${o.a_verifier} médicament${s(o.a_verifier)} à vérifier`, aVerifier: true };
  if (o.confirmes === 0) return { ton: "none", texte: "Tout a été écarté", aVerifier: false };
  return { ton: "ok", texte: `${o.confirmes} médicament${s(o.confirmes)} confirmé${s(o.confirmes)}`, aVerifier: false };
}

const sansAccent = (t: string) => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
/** Recherche par nom de médicament, sans tenir compte des accents ni des majuscules. */
export function filtrer(l: Resume[], q: string, seulementAVerifier: boolean): Resume[] {
  const m = sansAccent(q.trim());
  return l.filter((o) => (!seulementAVerifier || etat(o).aVerifier) && (!m || o.medicaments.some((x) => sansAccent(x.nom).includes(m))));
}

/** Le serveur enregistre l'heure en temps universel, sans l'indiquer : sans ce « Z », l'heure affichée aurait une heure de retard en Tunisie. */
export const dateServeur = (iso: string) => new Date(/Z|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);
export const dateLongue = (iso: string) => dateServeur(iso).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
export const heure = (iso: string) => dateServeur(iso).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
