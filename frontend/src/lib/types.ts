export type Status = "ok" | "uncertain" | "conflict" | "missing" | "to_choose" | "hors_base" | "user";

export interface User {
  id: number; email: string; full_name: string | null; wake: string; bed: string;
  notify_enabled: boolean; notify_lead_min: number; allergies: string[]; consent_version: string | null;
}

export interface Medication {
  id: number; drug_name: string; dci: string; dose: string | null; frequence: string | null; duree: string | null;
  start_date: string; active: boolean; scan_id: number | null; verifie: boolean;
  controle?: "catalogue" | "substance" | "partiel" | "aucun"; substances?: string[];
}

export interface FieldInfo {
  value: string | null; status: Status; confidence: number;
  readings?: { trocr?: string | null; easyocr?: string | null };
  conflicts?: Record<string, string> | null; source?: string | null;
}

export interface Candidate { name: string; score: number; engines?: string[]; perso?: boolean }

export type FieldKey = "dose" | "frequence" | "duree";

export interface ScanItem {
  id: number; position: number; nom_lu: string | null; hints: string[]; drug_name: string | null;
  a_confirmer: boolean; note: string | null; status: "pending" | "corrected" | "confirmed" | "rejected";
  fields: { nom: FieldInfo } & Record<FieldKey, FieldInfo>;
  ocr_text: { trocr: string | null; easyocr: string | null } | null;
  candidates: Candidate[];
  corrections: Record<string, string | boolean | null>;
  effective: { drug_name: string | null; perso: boolean; dose: string | null; frequence: string | null; duree: string | null };
}

/** Une ligne de l'historique des ordonnances. */
export interface Resume {
  id: number; status: string; created_at: string; confirmed_at: string | null; page_count: number;
  items: number; confirmes: number; ecartes: number; a_verifier: number; medicaments: { nom: string; confirme: boolean }[];
}

export interface Scan {
  id: number; status: string; engine: string | null; page_count: number; items: ScanItem[]; avertissement: string;
  quality: unknown; created_at: string;
  traitement?: { id: number; drug_name: string; active: boolean }[];
}

export interface ScheduleEvent { date: string; heure: string; medicament: string; dose: string | null; medication_id: number }
export interface Schedule {
  view: "day" | "week" | "month"; from: string; to: string; days: Record<string, ScheduleEvent[]>;
  non_planifies: { medicament: string; raison: string }[]; total: number;
}
export interface TimelineRow { medication_id: number; medicament: string; start: string; end: string | null; state: string; days_left: number | null }

export interface Alert { niveau: "danger" | "attention" | "info"; type: string; medicaments: string[]; message: string }
export interface Analysis { alertes: Alert[]; niveau_max: string; medicaments_analyses: string[]; avis: string; produits_non_verifies?: string[] }

export interface GraphNode { id: string; label: string; drugs: string[]; mine: boolean; has_documented_data: boolean }
export interface GraphEdge { id: number; source: string; target: string; severity: string; level: string; message: string }
export interface Graph { nodes: GraphNode[]; edges: GraphEdge[]; truncated?: boolean; total_edges?: number; avis: string; legend: { severity: string; level: string; label: string }[] }

export interface ChatSource { id: string; kind: string; label: string; text: string; url?: string | null }
export interface ChatMeta { mode?: string; category?: string; intention?: string; langue?: string; suggestions?: string[]; liens?: { to: string; label: string }[]; rappel?: string; [k: string]: unknown }
export interface ChatMessage { id: number; role: "user" | "assistant"; content: string; sources: ChatSource[]; meta: ChatMeta; created_at: string }
export interface Conversation { id: number; title: string; updated_at: string }

export interface Product { id: number; name: string; category: string; category_label: string; composition: string | null; verifie: false; officiel?: boolean; avertissement?: string }
export interface Supplement { ref: string; name: string; brand: string | null; form: string | null; actives: string[] | null; followed: string[]; warnings: string | null; risk_groups: string | null }
export interface BdpmHit { brand_name: string; dci: string | null; strength: string | null; form: string | null; url: string | null; notes: string[]; deja_au_catalogue: string | null }
export interface DrugRow { id: number; brand_name: string; dci: string; strength: string | null; form: string | null }
