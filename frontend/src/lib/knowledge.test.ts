import { describe, expect, it } from "vitest";
import { ALLERGY_BADGE, ALLERGY_LABEL, addPick, orMissing, pickKey, toItems } from "./knowledge";

describe("knowledge", () => {
  it("n'affiche jamais « aucun lien trouvé » comme sûr", () => {
    expect(ALLERGY_BADGE.none_found).not.toBe("ok");
    expect(ALLERGY_LABEL.none_found.toLowerCase()).not.toMatch(/\bsûr\b/);
    expect(ALLERGY_LABEL.none_found).toContain("≠ sans risque");
  });
  it("sélection : pas de doublon, plafond respecté", () => {
    const a = { key: pickKey("p", 1), label: "A", sub: "", product_id: 1 };
    let l = addPick([], a);
    l = addPick(l, a);
    expect(l).toHaveLength(1);
    for (let i = 2; i < 20; i++) l = addPick(l, { key: pickKey("s", i), label: `S${i}`, sub: "", name: `S${i}` }, 5);
    expect(l).toHaveLength(5);
  });
  it("conversion en éléments d'analyse", () => {
    expect(toItems([{ key: "p1", label: "A", sub: "", product_id: 1 }, { key: "s2", label: "B", sub: "", name: "B" }])).toEqual([{ product_id: 1 }, { name: "B" }]);
  });
  it("champ absent = information non disponible", () => {
    expect(orMissing(null)).toBe("information non disponible");
    expect(orMissing("  ")).toBe("information non disponible");
    expect(orMissing("500 mg")).toBe("500 mg");
  });
});
