import { FileText, ImagePlus, Upload } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { compressImage } from "../lib/compress";
import { checkFile } from "../lib/handoff";

/** Détecte un fichier glissé n'importe où dans la fenêtre : affiche un voile et renvoie le fichier relâché. */
export function useWindowDrop(onFile: (f: File) => void, enabled = true) {
  const [over, setOver] = useState(false);
  const depth = useRef(0);
  useEffect(() => {
    if (!enabled) return;
    const hasFiles = (e: DragEvent) => !!e.dataTransfer && Array.from(e.dataTransfer.types).includes("Files");
    const enter = (e: DragEvent) => { if (hasFiles(e)) { depth.current++; setOver(true); } };
    const leave = (e: DragEvent) => { if (hasFiles(e) && --depth.current <= 0) { depth.current = 0; setOver(false); } };
    const overFn = (e: DragEvent) => { if (hasFiles(e)) e.preventDefault(); };
    const drop = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      e.preventDefault(); depth.current = 0; setOver(false);
      const f = e.dataTransfer?.files?.[0]; if (f) onFile(f);
    };
    const paste = (e: ClipboardEvent) => {
      const f = Array.from(e.clipboardData?.files ?? [])[0]; if (f) onFile(f);
    };
    window.addEventListener("dragenter", enter); window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", overFn); window.addEventListener("drop", drop); window.addEventListener("paste", paste);
    return () => {
      window.removeEventListener("dragenter", enter); window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", overFn); window.removeEventListener("drop", drop); window.removeEventListener("paste", paste);
    };
  }, [onFile, enabled]);
  return over;
}

export function Dropzone({ onFile, onError, compact = false, busy = false }: { onFile: (f: File) => void; onError: (m: string) => void; compact?: boolean; busy?: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  const [hover, setHover] = useState(false);
  const take = useCallback(async (original: File | undefined) => {
    if (!original) return;
    const f = await compressImage(original);          // une photo de téléphone dépasse souvent 8 Mo : on la réduit avant le contrôle
    const err = checkFile(f);
    if (err) onError(err); else onFile(f);
  }, [onFile, onError]);

  return (
    <div
      className={`dropzone ${hover ? "hover" : ""} ${compact ? "compact" : ""}`} role="button" tabIndex={0} aria-label="Déposer ou choisir une ordonnance"
      onClick={() => !busy && input.current?.click()}
      onKeyDown={(e) => { if ((e.key === "Enter" || e.key === " ") && !busy) { e.preventDefault(); input.current?.click(); } }}
      onDragOver={(e) => { e.preventDefault(); setHover(true); }} onDragLeave={() => setHover(false)}
      onDrop={(e) => { e.preventDefault(); e.stopPropagation(); setHover(false); void take(e.dataTransfer.files?.[0]); }}
    >
      <div className="dz-art" aria-hidden="true">
        <span className="dz-ring" /><span className="dz-ring r2" />
        <div className="dz-icon">{hover ? <Upload size={compact ? 26 : 34} /> : <ImagePlus size={compact ? 26 : 34} />}</div>
      </div>
      <div className="dz-text">
        <strong>{hover ? "Relâchez pour déposer" : <><span className="a-souris">Glissez votre ordonnance ici</span><span className="au-doigt">Choisissez votre ordonnance</span></>}</strong>
        <span className="muted small"><span className="a-souris">ou cliquez pour choisir un fichier · vous pouvez aussi coller une image (Ctrl+V)</span><span className="au-doigt">Touchez ici pour prendre une image de votre téléphone</span></span>
        <span className="faint small"><FileText size={13} /> JPG, PNG ou PDF · 8 Mo maximum · l’image n’est jamais enregistrée</span>
      </div>
      {/* stopPropagation : sinon le clic remonte à la zone, qui ouvrirait le choix de fichiers à la place de l’appareil photo */}
      <input ref={input} onClick={(e) => e.stopPropagation()} type="file" accept="image/png,image/jpeg,application/pdf" hidden onChange={(e) => { void take(e.target.files?.[0]); e.target.value = ""; }} />
      <input id="camera-input" onClick={(e) => e.stopPropagation()} type="file" accept="image/*" capture="environment" hidden onChange={(e) => { void take(e.target.files?.[0]); e.target.value = ""; }} />
    </div>
  );
}
