import { describe, expect, it } from "vitest";
import { accueil } from "./accueil";

describe("accueil selon l'heure", () => {
  it.each([[5, "Bonjour"], [11, "Bonjour"], [12, "Bon après-midi"], [17, "Bon après-midi"], [18, "Bonsoir"], [23, "Bonsoir"], [0, "Bonsoir"], [4, "Bonsoir"]])("%i h : %s", (h, salut) => expect(accueil(h).salut).toBe(salut));
  it("a toujours un message", () => { for (let h = 0; h < 24; h++) expect(accueil(h).message.length).toBeGreaterThan(5); });
});
