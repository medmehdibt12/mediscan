/** Types et libellés pour l'analyse intelligente, le profil de santé et le laboratoire IA. */

export type AllergyLevel = "confirmed" | "to_verify" | "insufficient" | "none_found";
export type InteractionLevel = "contraindicated" | "major" | "moderate" | "minor" | "insufficient";

/** « none_found » n'est JAMAIS présenté comme sûr : ni vert, ni mot « sûr ». */
export const ALLERGY_LABEL: Record<AllergyLevel, string> = {
  confirmed: "Allergie confirmée", to_verify: "À vérifier", insufficient: "Données insuffisantes", none_found: "Aucun lien trouvé (≠ sans risque)",
};
export const ALLERGY_BADGE: Record<AllergyLevel, string> = { confirmed: "danger", to_verify: "warn", insufficient: "none", none_found: "info" };

export const INTERACTION_LABEL: Record<InteractionLevel, string> = {
  contraindicated: "Contre-indication documentée", major: "Interaction majeure", moderate: "Interaction modérée", minor: "Interaction mineure", insufficient: "Données insuffisantes",
};
export const INTERACTION_BADGE: Record<InteractionLevel, string> = { contraindicated: "danger", major: "danger", moderate: "warn", minor: "info", insufficient: "none" };

export const FACT_LABEL: Record<string, string> = {
  indication: "Indications", contraindication: "Contre-indications", side_effect: "Effets indésirables", precaution: "Précautions", storage: "Conservation",
};
export const FACT_KINDS = ["indication", "contraindication", "side_effect", "precaution", "storage"] as const;

export const INTENT_LABEL: Record<string, string> = {
  drug_info: "Information sur un médicament", allergy: "Allergie", interaction: "Interaction", adverse_effect: "Effets indésirables",
  biomedical_info: "Information biomédicale", scientific_explanation: "Explication scientifique", scan_help: "Aide au scan",
  medical_advice_request: "Demande de conseil médical", out_of_scope: "Hors sujet",
};

export const STATUS_LABEL: Record<string, string> = { imported: "importé", pending_review: "à relire", validated: "validé", rejected: "rejeté" };

export interface Provenance {
  source: { code: string; name: string; url?: string | null; reliability?: string | null; country?: string | null } | null;
  external_id?: string | null; fetched_at?: string | null; source_updated_at?: string | null; country?: string | null;
  reliability?: string | null; validation_status?: string | null;
}
export interface Fact extends Provenance { text: string; language?: string | null; reference_url?: string | null }
export interface Finding { level: AllergyLevel; allergy: string; component?: string | null; explanation: string }
export interface Card extends Provenance {
  id: number; name: string; name_en?: string | null; entity?: string; form?: string | null; strength?: string | null; route?: string | null;
  rx_status?: string | null; is_generic?: boolean; manufacturer?: string | null;
  components: { role: string; name: string; amount?: string | null }[]; classes: { name: string; kind: string }[];
  facts: Record<string, Fact[]>; missing: string[]; allergy_check: { level: AllergyLevel; findings: Finding[]; notice?: string | null; allergies_checked?: number };
}
export interface InteractionItem {
  entities: string[]; substances: string[]; level: InteractionLevel; level_label: string; source_level?: string | null; description?: string | null;
  mechanism?: string | null; consequences?: string | null; precautions?: string | null; reference_url?: string | null; why: string;
  source?: Provenance["source"]; country?: string | null; fetched_at?: string | null;
}
export interface Analysis {
  generated_at: string; items: Card[]; unresolved: { input: string; reason: string; candidates?: { id: number; name: string; country?: string }[] }[];
  interactions: { pairs: { entities: string[]; status: string; level: InteractionLevel | null; note: string | null }[]; interactions: InteractionItem[];
    duplicates: { substance: string; entities: string[]; message: string }[]; max_level: InteractionLevel | null; notice: string };
  allergy_summary: Record<AllergyLevel, number>; missing_info_message: string; pregnancy_context: { status: string; message: string } | null;
  disclaimer: string; emergency: string;
}
export interface SearchResult { products: { id: number; name: string; form?: string | null; strength?: string | null; country?: string | null }[]; substances: { id: number; name: string; name_en?: string | null }[]; found: boolean; message: string | null }
export interface Profile {
  consent: boolean; consent_at: string | null; pregnancy_status: string | null; legacy_allergies: string[]; notice: string; emergency: string;
  allergies: { id: number; kind: string; label: string; reaction?: string | null; recognised_as: { type: string; name: string } | null; declared_at: string }[];
}
export interface AskSection { title: string; items: { text: string; source?: string | null; country?: string | null; why?: string; level?: string; language?: string | null }[] }
export interface AskResult {
  question: string; intent: string; confidence: number; intent_engine: string; mode: string; llm_used: boolean; answer: string; safety: string | null;
  sections: AskSection[]; sources: { source: string | null; country?: string | null; fetched_at?: string | null; validation_status?: string | null; url?: string | null }[];
  entities: { type: string; id: number; name: string; matched_text: string }[]; insufficient: boolean; disclaimer: string;
}

/** Une paire ne contient jamais deux fois le même élément ; renvoie la clé d'unicité d'une sélection. */
export type Pick = { key: string; label: string; sub: string; product_id?: number; name?: string };
export const pickKey = (kind: "p" | "s", id: number) => `${kind}${id}`;
export function addPick(list: Pick[], p: Pick, max = 12): Pick[] {
  if (list.some((x) => x.key === p.key) || list.length >= max) return list;
  return [...list, p];
}
export function toItems(list: Pick[]): { product_id?: number; name?: string }[] {
  return list.map((p) => (p.product_id ? { product_id: p.product_id } : { name: p.name }));
}
/** Texte à afficher pour un champ : jamais vide, jamais inventé. */
export const orMissing = (v: string | null | undefined) => (v && v.trim() ? v : "information non disponible");
