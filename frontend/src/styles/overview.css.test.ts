import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { ruleBody, decl } from "../test/cssRules";

const css = readFileSync(resolve(__dirname, "./overview.css"), "utf-8");
const uiCss = readFileSync(resolve(__dirname, "../components/ui/ui.css"), "utf-8");

/** Body of the rule whose whole selector is `selector`, not a group that
 *  lists it or a longer selector ending in it. */
function ownRule(selector: string): string {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const at = css.search(new RegExp(`(?:^|[}/])\\s*${escaped}\\s*\\{`));
  if (at === -1) throw new Error(`no rule of its own: ${selector}`);
  return ruleBody(css.slice(at), selector);
}

describe("overview.css page width", () => {
  it(".ov-page fills its parent, so a long headline cannot widen it past a phone screen", () => {
    const body = css.match(/\.ov-page\s*\{([^}]*)\}/)?.[1] ?? "";
    expect(body).toMatch(/(^|;|\s)width:\s*100%/);
  });
});

describe("overview.css hover affordances change colour or opacity only", () => {
  it("the pareto track does not grow on hover", () => {
    expect(css).not.toMatch(/\.ov-pareto-row:hover \.ov-pareto-track\s*\{[^}]*height/);
    expect(decl(ruleBody(css, ".ov-pareto-fill"), "transition") ?? "").not.toMatch(/height/);
  });

  it("the pareto fill is one neutral tone at every rank, as a share of delay is not a delay", () => {
    const fill = ruleBody(css, ".ov-pareto-fill {");
    expect(decl(fill, "background")).toBe("color-mix(in srgb, var(--trend-neutral) 50%, transparent)");
    expect(fill).not.toMatch(/--rank-opacity|--trend-bad/);
    expect(css).not.toMatch(/\.ov-pareto-row:hover \.ov-pareto-fill/);
    expect(decl(ruleBody(css, ".ov-pareto-row:hover {"), "background")).toBe("var(--hover-tint)");
  });

  it("a clickable card's own hover changes only colour; its lift is composed in from the shared .lift primitive", () => {
    const base = ruleBody(css, ".ov-card.ov-clickable {");
    expect(decl(base, "transition")).toContain("var(--lift-transition)");
    const hover = ruleBody(css, ".ov-card.ov-clickable:hover {");
    expect(hover).not.toMatch(/transform|box-shadow/);
    expect(hover).toMatch(/background/);
    const uiHover = uiCss.match(/\.ui-card--clickable:hover\s*\{([^}]*)\}/)?.[1] ?? "";
    expect(uiHover).not.toMatch(/transform|box-shadow/);
  });
});

describe("overview.css hero", () => {
  it("nothing is drawn behind the figure: the hero figure neither positions nor clips, and the sparkline is an in-flow block", () => {
    const figure = ruleBody(css, ".ov-hero-figure {");
    expect(decl(figure, "position")).toBeNull();
    expect(decl(figure, "overflow")).toBeNull();
    const spark = ruleBody(css, ".ov-hero-sparkline {");
    expect(decl(spark, "position")).toBeNull();
    expect(decl(spark, "display")).toBe("block");
  });
});

describe("overview.css tiers", () => {
  it("lays each tier out as a row of cards that wraps, so a narrow column stacks them in reading order", () => {
    const tiers = ruleBody(css, ".ov-hero,\n.ov-tier {");
    expect(decl(tiers, "display")).toBe("flex");
    expect(decl(tiers, "flex-wrap")).toBe("wrap");
    expect(css).not.toMatch(/\.ov-hero\s*\{[^}]*grid-template-columns/);
  });

  it("gives every card in the tiers the card surface, and none clips a focused control's ring", () => {
    const cards = ruleBody(css, ".ov-hero-figure,\n.ov-hero-trend,\n.ov-hero-facts > li,\n.ov-routes-anchor {");
    expect(decl(cards, "background")).toBe("var(--bg-surface)");
    expect(decl(cards, "box-shadow")).toBe("var(--el-1)");
    expect(cards).not.toMatch(/overflow/);
    expect(css).not.toMatch(/\.ov-hero-facts li \+ li/);
  });

  it("lets a tier's cards shrink below their content's width rather than overflow the row", () => {
    for (const sel of [".ov-hero-figure", ".ov-hero-trend", ".ov-hero-facts", ".ov-hero-facts > li", ".ov-routes-anchor", ".ov-tier > .reveal"]) {
      expect(decl(ownRule(sel), "min-width"), sel).toBe("0");
    }
  });

  it("stacks the two fact cards in one column of the row, splitting its height between them", () => {
    const facts = ownRule(".ov-hero-facts");
    expect(decl(facts, "flex-direction")).toBe("column");
    expect(decl(facts, "flex-wrap")).toBeNull();
    expect(decl(ownRule(".ov-hero-facts > li"), "flex")).toBe("1");
  });

  it("stretches a revealed card to its row's height, as its neighbours are", () => {
    expect(decl(ownRule(".ov-tier > .reveal"), "display")).toBe("flex");
    expect(decl(ownRule(".ov-tier > .reveal > .ov-card"), "flex")).toBe("1");
    expect(css).not.toMatch(/ov-tier--top/);
  });
});

