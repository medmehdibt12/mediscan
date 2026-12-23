import { describe, expect, it } from "vitest";
import { dansAppAndroid, photoDeLApplication } from "./mobile";

describe("application Android", () => {
  it("se reconnaît à son nom, pas au téléphone", () => {
    expect(dansAppAndroid("Mozilla/5.0 (Linux; Android 14) Chrome/140 Mobile MediScanAndroid/1.0")).toBe(true);
    expect(dansAppAndroid("Mozilla/5.0 (Linux; Android 14) Chrome/140 Mobile")).toBe(false);
  });

  it("récupère la photo gardée par l'application, et rien d'autre", async () => {
    const rep = (corps: string, type: string, status = 200) => (() => Promise.resolve(new Response(corps, { status, headers: { "content-type": type } }))) as unknown as typeof fetch;
    const f = await photoDeLApplication(rep("xx", "image/jpeg"));
    expect([f?.name, f?.type, f?.size]).toEqual(["ordonnance.jpg", "image/jpeg", 2]);
    expect((await photoDeLApplication(rep("%PDF", "application/pdf")))?.name).toBe("ordonnance.pdf");
    expect(await photoDeLApplication(rep("{}", "application/json", 404))).toBeNull();
    expect(await photoDeLApplication(rep("<html>", "text/html"))).toBeNull();
    expect(await photoDeLApplication((() => Promise.reject(new Error("réseau"))) as unknown as typeof fetch)).toBeNull();
  });
});
