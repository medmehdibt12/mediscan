import { describe, expect, it } from "vitest";
import { bienvenue, couper, heureLocale, LANGUES, textes } from "./chatLangues";

describe("discussion", () => {
  it("salue selon l'heure et la langue", () => {
    expect(bienvenue("auto", "Mahdi", 8)).toMatch(/^Bonjour Mahdi ! Comment/);
    expect(bienvenue("fr", "", 14)).toMatch(/^Bon après-midi ! /);
    expect(bienvenue("fr", "", 22)).toMatch(/^Bonsoir ! /);
    expect(bienvenue("tn_lat", "Mahdi", 8)).toMatch(/^Sbe7 el khir Mahdi !/);
    expect(bienvenue("ar", "", 20)).toMatch(/^مساء الخير/);
  });
  it("dit que c'est une IA dans chaque langue", () => {
    for (const { v } of LANGUES) { expect(textes(v).presentation).toMatch(/IA|ذكاء اصطناعي/); expect(textes(v).suggestions).toHaveLength(4); }
  });
  it("envoie l'heure de l'appareil", () => expect(heureLocale(new Date(2026, 11, 3, 9, 5))).toBe("2026-12-03T09:05:00"));
  it("sépare le rappel de prudence", () => {
    expect(couper("Réponse.\n\nRappel", "Rappel")).toEqual(["Réponse.", "Rappel"]);
    expect(couper("Réponse.")).toEqual(["Réponse.", ""]);
  });
});
