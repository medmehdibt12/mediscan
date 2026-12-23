/** Vrai dans l'application Android MediScan (mobile/android) : une page ne peut pas y enregistrer de fichier, et l'adresse du PC se change là. */
export const dansAppAndroid = (agent: string = navigator.userAgent): boolean => /\bMediScanAndroid\//.test(agent);

/** Fichier gardé par l'application Android quand le téléphone l'a fermée pendant la prise de vue. Cette adresse est servie par l'application, pas par le PC. */
export async function photoDeLApplication(charger: typeof fetch = fetch): Promise<File | null> {
  try {
    const r = await charger("/android/photo", { cache: "no-store" });
    const type = (r.headers.get("content-type") ?? "").split(";")[0];
    if (!r.ok || !/^(image\/(jpeg|png)|application\/pdf)$/.test(type)) return null;
    const b = await r.blob();
    return b.size ? new File([b], `ordonnance.${type === "application/pdf" ? "pdf" : type.slice(6).replace("jpeg", "jpg")}`, { type }) : null;
  } catch { return null; }
}
