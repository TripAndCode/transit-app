// @vitest-environment node
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, it, expect } from "vitest";
import { ruleBody, decl } from "../../test/cssRules";
const css = readFileSync(resolve(process.cwd(), "src/components/charts/compareBars.css"), "utf8");
describe("compareBars.css", () => {
  it("the two marks take the fixed-order series pair, never the delay ramp or the accent", () => {
    expect(decl(ruleBody(css, "\n.compare-dumbbell__mark--weekday {"), "background")).toBe("var(--series-1)");
    expect(decl(ruleBody(css, "\n.compare-dumbbell__mark--weekend {"), "background")).toBe("var(--series-2)");
    expect(css).not.toMatch(/var\(--(d[0-4]|accent)\)/);
  });
  it("marks are at least 8px, ringed 2px in the surface colour, on a 2px line", () => {
    const mark = ruleBody(css, ".compare-dumbbell__mark {");
    expect(parseInt(decl(mark, "width")!, 10)).toBeGreaterThanOrEqual(8);
    expect(decl(mark, "box-shadow")).toBe("0 0 0 2px var(--bg-surface)");
    expect(decl(ruleBody(css, ".compare-dumbbell__line {"), "height")).toBe("2px");
  });
  it("the legend reads at body size", () => {
    expect(decl(ruleBody(css, ".compare-bars__legend {"), "font-size")).toBe("var(--text-base)");
  });
  it("on a narrow screen the plot takes the second line", () => {
    const narrow = ruleBody(css, "@media (max-width: 640px) {");
    expect(decl(ruleBody(narrow, ".compare-row__plot {"), "grid-row")).toBe("2");
  });
});
