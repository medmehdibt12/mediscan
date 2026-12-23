/** Remarques de lecture : le serveur garde un vocabulaire précis (utile pour les mesures), l'écran parle simplement.
 *  Agit aussi sur les ordonnances déjà enregistrées. Les valeurs lues ne sont jamais modifiées. */
const CHAMP: Record<string, string> = { dose: "la dose", frequence: "la fréquence", duree: "la durée" };

export function motsSimples(note: string | null | undefined): string {
  if (!note) return "";
  return note
    .replace(/Désaccord TrOCR \/ EasyOCR sur (\w+) : /g, (_, c: string) => `Deux lectures différentes pour ${CHAMP[c] ?? c} : `)
    .replace(/Lecture (?:trocr|easyocr) illisible sur cette ligne : écartée \(ses valeurs ne sont pas utilisées\)\./g, "Une des deux lectures était illisible : elle n’est pas utilisée.")
    .replace(/Lecture peu fiable \((?:trocr|easyocr)(?:\/(?:trocr|easyocr))*\) : à vérifier\./g, "Lecture peu sûre : comparez avec votre ordonnance.")
    .replace(/absent de la base de médicaments/g, "absent de notre liste de médicaments")
    .replace(/choisissez-le dans la base/g, "cherchez-le dans la liste")
    .replace(/TrOCR/gi, "1re lecture").replace(/EasyOCR/gi, "2e lecture");
}

/** Les deux lectures d'un champ, seulement quand elles aident à décider (elles diffèrent). */
export function lecturesUtiles(r: { trocr?: string | null; easyocr?: string | null } | undefined): { titre: string; valeur: string }[] {
  const a = r?.trocr?.trim(), b = r?.easyocr?.trim();
  if (!a && !b) return [];
  if (a && b && a.toLowerCase() === b.toLowerCase()) return [];
  return [{ titre: "1re lecture", valeur: a || "rien" }, { titre: "2e lecture", valeur: b || "rien" }];
}
