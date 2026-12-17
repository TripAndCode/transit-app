import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, it, expect } from "vitest";

const css = readFileSync(resolve(__dirname, "./LandingPage.css"), "utf-8").replace(/\/\*[\s\S]*?\*\//g, "");

describe("LandingPage.css", () => {
  it("moves nothing: every figure on the page is a still reading", () => {
    expect(css).not.toMatch(/@keyframes/);
    expect(css).not.toMatch(/\banimation(-[a-z-]+)?\s*:/);
  });

  it("paints with tokens only, never a literal colour", () => {
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(css).not.toMatch(/\brgba?\(/);
    expect(css).not.toMatch(/\bhsla?\(/);
  });

  it("paints no tier on the delay ramp: the page grades nothing", () => {
    expect(css).not.toMatch(/var\(--d[0-4]\)/);
    expect(css).not.toMatch(/var\(--delay-/);
  });
});
