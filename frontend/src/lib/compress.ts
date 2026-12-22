/** Réduit une grosse photo avant l'envoi : plus rapide à transmettre et à analyser, sans perte utile pour la lecture.
 *  Les PDF, les petites images et tout cas d'échec renvoient le fichier d'origine. */
const MAX_SIDE = 2200;
const THRESHOLD = 1_500_000;

export async function compressImage(file: File): Promise<File> {
  if (!file.type.startsWith("image/") || file.size <= THRESHOLD || typeof createImageBitmap === "undefined") return file;
  try {
    const bmp = await createImageBitmap(file);
    const scale = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
    const w = Math.round(bmp.width * scale), h = Math.round(bmp.height * scale);
    const canvas = document.createElement("canvas");
    canvas.width = w; canvas.height = h;
    const ctx = canvas.getContext("2d");
    if (!ctx) return file;
    ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, w, h);
    ctx.drawImage(bmp, 0, 0, w, h);
    bmp.close();
    const blob = await new Promise<Blob | null>((ok) => canvas.toBlob(ok, "image/jpeg", 0.9));
    if (!blob || blob.size >= file.size) return file;
    return new File([blob], file.name.replace(/\.[^.]+$/, "") + ".jpg", { type: "image/jpeg" });
  } catch {
    return file;
  }
}
