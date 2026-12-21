import { describe, expect, it } from "vitest";
import { isChunkError } from "./ErrorBoundary";

describe("isChunkError", () => {
  it("reconnaît un chunk introuvable après un redéploiement", () => {
    expect(isChunkError(new TypeError("Failed to fetch dynamically imported module: http://x/web/assets/Scanner-abc.js"))).toBe(true);
    expect(isChunkError(new Error("error loading dynamically imported module"))).toBe(true);
    expect(isChunkError(new Error("Importing a module script failed."))).toBe(true);
  });
  it("ne confond pas avec une erreur de rendu ordinaire", () => {
    expect(isChunkError(new Error("Cannot read properties of undefined (reading 'map')"))).toBe(false);
  });
});
