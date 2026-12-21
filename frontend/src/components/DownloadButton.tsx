import { Check, Download, LoaderCircle } from "lucide-react";
import { useState } from "react";

/** Bouton d'export : l'icône descend dans un plateau pendant le téléchargement, puis une coche confirme. */
export function DownloadButton({ label, onDownload }: { label: string; onDownload: () => Promise<boolean> }) {
  const [state, setState] = useState<"idle" | "busy" | "done">("idle");
  async function run() {
    if (state === "busy") return;
    setState("busy");
    const ok = await onDownload();
    setState(ok ? "done" : "idle");
    if (ok) window.setTimeout(() => setState("idle"), 2200);
  }
  return (
    <button className={`btn dl ${state}`} type="button" onClick={() => void run()} aria-live="polite">
      <span className="dl-icon" aria-hidden="true">
        {state === "idle" && <Download size={16} />}
        {state === "busy" && <LoaderCircle size={16} className="spin" />}
        {state === "done" && <Check size={16} />}
      </span>
      {state === "busy" ? "Préparation…" : state === "done" ? "Téléchargé" : label}
    </button>
  );
}
