// @vitest-environment node
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, it, expect } from "vitest";
import { ruleBody, decl } from "../../test/cssRules";
const css = readFileSync(resolve(process.cwd(), "src/components/analysis/dwellBars.css"), "utf8");
describe("dwellBars.css", () => {
  it("the two segments take the fixed-order series pair, never the delay ramp or the accent", () => {
    expect(decl(ruleBody(css, "\n.dwell-bar__seg--dwell {"), "background")).toBe("var(--series-1)");
    expect(decl(ruleBody(css, "\n.dwell-bar__seg--run {"), "background")).toBe("var(--series-2)");
    expect(css).not.toMatch(/var\(--(d[0-4]|accent)\)/);
  });
  it("the segments sit 2px apart on the surface colour", () => {
    const bar = ruleBody(css, "\n.dwell-bar {");
    expect(decl(bar, "gap")).toBe("2px");
    expect(decl(bar, "background")).toBe("var(--bg-surface)");
  });
  it("no text takes a series colour", () => {
    expect(css).not.toMatch(/(^|[^-])color:\s*var\(--series/m);
  });
  it("on a narrow screen the plot takes the second line", () => {
    const narrow = ruleBody(css, "@media (max-width: 640px) {");
    expect(decl(ruleBody(narrow, ".dwell-row__plot {"), "grid-row")).toBe("2");
  });
});
