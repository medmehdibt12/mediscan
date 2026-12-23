import { describe, expect, it } from "vitest";

const sources = import.meta.glob("../**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

describe("fenêtres natives du navigateur", () => {
  it("aucun alert(), confirm() ou prompt() dans l'application", () => {
    const natifs = Object.entries(sources).filter(([f]) => !/\.test\.tsx?$/.test(f))
      .filter(([, s]) => /\b(?:window|globalThis)\.(?:alert|confirm|prompt)\s*\(|(?<![\w.])(?:alert|prompt)\s*\(/.test(s)).map(([f]) => f);
    expect(Object.keys(sources).length).toBeGreaterThan(20);
    expect(natifs).toEqual([]);
  });
});
