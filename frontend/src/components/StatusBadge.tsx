import { AlertTriangle, Check, CircleDashed, Pencil, ShieldQuestion, Swords } from "lucide-react";
import type { UiState } from "../lib/scanValidation";

const MAP: Record<UiState, { label: string; icon: JSX.Element }> = {
  ok: { label: "Bien lu", icon: <Check size={12} /> },
  user: { label: "Validé par vous", icon: <Pencil size={12} /> },
  uncertain: { label: "À vérifier", icon: <AlertTriangle size={12} /> },
  conflict: { label: "Deux lectures différentes", icon: <Swords size={12} /> },
  missing: { label: "Non trouvé", icon: <CircleDashed size={12} /> },
  to_choose: { label: "À choisir", icon: <ShieldQuestion size={12} /> },
  hors_base: { label: "Pas dans notre liste", icon: <ShieldQuestion size={12} /> },
};

export function StatusBadge({ state, confidence }: { state: UiState; confidence?: number }) {
  const m = MAP[state];
  const pct = confidence && state !== "user" && state !== "missing" && state !== "conflict" ? `Sûreté de la lecture : ${Math.round(confidence * 100)} %` : undefined;
  return <span className={`badge ${state}`} title={pct}>{m.icon}{m.label}</span>;
}
