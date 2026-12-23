/** Mouvement de la lampe : un pendule amorti, et la cordelette qui suit avec un léger retard. Calcul pur, sans DOM. */

/** Vrai si l'appareil demande moins d'animations. */
export const calme = () => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

export const borner = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v));

/** Angles en degrés, vitesses en degrés par seconde. */
export interface Pendule { angle: number; vitesse: number; corde: number; vitesseCorde: number }
export const auRepos = (): Pendule => ({ angle: 0, vitesse: 0, corde: 0, vitesseCorde: 0 });

const DT_MAX = 0.032;                      // onglet resté en arrière-plan : pas de saut brutal au retour

export function avancer(p: Pendule, cible: number, dt: number, surPied = false): Pendule {
  const t = borner(dt, 0, DT_MAX), raideur = surPied ? 90 : 34, frottement = surPied ? 7 : 1.7;
  const vitesse = p.vitesse + (-raideur * (p.angle - cible) - frottement * p.vitesse) * t;
  const angle = p.angle + vitesse * t;
  const vitesseCorde = p.vitesseCorde + (-70 * (p.corde + angle * 0.9) - 2.6 * p.vitesseCorde - vitesse * 1.1) * t;
  return { angle, vitesse, corde: p.corde + vitesseCorde * t, vitesseCorde };
}

export const immobile = (p: Pendule, cible: number) => Math.abs(p.vitesse) + Math.abs(p.vitesseCorde) + Math.abs(p.angle - cible) + Math.abs(p.corde + p.angle * 0.9) < 0.08;
