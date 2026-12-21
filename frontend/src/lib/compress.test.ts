import { describe, expect, it } from "vitest";
import { compressImage } from "./compress";

describe("compressImage", () => {
  it("laisse un PDF intact", async () => {
    const pdf = new File([new Uint8Array(3_000_000)], "o.pdf", { type: "application/pdf" });
    expect(await compressImage(pdf)).toBe(pdf);
  });
  it("laisse une petite image intacte", async () => {
    const img = new File([new Uint8Array(1000)], "o.png", { type: "image/png" });
    expect(await compressImage(img)).toBe(img);
  });
  it("renvoie le fichier d'origine si le décodage échoue", async () => {
    const bad = new File([new Uint8Array(2_000_000)], "o.png", { type: "image/png" });
    expect(await compressImage(bad)).toBe(bad);
  });
});
