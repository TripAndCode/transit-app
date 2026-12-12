// @vitest-environment node
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, it, expect } from "vitest";
import { decl, ruleBody } from "../test/cssRules";

const css = readFileSync(resolve(__dirname, "./focusedAnalysis.css"), "utf-8");
const globalCss = readFileSync(resolve(__dirname, "./global.css"), "utf-8");

describe("focusedAnalysis.css Marey scrubber", () => {
  it("hover keeps the quick tier; only a set scrub slows trips to the panel tier", () => {
    expect(decl(ruleBody(css, ".marey-trip {"), "transition")).toBe("opacity var(--dur-1) var(--ease-out)");
    expect(decl(ruleBody(css, ".marey--scrubbing .marey-trip {"), "transition")).toBe("opacity var(--dur-2) var(--ease-out)");
  });
  it("a ribbon marker travels by transform, never by its geometry", () => {
    expect(decl(ruleBody(css, ".stop-ribbon__pos {"), "transition")).toBe("transform var(--dur-2) var(--ease-out)");
  });

  it("draws the rail's track, which the shared scrubber chrome leaves to its caller", () => {
    for (const track of [".marey-scrub .scrub-input::-webkit-slider-runnable-track {", ".marey-scrub .scrub-input::-moz-range-track {"]) {
      expect(decl(ruleBody(css, track), "background")).toBe("var(--border-soft)");
    }
  });
});

describe("focusedAnalysis.css header actions", () => {
  // This file loads after global.css and its fallback outranks the Export
  // menu's own item rules, so it may style only the header's own controls:
  // reaching a row inside the menu would box it and un-grey an inert item.
  it("styles only the header's own plain buttons and links, never one inside a menu", () => {
    const selectors = [...css.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{/g)]
      .flatMap((m) => m[1].split(","))
      .map((s) => s.trim())
      .filter((s) => s.startsWith(".focus-actions") && /\b(button|a)\b/.test(s));
    expect(selectors.length).toBeGreaterThan(0);
    for (const s of selectors) expect(s).toMatch(/^\.focus-actions > (button|a)\b/);
  });
});

describe("focusedAnalysis.css chart floor", () => {
  it("lets the stacked layout shrink below the chart's floor, so only the chart scrolls sideways", () => {
    const narrow = ruleBody(css, "@media (max-width: 900px) {");
    expect(decl(ruleBody(narrow, ".focus-split {"), "grid-template-columns")).toBe("minmax(0, 1fr)");
  });
  it("drops the chart's floor in print, where a scroll box would clip it", () => {
    // global.css loads before the lazily loaded focusedAnalysis.css, so the
    // print rule needs the higher specificity (svg.focus-chart) to win.
    const print = ruleBody(globalCss, "@media print {");
    expect(decl(ruleBody(print, "svg.focus-chart {"), "min-width")).toBe("0");
  });
});

describe("focusedAnalysis.css route summary", () => {
  it("lays the summary figures two to a row on a narrow screen, where fitting by width would stack them", () => {
    const narrow = [...css.matchAll(/@media \(max-width: 760px\) \{/g)].map((m) => ruleBody(css.slice(m.index), m[0]));
    const columns = narrow
      .filter((block) => block.includes(".route-summary__figures {"))
      .map((block) => decl(ruleBody(block, ".route-summary__figures {"), "grid-template-columns"));
    expect(columns).toEqual(["repeat(2, minmax(0, 1fr))"]);
  });
});
