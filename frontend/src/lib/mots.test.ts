import { describe, expect, it } from "vitest";
import { lecturesUtiles, motsSimples } from "./mots";

describe("mots simples", () => {
  it("traduit les remarques de lecture sans toucher aux valeurs", () => {
    expect(motsSimples("Désaccord TrOCR / EasyOCR sur duree : « 10 jours » ou « 40 jours »."))
      .toBe("Deux lectures différentes pour la durée : « 10 jours » ou « 40 jours ».");
    expect(motsSimples("Lecture easyocr illisible sur cette ligne : écartée (ses valeurs ne sont pas utilisées)."))
      .toBe("Une des deux lectures était illisible : elle n’est pas utilisée.");
    expect(motsSimples("Lecture peu fiable (trocr/easyocr) : à vérifier.")).toBe("Lecture peu sûre : comparez avec votre ordonnance.");
    expect(motsSimples(null)).toBe("");
  });

  it("ne montre les deux lectures que si elles diffèrent", () => {
    expect(lecturesUtiles({ trocr: "1 comprimé", easyocr: "1 Comprimé" })).toEqual([]);
    expect(lecturesUtiles({ trocr: "1 comprimé", easyocr: "4 comprimés" }).map((l) => l.valeur)).toEqual(["1 comprimé", "4 comprimés"]);
    expect(lecturesUtiles({ trocr: null, easyocr: "le soir" }).map((l) => l.valeur)).toEqual(["rien", "le soir"]);
    expect(lecturesUtiles(undefined)).toEqual([]);
  });

  it("aucun mot technique dans les textes des écrans (le laboratoire est réservé aux tests)", () => {
    const fichiers = import.meta.glob<string>("../{pages,components}/*.tsx", { query: "?raw", import: "default", eager: true });
    expect(Object.keys(fichiers).length).toBeGreaterThan(20);
    for (const [nom, source] of Object.entries(fichiers)) {
      if (nom.endsWith("/Lab.tsx")) continue;
      const texte = source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
      expect(texte.match(/TrOCR|EasyOCR|\bOCR\b|Hors base|\bBDPM\)|deux moteurs|\bLLM\b|non calibrée/g), nom).toBeNull();
    }
  });
});
