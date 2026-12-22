import { describe, expect, it } from "vitest";
import { blockers, canConfirm, summarize } from "./scanValidation";
import type { FieldInfo, ScanItem } from "./types";

const f = (value: string | null, status: FieldInfo["status"]): FieldInfo => ({ value, status, confidence: 0.9 });
const item = (over: Partial<ScanItem> = {}): ScanItem => ({
  id: 1, position: 0, nom_lu: "Losec", hints: [], drug_name: "Losec 20mg", a_confirmer: false, note: null, status: "pending",
  fields: { nom: f("Losec 20mg", "ok"), dose: f("1 gélule", "ok"), frequence: f("le matin", "ok"), duree: f("1 mois", "ok") },
  ocr_text: null, candidates: [], corrections: {},
  effective: { drug_name: "Losec 20mg", perso: false, dose: "1 gélule", frequence: "le matin", duree: "1 mois" }, ...over,
});

describe("validation des médicaments lus", () => {
  it("tout reconnu : confirmable", () => { expect(canConfirm(item())).toBe(true); });

  it("un champ incertain bloque tant qu'il n'est pas validé", () => {
    const it = item({ fields: { ...item().fields, dose: f("2 gélules", "uncertain") } });
    expect(blockers(it)).toEqual(["Validez : dose"]);
    expect(canConfirm({ ...it, corrections: { dose: "2 gélules" } })).toBe(true);
  });

  it("un désaccord bloque ; un champ manquant peut rester vide", () => {
    const base = item();
    expect(canConfirm({ ...base, fields: { ...base.fields, duree: f(null, "conflict") } })).toBe(false);
    expect(canConfirm({ ...base, fields: { ...base.fields, duree: f(null, "missing") } })).toBe(true);
  });

  it("un nom absent ou seulement présélectionné bloque", () => {
    const base = item();
    const noName = { ...base, drug_name: null, fields: { ...base.fields, nom: f(null, "missing") }, effective: { ...base.effective, drug_name: null } };
    expect(blockers(noName)).toEqual(["Choisissez le nom"]);
    expect(blockers({ ...base, fields: { ...base.fields, nom: f("Losec 20mg", "uncertain") } })).toEqual(["Validez le nom"]);
    expect(canConfirm({ ...noName, corrections: { drug_name: "Lactibiane", perso: true }, effective: { ...noName.effective, drug_name: "Lactibiane", perso: true } })).toBe(true);
  });

  it("un médicament ignoré ne compte pas", () => {
    const rej = item({ status: "rejected" });
    expect(canConfirm(rej)).toBe(false);
    expect(summarize([item(), rej])).toEqual({ total: 1, ready: 1, blocked: 0 });
  });
});
