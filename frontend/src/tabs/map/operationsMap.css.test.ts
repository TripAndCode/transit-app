// @vitest-environment node
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, it, expect } from "vitest";
import { decl, ruleBody } from "../../test/cssRules";

const css = readFileSync(resolve(__dirname, "./operationsMap.css"), "utf-8");

describe("operationsMap.css floating chrome", () => {
  it("the playback rail joins the shared floating-chrome glass instead of carrying its own drifted copy", () => {
    const shared = ruleBody(css, ".map-chrome,\n.ops-dock,\n.ops-map-ref,\n.ops-map-fit,\n.ops-playback {");
    expect(decl(shared, "background")).toBe("var(--glass)");
    expect(decl(shared, "border")).toContain("var(--glass-line)");
  });
});

describe("operationsMap.css phone layout (BP.sm)", () => {
  it("desktop legend already wraps whole chips to a new row", () => {
    const legend = ruleBody(css, ".ops-map-ref__legend {");
    expect(decl(legend, "flex-wrap")).toBe("wrap");
  });

  it("keeps a legend item whole instead of breaking it mid-word, and leaves the legend's own wrap alone", () => {
    const phoneShell = ruleBody(css, "/* BP.sm phone shell");
    const chip = ruleBody(phoneShell, ".ops-map-ref__legend .legend-chip {");
    expect(decl(chip, "white-space")).toBe("nowrap");
    expect(phoneShell).not.toMatch(/\.ops-map-ref__legend\s*\{[^}]*flex-wrap:\s*nowrap/);
  });
});
