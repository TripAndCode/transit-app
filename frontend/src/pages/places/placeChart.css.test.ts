// @vitest-environment node
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, it, expect } from "vitest";
import { ruleBody, decl } from "../../test/cssRules";
const css = readFileSync(resolve(process.cwd(), "src/pages/places/placeChart.css"), "utf8");
describe("placeChart.css", () => {
  it("bars are at most 24px thick, a stack is split by a 2px surface gap, and only its top is rounded", () => {
    expect(decl(ruleBody(css, ".place-chart__bar {"), "max-width")).toBe("24px");
    expect(decl(ruleBody(css, ".place-chart__bar {"), "gap")).toBe("2px");
    expect(decl(ruleBody(css, ".place-chart__seg:last-child {"), "border-radius")).toBe("4px 4px 0 0");
  });
  it("operators take the fixed-order series slots, a lone operator and the folded series a neutral fill", () => {
    expect(decl(ruleBody(css, ".place-seg--1 {"), "background")).toBe("var(--series-1)");
    expect(decl(ruleBody(css, ".place-seg--2 {"), "background")).toBe("var(--series-2)");
    expect(decl(ruleBody(css, ".place-seg--3 {"), "background")).toBe("var(--series-3)");
    expect(decl(ruleBody(css, ".place-seg--single {"), "background")).toBe("var(--text-tertiary)");
    expect(decl(ruleBody(css, ".place-seg--0 {"), "background")).toBe("var(--text-tertiary)");
    expect(css).not.toMatch(/var\(--(d[0-4]|accent)\)/);
  });
});
