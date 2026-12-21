import type { FieldKey, ScanItem } from "./types";

export type UiState = "ok" | "uncertain" | "conflict" | "missing" | "user" | "to_choose" | "hors_base";
export const FIELD_KEYS: FieldKey[] = ["dose", "frequence", "duree"];
export const FIELD_LABEL: Record<FieldKey | "nom", string> = { nom: "Médicament", dose: "Dose", frequence: "Fréquence", duree: "Durée" };

/** Une valeur validée ou corrigée par l'utilisateur est enregistrée côté serveur dans `corrections`. */
export function fieldState(item: ScanItem, key: FieldKey): UiState {
  if (key in (item.corrections ?? {})) return "user";
  const s = item.fields[key]?.status;
  if (s === "ok" || s === "uncertain" || s === "conflict" || s === "missing") return s;
  return "missing";
}

export function nameState(item: ScanItem): UiState {
  if (item.corrections?.drug_name) return "user";
  if (!item.fields.nom.value) {
    const s = item.fields.nom.status;
    return s === "to_choose" || s === "hors_base" || s === "conflict" ? s : "missing";
  }
  return item.fields.nom.status === "ok" ? "ok" : "uncertain";
}

export const effectiveName = (item: ScanItem): string | null => item.effective.drug_name ?? null;

/** Ce qui empêche de confirmer ce médicament. Un champ « manquant » peut rester vide (l'utilisateur l'a vu) ;
 *  un champ incertain ou en désaccord doit être validé ou corrigé : rien n'est confirmé sur une simple lecture. */
export function blockers(item: ScanItem): string[] {
  if (item.status === "rejected" || item.status === "confirmed") return [];
  const out: string[] = [];
  const ns = nameState(item);
  if (!effectiveName(item) || (ns !== "ok" && ns !== "user")) out.push(ns === "uncertain" ? "Validez le nom" : "Choisissez le nom");
  for (const k of FIELD_KEYS) {
    const s = fieldState(item, k);
    if (s === "uncertain") out.push(`Validez : ${FIELD_LABEL[k].toLowerCase()}`);
    if (s === "conflict") out.push(`Tranchez : ${FIELD_LABEL[k].toLowerCase()}`);
  }
  return out;
}

export const canConfirm = (item: ScanItem) => item.status !== "rejected" && item.status !== "confirmed" && blockers(item).length === 0;

export function summarize(items: ScanItem[]) {
  const live = items.filter((i) => i.status !== "rejected" && i.status !== "confirmed");
  const ready = live.filter(canConfirm).length;
  return { total: live.length, ready, blocked: live.length - ready };
}
