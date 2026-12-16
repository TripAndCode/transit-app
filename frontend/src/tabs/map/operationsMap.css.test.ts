// @vitest-environment node
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, it, expect } from "vitest";
import { decl, ruleBody } from "../../test/cssRules";

const css = readFileSync(resolve(__dirname, "./operationsMap.css"), "utf-8");

describe("operationsMap.css floating chrome", () => {
  it("the playback rail joins the shared floating-chrome glass instead of carrying its own drifted copy", () => {
    const shared = ruleBody(css, ".map-chrome,\n.ops-playback {");
    expect(decl(shared, "background")).toBe("var(--glass)");
    expect(decl(shared, "border")).toContain("var(--glass-line)");
  });
});

describe("operationsMap.css map and bar", () => {
  it("stacks the stage over the bar, so the bar takes height from the map instead of covering it", () => {
    const map = ruleBody(css, ".ops-map {");
    expect(decl(map, "display")).toBe("flex");
    expect(decl(map, "flex-direction")).toBe("column");
    const stage = ruleBody(css, ".ops-map__stage {");
    expect(decl(stage, "flex")).toBe("1 1 auto");
    expect(decl(stage, "min-height")).toBe("0");
    // The stage, not the whole map, is what the canvas and its overlays fill.
    expect(decl(stage, "position")).toBe("relative");
  });

  it("keeps the style control in the bar's flow and opens its panel upward over the map", () => {
    const control = ruleBody(css, ".ops-style-control {");
    expect(decl(control, "position")).toBe("relative");
    const panel = ruleBody(css, ".ops-style-control__panel {");
    expect(decl(panel, "position")).toBe("absolute");
    expect(decl(panel, "bottom")).toBe("calc(100% + 8px)");
    // Anchored to a button-sized box, shrink-to-fit would take the button's
    // width as the room available and wrap every label to its narrowest.
    expect(decl(panel, "width")).toBe("max-content");
    // The map's width, not the viewport's, is the room the panel has.
    expect(decl(panel, "max-width")).toBe("calc(100cqi - 24px)");
  });
});

describe("operationsMap.css phone layout (BP.sm)", () => {
  it("ends the map at the sheet's resting top, so the bar is not under the sheet", () => {
    const phoneShell = ruleBody(css, "/* BP.sm phone shell");
    const map = ruleBody(phoneShell, ".focused-overview .ops-map {");
    expect(decl(map, "padding-bottom")).toMatch(/^\d+vh$/);
  });
});
