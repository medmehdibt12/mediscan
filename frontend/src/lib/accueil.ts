/** Message d'accueil de MediSense selon l'heure locale de l'appareil. */
export interface Accueil { salut: string; message: string }

export function accueil(heure = new Date().getHours()): Accueil {
  if (heure >= 5 && heure < 12) return { salut: "Bonjour", message: "Comment puis-je vous aider aujourd’hui ?" };
  if (heure >= 12 && heure < 18) return { salut: "Bon après-midi", message: "Que souhaitez-vous faire aujourd’hui ?" };
  return { salut: "Bonsoir", message: "Bienvenue sur MediScan." };
}
