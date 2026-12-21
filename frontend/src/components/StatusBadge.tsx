import { AlertTriangle, Check, CircleDashed, Pencil, ShieldQuestion, Swords } from "lucide-react";
import type { UiState } from "../lib/scanValidation";

const MAP: Record<UiState, { label: string; icon: JSX.Element }> = {
  ok: { label: "Reconnu", icon: <Check size={12} /> },
  user: { label: "Validé par vous", icon: <Pencil size={12} /> },
  uncertain: { label: "Incertain", icon: <AlertTriangle size={12} /> },
  conflict: { label: "Désaccord", icon: <Swords size={12} /> },
  missing: { label: "Manquant", icon: <CircleDashed size={12} /> },
  to_choose: { label: "À choisir", icon: <ShieldQuestion size={12} /> },
  hors_base: { label: "Hors base", icon: <ShieldQuestion size={12} /> },
};

export function StatusBadge({ state, confidence }: { state: UiState; confidence?: number }) {
  const m = MAP[state];
  const pct = confidence && state !== "user" && state !== "missing" && state !== "conflict" ? ` · ${Math.round(confidence * 100)} %` : "";
  return <span className={`badge ${state}`}>{m.icon}{m.label}{pct}</span>;
}