describe("overview.css hero facts", () => {

  it("wraps the reference line around its unbroken chip", () => {
    expect(decl(ruleBody(css, ".ov-hero-reference {"), "flex-wrap")).toBe("wrap");
    expect(decl(ruleBody(css, ".ov-hero-reference-chip {"), "white-space")).toBe("nowrap");
  });

  it("the reference chip takes its tone from the shared judgement classes, not a delay colour", () => {
    const chip = ruleBody(css, ".ov-hero-reference-chip {");
    expect(decl(chip, "color")).toBeNull();
    expect(decl(chip, "background")).toBeNull();
    expect(chip).not.toMatch(/--delay-|--trend-bad|--danger|red/);
  });

  it("prints every fact value in ink, the late-routes count included", () => {
    expect(css).not.toMatch(/\.ov-hero-fact--attn/);
    expect(decl(ruleBody(css, ".ov-hero-fact-value {"), "color")).toBe("var(--text-primary)");
    // The unit beside the count keeps its own neutral tone.
    expect(decl(ruleBody(css, ".ov-hero-fact-unit {"), "color")).toBe("var(--text-tertiary)");
  });

  it("stacks a fact's label over its value at every width, the chevron spanning both", () => {
    expect(decl(ownRule(".ov-hero-fact"), "grid-template-columns")).toBe("minmax(0, 1fr) 14px");
    expect(decl(ownRule(".ov-hero-fact-label"), "grid-row")).toBe("1");
    expect(decl(ownRule(".ov-hero-fact-value"), "grid-row")).toBe("2");
    const go = ownRule(".ov-hero-fact-go");
    expect(decl(go, "grid-row")).toBe("1 / span 2");
    expect(decl(go, "align-self")).toBe("center");
  });
});

describe("overview.css route lists line their names up on one column", () => {
  const phone = ruleBody(css.slice(css.indexOf("/* ---------- Mobile ---------- */")), "@media (max-width: 640px) {");

  it("gives the plate a track as wide as its widest plate, passed down to each label", () => {
    const listBody = ruleBody(css, ".ov-pareto-list {");
    expect(decl(listBody, "display")).toBe("grid");
    expect(decl(listBody, "grid-template-columns")).toMatch(/^\[plate\] auto \[name\] minmax\(/);
    // The plate's own margin spaces it, so a list without plates starts its
    // names flush rather than after an empty gap.
    expect(decl(listBody, "column-gap")).toBe("0");
    const rowBody = ruleBody(css, ".ov-pareto-row {");
    expect(decl(rowBody, "grid-column")).toBe("1 / -1");
    expect(decl(rowBody, "grid-template-columns")).toBe("subgrid");
    const cellBody = ruleBody(css, ".ov-pareto-label {");
    expect(decl(cellBody, "grid-column")).toBe("plate / bar");
    expect(decl(cellBody, "grid-template-columns")).toBe("subgrid");
  });

  it("on a phone, gives a concentration route's name the row's whole width, its bar and share beneath it", () => {
    expect(decl(ruleBody(phone, ".ov-pareto-list {"), "grid-template-columns")).toBe("[plate] auto [name] minmax(0, 1fr) [pct] auto");
    expect(decl(ruleBody(phone, ".ov-pareto-label {"), "grid-column")).toBe("plate / -1");
    const track = ruleBody(phone, ".ov-pareto-track {");
    expect(decl(track, "grid-column")).toBe("name / pct");
    expect(decl(track, "grid-row")).toBe("2");
    expect(decl(ruleBody(phone, ".ov-pareto-pct {"), "grid-row")).toBe("2");
  });
});

describe("overview.css phone layout (BP.sm)", () => {
  const heroPhone = ruleBody(
    css.slice(css.indexOf("Kept after the hero's base rules")),
    "@media (max-width: 640px) {",
  );

  it("shrinks the page title under the page's own wrapper, not the shared header class six tabs share", () => {
    expect(decl(ruleBody(css, ".ov-page-head .ui-page-header__title {"), "font-size")).toBe("var(--text-xl)");
  });

  it("keeps the fact cards' stacked layout to the base rules, with no phone override of it", () => {
    expect(heroPhone).not.toMatch(/\.ov-hero-fact\s*\{/);
  });
});

describe("overview.css route lists without subgrid", () => {
  // The build's browser floor (Vite's default target) predates subgrid in
  // Chromium, where the row would otherwise collapse to one stacked column.
  const fallback = ruleBody(css, "@supports not (grid-template-columns: subgrid) {");

  it("gives each row back its own columns, reading across as before", () => {
    expect(decl(ruleBody(fallback, ".ov-pareto-row {"), "grid-template-columns")).toBe("minmax(160px, 1.2fr) 2.5fr 56px");
    // The list's named lines do not reach a row that is not a subgrid.
    expect(decl(ruleBody(fallback, ".ov-pareto-label {"), "grid-column")).toBe("auto");
    expect(decl(ruleBody(fallback, ".ov-pareto-label {"), "display")).toBe("block");
  });

  it("keeps a phone's name on its own line, the bar and share beneath it", () => {
    const phone = ruleBody(fallback, "@media (max-width: 640px) {");
    expect(decl(ruleBody(phone, ".ov-pareto-row {"), "grid-template-columns")).toBe("minmax(0, 1fr) auto");
    expect(decl(ruleBody(phone, ".ov-pareto-label {"), "grid-column")).toBe("1 / -1");
    expect(decl(ruleBody(phone, ".ov-pareto-track {"), "grid-column")).toBe("1");
    expect(decl(ruleBody(phone, ".ov-pareto-pct {"), "grid-column")).toBe("2");
  });

  it("comes after the phone rules it overrides", () => {
    expect(css.indexOf("@supports not (grid-template-columns: subgrid) {")).toBeGreaterThan(
      css.indexOf("/* ---------- Mobile ---------- */"),
    );
  });
});

