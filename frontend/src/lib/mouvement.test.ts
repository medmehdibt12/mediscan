import { describe, expect, it } from "vitest";
import { auRepos, avancer, borner, immobile } from "./mouvement";

const simuler = (secondes: number, impulsion: number, cible = 0, pied = false) => {
  let p = { ...auRepos(), vitesse: impulsion }, max = 0, passages = 0;
  for (let i = 0; i < secondes * 60; i++) { const avant = p.angle; p = avancer(p, cible, 1 / 60, pied); max = Math.max(max, Math.abs(p.angle)); if (avant * p.angle < 0) passages++; }
  return { p, max, passages };
};

describe("mouvement de la lampe", () => {
  it("se balance puis s'arrête", () => {
    const { p, max, passages } = simuler(12, 62);
    expect(passages).toBeGreaterThan(4);          // un vrai balancement, pas un simple retour
    expect(max).toBeLessThan(15);
    expect(immobile(p, 0)).toBe(true);
  });
  it("rejoint l'inclinaison demandée", () => expect(simuler(12, 0, 5).p.angle).toBeCloseTo(5, 1));
  it("est plus raide sur pied", () => expect(simuler(4, 62, 0, true).max).toBeLessThan(simuler(4, 62).max));
  it("reste stable après une longue pause de l'onglet", () => { const p = avancer({ ...auRepos(), vitesse: 60 }, 0, 30); expect(Math.abs(p.angle)).toBeLessThan(3); });
  it("borne une valeur", () => { expect(borner(9, 0, 5)).toBe(5); expect(borner(-1, 0, 5)).toBe(0); });
});
