/** Passe un fichier déposé sur le tableau de bord à la page Scanner (en mémoire : jamais stocké). */
let pending: File | null = null;
export const handoff = {
  set: (f: File) => { pending = f; },
  take: () => { const f = pending; pending = null; return f; },
};
export const ACCEPTED = ["image/png", "image/jpeg", "application/pdf"];
export const MAX_BYTES = 8 * 1024 * 1024;
export function checkFile(f: File): string | null {
  if (!ACCEPTED.includes(f.type)) return "Format non pris en charge : utilisez une photo JPG, PNG ou un PDF.";
  if (f.size > MAX_BYTES) return "Fichier trop volumineux (8 Mo maximum).";
  return null;
}
