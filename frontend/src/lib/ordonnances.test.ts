import { describe, expect, it } from "vitest";
import { dateServeur, etat, filtrer } from "./ordonnances";
import type { Resume } from "./types";

const o = (x: Partial<Resume> = {}): Resume => ({
  id: 1, status: "needs_review", created_at: "2026-12-20T10:00:00", confirmed_at: null, page_count: 1, items: 2, confirmes: 0, ecartes: 0, a_verifier: 2,
  medicaments: [{ nom: "Timoférol", confirme: false }], ...x,
});

describe("historique des ordonnances", () => {
  it("dit l'état avec des mots simples", () => {
    expect(etat(o())).toEqual({ ton: "warn", texte: "2 médicaments à vérifier", aVerifier: true });
    expect(etat(o({ a_verifier: 1, confirmes: 1 })).texte).toBe("1 médicament à vérifier");
    expect(etat(o({ status: "confirmed", a_verifier: 0, confirmes: 2 }))).toEqual({ ton: "ok", texte: "2 médicaments confirmés", aVerifier: false });
    expect(etat(o({ a_verifier: 0, confirmes: 0 })).texte).toBe("Tout a été écarté");
    expect(etat(o({ items: 0, a_verifier: 0 })).texte).toBe("Aucun médicament lu");
  });

  it("cherche sans accent ni majuscule", () => {
    const l = [o(), o({ id: 2, status: "confirmed", a_verifier: 0, confirmes: 1, medicaments: [{ nom: "Doliprane 1000mg", confirme: true }] })];
    expect(filtrer(l, "TIMOFEROL", false).map((x) => x.id)).toEqual([1]);
    expect(filtrer(l, "", true).map((x) => x.id)).toEqual([1]);
    expect(filtrer(l, "dolip", true)).toEqual([]);
    expect(filtrer(l, " ", false)).toHaveLength(2);
  });

  it("lit l'heure du serveur comme une heure universelle", () => {
    expect(dateServeur("2026-12-20T10:00:00").toISOString()).toBe("2026-12-20T10:00:00.000Z");
    expect(dateServeur("2026-12-20T10:00:00+01:00").toISOString()).toBe("2026-12-20T09:00:00.000Z");
  });
});
