import { readFileSync, readdirSync } from "node:fs";
import { relative, resolve } from "node:path";
import { describe, it, expect, afterEach } from "vitest";
import * as tokens from "./tokens";
import {
  DELAY_RAMP_STEPS,
  HEAVY_DELAY_MIN,
  accentColorResolved,
  contrastRatio,
  delayRampColorsResolved,
  delayRampResolved,
  delayRampStops,
  delayRampVar,
  delayStep,
  mutedColorResolved,
  readableInkOn,
  severeColorResolved,
  surfaceColorResolved,
} from "./tokens";
import { ruleBody, decl } from "../test/cssRules";

// `severeColorResolved()` returns a REAL parseable hex (getComputedStyle of
// --delay-severe, or the light-mode fallback under jsdom) for MapLibre call
// sites, which build plain-JS paint expressions that cannot consume var().
describe("severeColorResolved() (real hex for MapLibre)", () => {
  afterEach(() => {
    document.documentElement.style.removeProperty("--delay-severe");
    delete document.documentElement.dataset.theme;
  });

  it("falls back to the light-mode red when --delay-severe is unresolved (jsdom default)", () => {
    expect(severeColorResolved()).toBe("#A8391F");
  });

  it("reads --delay-severe when it is set (the dark-mode value in a real cascade)", () => {
    document.documentElement.style.setProperty("--delay-severe", "#F0837A");
    expect(severeColorResolved()).toBe("#F0837A");
  });
});

// Design-token contract (global.css)
//
// These tokens are a shared vocabulary other stylesheets and components name
// directly, so their presence and exact values are asserted against the
// stylesheet source rather than a computed cascade (jsdom applies no author
// CSS). Reading the file is the point: it is the single source of truth.
// `process.cwd()` is the `frontend/` package root under vitest.
// Comments are stripped before parsing: prose explaining a token routinely
// contains a `--token: value`-shaped phrase, and `decl()` would otherwise read
// the sentence instead of the declaration.
const globalCss = readFileSync(resolve(process.cwd(), "src/styles/global.css"), "utf8")
  .replace(/\/\*[\s\S]*?\*\//g, "");

const rootBlock = ruleBody(globalCss, ":root {");
const darkBlock = ruleBody(globalCss, ':root[data-theme="dark"] {');
const reduceBlock = ruleBody(globalCss, "@media (prefers-reduced-motion: reduce)");
const bodyBlock = ruleBody(globalCss, "body {");

/** `decl()` through the real cascade: the dark block inherits whatever the
 *  bare :root declares for a name it doesn't override itself. Every colour
 *  semantic token's value is a `var(--p-...)` reference, not a literal, so a
 *  test that needs the actual colour has to resolve it the way a browser
 *  would rather than read the declaration text directly. */
function cascadedDecl(block: string, prop: string): string | null {
  return decl(block, prop) ?? (block === darkBlock ? decl(rootBlock, prop) : null);
}

/** Resolve every `var(--x)` (or `var(--x, <fallback>)`) reference inside
 *  `raw` down to literal text, via `lookup`. The same recursive replace
 *  serves a whole-declaration value (e.g. `"var(--accent)"`) and a composite
 *  one with several references inside it (e.g. `--el-3`'s comma-separated
 *  shadow layers, each carrying its own colour) -- both are just strings
 *  with zero or more `var()` references. Throws on a cyclic reference, and
 *  on a reference with neither a declaration nor a fallback, rather than
 *  passing the literal `"var(...)"` text through: a caller that parses the
 *  result as a colour (`rgb()`, a hex regex) would otherwise mis-parse that
 *  text as if it were a real value. */
function resolveValue(raw: string, lookup: (name: string) => string | null, seen: Set<string>): string {
  const resolved = raw.replace(
    /var\((--[a-zA-Z0-9-]+)(?:\s*,\s*((?:[^()]|\([^()]*\))*))?\)/g,
    (_match, name: string, fallback?: string) => {
      if (seen.has(name)) throw new Error(`cyclic var() reference starting at ${name}`);
      const nextSeen = new Set(seen).add(name);
      const declared = lookup(name);
      if (declared !== null) return resolveValue(declared, lookup, nextSeen);
      if (fallback !== undefined) return resolveValue(fallback.trim(), lookup, nextSeen);
      throw new Error(`var(${name}) has no declaration and no fallback`);
    },
  );
  if (resolved.includes("var(")) throw new Error(`unresolved var() left in: ${resolved}`);
  return resolved;
}

/** `resolveValue()` over `prop`'s own declaration in `block`, through the
 *  same cascade `cascadedDecl` uses. Returns null when `prop` itself has no
 *  declaration at all -- distinct from a declared value whose reference
 *  chain is broken, which throws -- so callers can tell "not declared" from
 *  "declared but dangling". */
function resolveDecl(block: string, prop: string): string | null {
  const raw = cascadedDecl(block, prop);
  if (raw === null) return null;
  return resolveValue(raw, (name) => cascadedDecl(block, name), new Set([prop]));
}


/** Builds a synthetic `var(--x)` / `var(--x, <fallback>)` string for the
 *  resolveValue() tests below, from parts rather than one literal. Built up
 *  this way, this fixture text never contains the literal substring
 *  "var(--" that scripts/check-css-tokens.mjs scans this file's own source
 *  for, so these made-up, undefined property names don't get flagged as a
 *  real, unresolved design-token reference. */
function cssVar(name: string, fallback?: string): string {
  return ["var(", name, fallback !== undefined ? `, ${fallback}` : "", ")"].join("");
}

// resolveValue()'s own correctness, over hand-written lookups rather than
// the real stylesheet: this is the guard every test below leans on to turn a
// dangling var() into a thrown error instead of a silently mis-parsed value.
describe("resolveValue()", () => {
  it("resolves a direct reference through a lookup", () => {
    expect(resolveValue(cssVar("--a"), (n) => (n === "--a" ? "#fff" : null), new Set())).toBe("#fff");
  });

  it("falls back when the lookup has no declaration for the name", () => {
    expect(resolveValue(cssVar("--missing", "#000"), () => null, new Set())).toBe("#000");
  });

  it("throws on a var() with neither a declaration nor a fallback", () => {
    expect(() => resolveValue(cssVar("--missing"), () => null, new Set())).toThrow(/--missing/);
  });

  it("throws on a cyclic reference instead of looping forever", () => {
    const lookup = (n: string): string | null => (n === "--a" ? cssVar("--b") : n === "--b" ? cssVar("--a") : null);
    expect(() => resolveValue(cssVar("--a"), lookup, new Set())).toThrow(/cyclic/);
  });

  it("does not treat two sibling references to the same name as a cycle", () => {
    // A value like --el-3's can reference the same primitive twice as
    // independent siblings (e.g. two shadow layers sharing a colour); only a
    // reference nested inside its own expansion is a real cycle.
    const lookup = (n: string): string | null => (n === "--a" ? "#111" : null);
    expect(resolveValue(`${cssVar("--a")} ${cssVar("--a")}`, lookup, new Set())).toBe("#111 #111");
  });
});

const overviewCss = readFileSync(resolve(process.cwd(), "src/styles/overview.css"), "utf8").replace(
  /\/\*[\s\S]*?\*\//g,
  "",
);
const ovPageBlock = ruleBody(overviewCss, ".ov-page {");
const ovKpiValueBlock = ruleBody(overviewCss, ".ov-kpi-value {");

const indexHtml = readFileSync(resolve(process.cwd(), "index.html"), "utf8");

const srcDir = resolve(process.cwd(), "src");

function walk(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = resolve(dir, entry.name);
    if (entry.isDirectory()) return walk(full);
    if (!/\.(tsx?|css)$/.test(entry.name)) return [];
    return [full];
  });
}

describe("motion tokens", () => {
  it.each([
    ["--dur-1", "150ms"],
    ["--dur-2", "240ms"],
    ["--dur-3", "600ms"],
    ["--dur-4", "1200ms"],
    ["--ease-out", "cubic-bezier(.22, 1, .36, 1)"],
    ["--ease-in-out", "cubic-bezier(.65, 0, .35, 1)"],
  ])("%s is defined on the bare :root as %s", (prop, value) => {
    expect(decl(rootBlock, prop)).toBe(value);
  });

  it("--transition is composed from the motion tokens, not a literal", () => {
    expect(decl(rootBlock, "--transition")).toBe("var(--dur-1) var(--ease-out)");
  });
});

describe("elevation tokens", () => {
  it.each(["--el-1", "--el-2", "--el-3"])("%s is defined in both themes", (prop) => {
    expect(decl(rootBlock, prop)).toBeTruthy();
    expect(decl(darkBlock, prop)).toBeTruthy();
  });

  it("the dark elevations are the hairline/inset treatment, not the light drop shadows", () => {
    for (const prop of ["--el-1", "--el-2", "--el-3"]) {
      const dark = decl(darkBlock, prop)!;
      expect(dark).toContain("inset");
      expect(dark).not.toBe(decl(rootBlock, prop));
    }
    expect(resolveDecl(darkBlock, "--el-3")).toMatch(/rgba\(0, ?0, ?0, ?0?\.[5-9]\d*\)/);
  });

  /** Top-level `,`-separated shadow layers of a box-shadow value, ignoring
   *  commas nested inside a `var()`/`color-mix()` call. */
  function shadowLayers(value: string): string[] {
    const layers: string[] = [];
    let depth = 0;
    let current = "";
    for (const ch of value) {
      if (ch === "(") depth++;
      else if (ch === ")") depth--;
      if (ch === "," && depth === 0) {
        layers.push(current.trim());
        current = "";
      } else {
        current += ch;
      }
    }
    if (current.trim()) layers.push(current.trim());
    return layers;
  }

  /** Each layer's inset-ness, in position order -- the shape a box-shadow
   *  transition has to share between its `from` and `to` values to
   *  interpolate at all; a mismatched layer count or a layer that flips
   *  from outer to inset (or back) makes the browser snap instead of ease. */
  function shadowShape(value: string): boolean[] {
    return shadowLayers(value).map((layer) => /^inset\b/.test(layer));
  }

  it("--el-1 and --el-2 share shadow-layer shape in both themes, so .lift's transition can interpolate", () => {
    for (const block of [rootBlock, darkBlock]) {
      expect(shadowShape(decl(block, "--el-1")!)).toEqual(shadowShape(decl(block, "--el-2")!));
    }
  });
});

/** Alpha channel of an `rgba(r, g, b, a)` string, as a number. */
function rgbaAlpha(value: string): number {
  const m = /rgba\([^,]+,[^,]+,[^,]+,\s*([\d.]+)\s*\)/.exec(value);
  if (!m) throw new Error(`not an rgba() string: ${value}`);
  return Number(m[1]);
}

// One wash behind every overlay. A scrim is a theme decision, not a
// per-overlay one: two overlays that pick their own literal drift apart the
// moment either theme is retuned, and the dark theme needs a deeper wash
// than the light one to separate the panel from the page at all.
describe("scrim token", () => {
  it("is defined on the bare :root as a translucent wash", () => {
    const alpha = rgbaAlpha(resolveDecl(rootBlock, "--scrim")!);
    expect(alpha).toBeGreaterThan(0);
    expect(alpha).toBeLessThan(1);
  });

  it("deepens under the dark theme, where the light wash would not separate the panel", () => {
    // Dark declares its own override rather than merely resolving the
    // light value through the cascade fallback.
    expect(decl(darkBlock, "--scrim")).not.toBeNull();
    expect(rgbaAlpha(resolveDecl(darkBlock, "--scrim")!)).toBeGreaterThan(rgbaAlpha(resolveDecl(rootBlock, "--scrim")!));
  });

  it("is what the shared overlay paints, so no overlay carries its own literal", () => {
    const overlayBase = readFileSync(resolve(process.cwd(), "src/components/ui/OverlayBase.tsx"), "utf8");
    expect(overlayBase).toContain("var(--scrim)");
    for (const file of ["src/components/Modal.tsx", "src/components/Sidebar.tsx", "src/components/commandPalette.css"]) {
      expect(
        readFileSync(resolve(process.cwd(), file), "utf8"),
        `${file} still hardcodes a scrim colour`,
      ).not.toMatch(/background:\s*rgba\(/);
    }
  });

  it("leaves no dead backdrop rule behind in overview.css", () => {
    expect(overviewCss).not.toContain("ov-modal-backdrop");
  });
});

describe("type scale tokens", () => {
  it.each([
    ["--text-xs", "12px"],
    ["--text-sm", "13px"],
    ["--text-base", "15px"],
    ["--text-md", "17px"],
    ["--text-lg", "20px"],
    ["--text-xl", "26px"],
    ["--text-2xl", "34px"],
    ["--text-3xl", "46px"],
  ])("%s is %s", (prop, value) => {
    expect(decl(rootBlock, prop)).toBe(value);
  });
});

describe("radius tokens", () => {
  it.each([
    ["--radius", "8px"],
    ["--radius-lg", "12px"],
    ["--radius-xl", "16px"],
  ])("%s is %s", (prop, value) => {
    expect(decl(rootBlock, prop)).toBe(value);
  });
});

describe("Japanese body typography", () => {
  it("uses proportional (palt) spacing, strict line breaking, and safe wrapping", () => {
    expect(decl(bodyBlock, "font-feature-settings")).toBe('"palt" 1');
    expect(decl(bodyBlock, "line-break")).toBe("strict");
    expect(decl(bodyBlock, "overflow-wrap")).toBe("anywhere");
  });

  it("declares text-spacing-trim as a progressive enhancement", () => {
    expect(decl(bodyBlock, "text-spacing-trim")).toBe("space-first");
  });
});

describe(".num — the single place tabular figures are turned on", () => {
  it("applies tabular-nums in the numeral face", () => {
    const numBlock = ruleBody(globalCss, ".num {");
    expect(decl(numBlock, "font-variant-numeric")).toBe("tabular-nums");
    expect(decl(numBlock, "font-family")).toBe("var(--font-num)");
  });
});

describe("the type families", () => {
  it.each([
    ["--font-body", '"BIZ UDPGothic"'],
    ["--font-display", '"BIZ UDPGothic"'],
    ["--font-num", '"Inter Tight"'],
    ["--font-mono", '"IBM Plex Mono"'],
  ])("%s leads with %s", (prop, face) => {
    expect(decl(rootBlock, prop)?.startsWith(face)).toBe(true);
  });
});

describe("--font-display policy", () => {
  it("is documented as an identity-moments-only font next to its declaration", () => {
    const rawGlobalCss = readFileSync(resolve(process.cwd(), "src/styles/global.css"), "utf8");
    const idx = rawGlobalCss.indexOf("--font-display:");
    const preceding = rawGlobalCss.slice(Math.max(0, idx - 400), idx);
    expect(preceding).toMatch(/brand wordmark/);
    expect(preceding).toMatch(/welcome headline/i);
  });

  // A weight index.html does not request is synthesized by the browser, which
  // smears kanji strokes. Only an explicitly declared weight can be checked
  // statically; an inherited one is out of reach here.
  it("is only set at a weight index.html loads for BIZ UDPGothic", () => {
    const loaded = new Set(
      indexHtml.match(/<link href="[^"]*BIZ\+UDPGothic:wght@([\d;]+)[^"]*" rel="stylesheet">/)?.[1].split(";"),
    );
    const keywordWeights: Record<string, string> = { normal: "400", bold: "700" };
    const sites: { where: string; weight: string | null }[] = [];

    for (const file of walk(srcDir)) {
      if (/\.test\.tsx?$/.test(file)) continue;
      const rel = relative(srcDir, file);
      const raw = readFileSync(file, "utf8");
      const text = file.endsWith(".css") ? raw.replace(/\/\*[\s\S]*?\*\//g, "") : raw;

      for (const [, selector, body] of text.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
        if (decl(body, "font-family")?.includes("var(--font-display)")) {
          sites.push({ where: `${rel}: ${selector.trim().replace(/\s+/g, " ")}`, weight: decl(body, "font-weight") });
        }
      }

      for (const m of text.matchAll(/fontFamily:\s*["']var\(--font-display\)["']/g)) {
        const start = text.lastIndexOf("{", m.index);
        const end = text.indexOf("}", m.index);
        const weight = text.slice(start, end).match(/fontWeight:\s*["']?([\w-]+)/)?.[1] ?? null;
        sites.push({ where: `${rel}:${text.slice(0, m.index).split("\n").length}`, weight });
      }
    }

    expect(loaded.size).toBeGreaterThan(0);
    expect(sites.length).toBeGreaterThan(0);
    const offenders = sites
      .filter(({ weight }) => weight !== null && !loaded.has(keywordWeights[weight] ?? weight))
      .map(({ where, weight }) => `${where} (${weight})`);
    expect(offenders).toEqual([]);
  });
});

describe("period overview uses shared typography, not a page-local override", () => {
  it("does not override font-family — inherits --font-body like every other tab", () => {
    expect(decl(ovPageBlock, "font-family")).toBeNull();
  });

  it("does not blanket the whole page in tabular figures", () => {
    expect(decl(ovPageBlock, "font-feature-settings")).toBeNull();
  });
});

describe("hero KPI value takes its figures from .num, not a rule of its own", () => {
  it("declares no font-variant-numeric of its own on the hero number", () => {
    expect(decl(ovKpiValueBlock, "font-variant-numeric")).toBeNull();
  });
});

describe("index.html font loading", () => {
  it("preloads the Google Fonts stylesheet", () => {
    expect(indexHtml).toMatch(
      /<link rel="preload" as="style" href="https:\/\/fonts\.googleapis\.com\/css2\?family=BIZ\+UDPGothic[^"]*">/,
    );
  });

  it("keeps the gstatic preconnect", () => {
    expect(indexHtml).toMatch(/<link rel="preconnect" href="https:\/\/fonts\.gstatic\.com" crossorigin>/);
  });

  it("requests only the font weights the type scale uses", () => {
    expect(indexHtml).toMatch(/BIZ\+UDPGothic:wght@400;700/);
    expect(indexHtml).toMatch(/Inter\+Tight:wght@500;600;700/);
    expect(indexHtml).toMatch(/IBM\+Plex\+Mono:wght@400;500/);
    expect(indexHtml).not.toMatch(/Noto\+S(ans|erif)\+JP/);
  });
});

describe("global reduced-motion regime", () => {
  it("collapses every duration token", () => {
    for (const prop of ["--dur-1", "--dur-2", "--dur-3", "--dur-4"]) {
      expect(decl(reduceBlock, prop)).toBe("0ms");
    }
    expect(decl(reduceBlock, "--transition")).toBe("0s");
  });

  it("neutralises animations and transitions app-wide", () => {
    expect(reduceBlock).toMatch(/\*,\s*\*::before,\s*\*::after/);
    expect(decl(reduceBlock, "animation-duration")).toBe(".01ms !important");
    expect(decl(reduceBlock, "animation-iteration-count")).toBe("1 !important");
    expect(decl(reduceBlock, "transition-duration")).toBe(".01ms !important");
  });
});

// Colour identity

/** Channel triple of a `#rrggbb` token value. */
function rgb(hex: string): [number, number, number] {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/** Hue angle (0-360, HSL) of an `[r, g, b]` channel triple. */
function hueOf([r, g, b]: [number, number, number]): number {
  const [rn, gn, bn] = [r / 255, g / 255, b / 255];
  const max = Math.max(rn, gn, bn);
  const min = Math.min(rn, gn, bn);
  const d = max - min;
  if (d === 0) return 0;
  let h: number;
  if (max === rn) h = ((gn - bn) / d) % 6;
  else if (max === gn) h = (bn - rn) / d + 2;
  else h = (rn - gn) / d + 4;
  h *= 60;
  return h < 0 ? h + 360 : h;
}

describe("one accent identity", () => {
  it.each([
    [rootBlock, "--accent"],
    [rootBlock, "--accent-soft"],
    [darkBlock, "--accent"],
    [darkBlock, "--accent-soft"],
  ])("declares a defined, blue-dominant accent in %s", (block, prop) => {
    // Each theme must declare its OWN value, not merely resolve one through
    // the dark-falls-back-to-:root cascade -- otherwise deleting the dark
    // override would pass this test by silently testing the light one twice.
    if (block === darkBlock) expect(decl(darkBlock, prop), `${prop} has no dark-theme declaration`).not.toBeNull();
    const value = resolveDecl(block, prop);
    expect(value).toBeTruthy();
    const [r, g, b] = rgb(value!);
    expect(b).toBeGreaterThan(Math.max(r, g));
  });

  it("carries no scoped --accent override that would fork the identity", () => {
    // A `.app-shell { --accent: … }` (or any other scoped redefinition) means
    // the signed-in shell and the pre-auth pages render different accents.
    // The token is only allowed to be declared on the two theme roots.
    const accentDeclarations = [...globalCss.matchAll(/([^{}]*)\{[^{}]*--accent\s*:/g)]
      .map((m) => m[1].trim().split(/\s*\n\s*/).pop()!.trim());
    expect(accentDeclarations).toEqual([":root", ':root[data-theme="dark"]']);
  });

  it("keeps --brand a distinct, blue-leaning identity from --accent in both themes", () => {
    // --brand marks the operations route badge and the pre-auth wordmark --
    // never interaction/selection, which is --accent's job alone. A palette
    // retune that ever makes them equal collapses the two identities back
    // into one.
    for (const block of [rootBlock, darkBlock]) {
      const brand = resolveDecl(block, "--brand")!;
      const accent = resolveDecl(block, "--accent")!;
      expect(brand).not.toBe(accent);
      const [r, g, b] = rgb(brand);
      expect(b).toBeGreaterThan(Math.max(r, g));
    }
    expect(resolveDecl(rootBlock, "--on-brand")).toBeTruthy();
    expect(resolveDecl(darkBlock, "--on-brand")).toBeTruthy();
  });

  it("keeps --accent-strong in the accent's own hue family", () => {
    // --accent-strong is documented as a deepened --accent; if it stays in a
    // different hue family the app still reads as two brands.
    for (const block of [rootBlock, darkBlock]) {
      const [ar, ag, ab] = rgb(resolveDecl(block, "--accent")!);
      const [sr, sg, sb] = rgb(resolveDecl(block, "--accent-strong")!);
      // Blue dominates red and green, in the accent and its deepened
      // sibling alike.
      expect(ab).toBeGreaterThan(Math.max(ar, ag));
      expect(sb).toBeGreaterThan(Math.max(sr, sg));
    }
  });

  it("keeps --accent and --accent-strong readable at text weight", () => {
    for (const block of [rootBlock, darkBlock]) {
      for (const prop of ["--accent", "--accent-strong"]) {
        for (const surface of ["--bg-surface", "--bg-soft"]) {
          expect(contrastRatio(resolveDecl(block, prop)!, resolveDecl(block, surface)!)).toBeGreaterThanOrEqual(4.5);
        }
      }
    }
  });

  it("keeps --accent-strong readable as text directly on --accent-soft", () => {
    // Several "selected"/"active" controls that tint their background with
    // --accent-soft set their own text to --accent-strong -- the "readable
    // at text weight" test above only checks --accent-strong against
    // --bg-surface and --bg-soft, so this is the one place that pairing's
    // contrast against --accent-soft itself is checked.
    for (const block of [rootBlock, darkBlock]) {
      expect(
        contrastRatio(resolveDecl(block, "--accent-strong")!, resolveDecl(block, "--accent-soft")!),
      ).toBeGreaterThanOrEqual(4.5);
    }
  });
});

describe("the text levels clear AA on every surface and the selected state, in both themes", () => {
  it.each(
    ["--text-primary", "--text-secondary", "--text-tertiary"].flatMap((prop) =>
      ["--bg-surface", "--bg-soft", "--bg-page", "--accent-soft"].flatMap((surface) => [
        ["light", prop, surface],
        ["dark", prop, surface],
      ]),
    ),
  )("%s %s on %s", (theme, prop, surface) => {
    const block = theme === "light" ? rootBlock : darkBlock;
    expect(contrastRatio(resolveDecl(block, prop)!, resolveDecl(block, surface)!)).toBeGreaterThanOrEqual(4.5);
  });

  it("rank primary > secondary > tertiary by contrast on the surface, in both themes", () => {
    for (const block of [rootBlock, darkBlock]) {
      const surface = resolveDecl(block, "--bg-surface")!;
      const [primary, secondary, tertiary] = ["--text-primary", "--text-secondary", "--text-tertiary"].map((prop) =>
        contrastRatio(resolveDecl(block, prop)!, surface),
      );
      expect(primary).toBeGreaterThan(secondary);
      expect(secondary).toBeGreaterThan(tertiary);
    }
  });
});

describe("the delay ramp", () => {
  it("runs warm from calm (teal) toward severe (rust) -- hue never rises d0 to d4, and strictly falls from d1, in both themes", () => {
    // Magnitude, never alarm: the ramp has to read as one continuous warming
    // progression, not five unrelated colours a reskin could shuffle.
    for (const block of [rootBlock, darkBlock]) {
      const steps = ["--d0", "--d1", "--d2", "--d3", "--d4"];
      // Each theme declares its own ramp -- resolving through the cascade
      // fallback would let a deleted dark ramp pass by re-checking light's.
      if (block === darkBlock) {
        for (const prop of steps) expect(decl(darkBlock, prop), `${prop} has no dark-theme declaration`).not.toBeNull();
      }
      const hues = steps.map((prop) => hueOf(rgb(resolveDecl(block, prop)!)));
      // d0 and d1 are both the calm end (teal to green) and may share a hue.
      expect(hues[1], `hue(${steps[1]})`).toBeLessThanOrEqual(hues[0]);
      for (let i = 2; i < hues.length; i++) {
        expect(hues[i], `hue(${steps[i]})`).toBeLessThan(hues[i - 1]);
      }
    }
  });

  it("has a dark counterpart for every step, in both themes", () => {
    for (const prop of ["--d0", "--d1", "--d2", "--d3", "--d4"]) {
      expect(resolveDecl(rootBlock, prop), prop).toMatch(/^#[0-9A-Fa-f]{6}$/);
      // decl() first: this test's whole point is that the dark theme
      // declares its OWN value for each step, not that one resolves through
      // the cascade fallback to root's. resolveDecl() on that own
      // declaration then proves it isn't a dangling reference.
      expect(decl(darkBlock, prop), prop).not.toBeNull();
      expect(resolveDecl(darkBlock, prop), prop).toMatch(/^#[0-9A-Fa-f]{6}$/);
    }
  });
});

describe("the delay ramp's lightness", () => {
  // contrastRatio against black rises with relative luminance, so it orders
  // the steps the way a reader's eye does.
  const lum = (hex: string) => contrastRatio(hex, "#000000");
  const steps = ["--d0", "--d1", "--d2", "--d3", "--d4"];

  it("darkens step by step on the light surface", () => {
    const ls = steps.map((prop) => lum(resolveDecl(rootBlock, prop)!));
    for (let i = 1; i < ls.length; i++) expect(ls[i], steps[i]).toBeLessThan(ls[i - 1]);
  });

  it("lightens step by step on the dark surface", () => {
    const ls = steps.map((prop) => lum(resolveDecl(darkBlock, prop)!));
    for (let i = 1; i < ls.length; i++) expect(ls[i], steps[i]).toBeGreaterThan(ls[i - 1]);
  });

  it("ends on a deep warm tone, not a saturated alarm red, in both themes", () => {
    for (const block of [rootBlock, darkBlock]) {
      const [r, g, b] = rgb(resolveDecl(block, "--d4")!);
      expect(g).toBeGreaterThan(0x20);
      expect(b).toBeGreaterThan(0x18);
      expect(r - g).toBeLessThan(0x90);
    }
  });

  it("declares no flat no-data colour: a cell without observations takes the hatch", () => {
    expect(decl(rootBlock, "--none")).toBeNull();
    expect(decl(darkBlock, "--none")).toBeNull();
  });
});

describe("the resolved delay ramp (MapLibre and canvas)", () => {
  const steps = ["--d0", "--d1", "--d2", "--d3", "--d4"];
  afterEach(() => {
    for (const prop of steps) document.documentElement.style.removeProperty(prop);
  });

  it("falls back to the light theme's five steps when the tokens are unresolved (jsdom)", () => {
    // No build-time link joins tokens.ts and global.css; this keeps the
    // hand-mirrored fallbacks from drifting.
    expect(delayRampColorsResolved()).toEqual(steps.map((prop) => resolveDecl(rootBlock, prop)!.toUpperCase()));
  });

  it("reads the theme's steps when the cascade provides them", () => {
    const dark = steps.map((prop) => resolveDecl(darkBlock, prop)!);
    steps.forEach((prop, i) => document.documentElement.style.setProperty(prop, dark[i]));
    expect(delayRampColorsResolved()).toEqual(dark);
    expect(delayRampResolved(7)).toBe(dark[4]);
    expect(delayRampResolved(-1)).toBe(dark[0]);
  });

  it("builds a step expression's stops from the same cuts as every legend", () => {
    const [d0, d1, d2, d3, d4] = delayRampColorsResolved();
    expect(delayRampStops()).toEqual([d0, 1.5, d1, 2.5, d2, 3.5, d3, 5, d4]);
    expect(delayRampStops().filter((v) => typeof v === "number")).toEqual(DELAY_RAMP_STEPS.slice(0, -1).map((s) => s.below));
  });

  it("picks the same step for a minute value as the DOM ramp does", () => {
    for (const minutes of [-2, 0, 1.49, 1.5, 2.5, 3.49, 3.5, 4.99, 5, 30]) {
      expect(DELAY_RAMP_STEPS[delayStep(minutes)].color).toBe(delayRampVar(minutes));
      expect(delayRampResolved(minutes)).toBe(delayRampColorsResolved()[delayStep(minutes)]);
    }
  });
});

describe("mutedColorResolved()", () => {
  it("falls back to the light theme's --text-tertiary when it is unresolved (jsdom)", () => {
    expect(mutedColorResolved().toLowerCase()).toBe(resolveDecl(rootBlock, "--text-tertiary")!.toLowerCase());
  });
});

describe("one list of delay cuts", () => {
  const numbersIn = (value: unknown): number[] =>
    typeof value === "number"
      ? [value]
      : Array.isArray(value)
        ? value.flatMap(numbersIn)
        : value !== null && typeof value === "object"
          ? Object.values(value).flatMap(numbersIn)
          : [];
  const cuts = DELAY_RAMP_STEPS.map((step) => step.below);

  it("is DELAY_RAMP_STEPS: tokens.ts exports no other list of numbers, and any lone threshold is one of its cuts", () => {
    expect(cuts).toEqual([1.5, 2.5, 3.5, 5, Infinity]);
    for (const [name, value] of Object.entries(tokens)) {
      if (name === "DELAY_RAMP_STEPS" || typeof value === "function") continue;
      if (typeof value === "number") {
        expect(cuts, name).toContain(value);
        continue;
      }
      expect(numbersIn(value), name).toEqual([]);
    }
    expect(HEAVY_DELAY_MIN).toBe(5);
  });

  // A literal holding 1.5 and then 3, 3.5 or 5 is a second cut list,
  // whatever it is called.
  const CUT_LITERAL = /[[{][^\]}[{]*?(?<![\w.])1\.5(?![\w.])[^\]}[{]*?(?<![\w.])(?:3|3\.5|5)(?![\w.])[^\]}[{]*[\]}]/;

  it("recognises a cut list however it is spelled", () => {
    expect(CUT_LITERAL.test("[1.5, 3, 5]")).toBe(true);
    expect(CUT_LITERAL.test("{\n  mild: 1.5,\n  moderate: 3,\n  severe: 5,\n}")).toBe(true);
    expect(CUT_LITERAL.test('"text-offset": [0, 1.5]')).toBe(false);
  });

  it("no other source module declares one", () => {
    const offenders = walk(srcDir).filter((file) => {
      if (!/\.tsx?$/.test(file) || /\.test\.tsx?$/.test(file) || file === resolve(srcDir, "styles/tokens.ts")) return false;
      const code = readFileSync(file, "utf8")
        .replace(/\/\*[\s\S]*?\*\//g, "")
        .replace(/(^|[^:])\/\/.*$/gm, "$1");
      return CUT_LITERAL.test(code);
    });
    expect(offenders.map((file) => relative(srcDir, file))).toEqual([]);
  });

  it("leaves no reference to a retired cut list, palette or no-data fill", () => {
    const retired = [
      /\bDELAY_THRESHOLDS\b/,
      /\bDELAY_RAMP\b/,
      /\bDELAY_RAMP_TEXT\b/,
      /\bDelayBand\b/,
      /\bdelayBand\(/,
      /\bdelayColor(Resolved)?\(/,
      /\bdelayTextColor\(/,
      /\bseverityStepColors\b/,
      /\bDelayBandLegend\b/,
      /\bEXCESS_CLASS_EDGES_SEC\b/,
      /\bexcessClass\b/,
      /\bEMPTY_CELL_FILL\b/,
      /var\(--none\)/,
    ];
    const offenders = walk(srcDir).flatMap((file) => {
      if (file === resolve(srcDir, "styles/tokens.test.ts")) return [];
      const text = readFileSync(file, "utf8");
      return retired.filter((re) => re.test(text)).map((re) => `${relative(srcDir, file)}: ${re.source}`);
    });
    expect(offenders).toEqual([]);
  });
});

describe("--delay-severe clears AA on its own theme's surface", () => {
  const lightSevere = resolveDecl(rootBlock, "--delay-severe")!;
  const darkSevere = resolveDecl(darkBlock, "--delay-severe")!;
  const lightSurface = resolveDecl(rootBlock, "--bg-surface")!;
  const darkSurface = resolveDecl(darkBlock, "--bg-surface")!;

  it("the light value clears 4.5:1 on the light surface", () => {
    expect(contrastRatio(lightSevere, lightSurface)).toBeGreaterThanOrEqual(4.5);
  });

  it("the dark value clears 4.5:1 on the dark surface", () => {
    expect(contrastRatio(darkSevere, darkSurface)).toBeGreaterThanOrEqual(4.5);
  });

  it("neither value clears AA on the OTHER theme's surface", () => {
    // This is the invariant that forces the token to be per-theme: a single
    // hex dark enough for white is too dark for a near-black page, and vice
    // versa. If both of these ever pass, the split is no longer necessary.
    expect(contrastRatio(lightSevere, darkSurface)).toBeLessThan(4.5);
    expect(contrastRatio(darkSevere, lightSurface)).toBeLessThan(4.5);
  });

  it("stays a deep warm tone, not a saturated alarm red", () => {
    // Pure/near-pure red (a fully saturated hue-0 channel) is the alarm
    // signal the calm-UI rule rules out; the severe tier is the deep end of
    // the warm ramp instead, so it keeps a visible green and blue component.
    for (const hex of [lightSevere, darkSevere]) {
      const [r, g, b] = rgb(hex);
      expect(g).toBeGreaterThan(0x20);
      expect(b).toBeGreaterThan(0x18);
      expect(r - g).toBeLessThan(0x90);
    }
  });

  it("SEVERE_FALLBACK (via severeColorResolved under jsdom) tracks the light CSS value", () => {
    // There is no build-time link between tokens.ts and global.css, so this
    // assertion is what keeps the hand-mirrored pair from drifting.
    expect(severeColorResolved()).toBe(lightSevere);
  });
});

/** Every surface a delay-ramp text colour can sit on: a card, the page, the
 *  soft fill and the current-row tint. Checking only `--bg-surface` would let
 *  these tokens clear AA on a card while failing on the others. */
const DELAY_TEXT_SURFACES = ["--bg-surface", "--bg-page", "--bg-soft", "--accent-soft"];
const DELAY_TEXT_TOKENS = ["--delay-text-ok", "--delay-text-mild", "--delay-text-moderate"];

describe("--delay-text-ok/mild/moderate clear AA on every surface they render on", () => {
  it.each(DELAY_TEXT_TOKENS.flatMap((prop) => DELAY_TEXT_SURFACES.map((surface) => [prop, surface])))(
    "%s clears 4.5:1 on light %s",
    (prop, surface) => {
      expect(contrastRatio(resolveDecl(rootBlock, prop)!, resolveDecl(rootBlock, surface)!)).toBeGreaterThanOrEqual(4.5);
    },
  );

  it.each(DELAY_TEXT_TOKENS.flatMap((prop) => DELAY_TEXT_SURFACES.map((surface) => [prop, surface])))(
    "%s clears 4.5:1 on dark %s",
    (prop, surface) => {
      const onDark = resolveDecl(darkBlock, surface)!;
      expect(contrastRatio(resolveDecl(darkBlock, prop)!, onDark)).toBeGreaterThanOrEqual(4.5);
    },
  );

  it("is a distinct set from the ramp's fills, which fail as text", () => {
    for (const block of [rootBlock, darkBlock]) {
      const fills = ["--d0", "--d1", "--d2", "--d3", "--d4"].map((prop) => resolveDecl(block, prop));
      for (const prop of DELAY_TEXT_TOKENS) expect(fills, prop).not.toContain(resolveDecl(block, prop));
    }
  });
});

describe("--color-warning-text clears AA against --bg-surface and --bg-soft, in both themes", () => {
  it("the light value clears 4.5:1 on both light surfaces", () => {
    for (const surface of ["--bg-surface", "--bg-soft"]) {
      expect(
        contrastRatio(resolveDecl(rootBlock, "--color-warning-text")!, resolveDecl(rootBlock, surface)!),
      ).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("the dark value clears 4.5:1 on both dark surfaces", () => {
    for (const surface of ["--bg-surface", "--bg-soft"]) {
      expect(
        contrastRatio(resolveDecl(darkBlock, "--color-warning-text")!, resolveDecl(darkBlock, surface)!),
      ).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("the dark value is identical to plain --color-warning (already AA-passing there)", () => {
    // --color-warning has no dark-theme override, so the value that actually
    // cascades in dark mode is the one declared on the bare :root.
    expect(resolveDecl(darkBlock, "--color-warning-text")).toBe(resolveDecl(rootBlock, "--color-warning"));
  });
});

describe("--color-danger is retired outside destructive-action buttons", () => {
  it("is referenced only where a real destructive-action control uses it", () => {
    // Alarm red is retired from every severity signal in favor of
    // --delay-severe (calm, per-theme, AA-passing as text); --color-danger
    // stays reserved for buttons that actually delete/remove something.
    // Each entry strips exactly the sanctioned text, so any other mention in
    // the same file still counts as an offender.
    const allowed = new Map<string, RegExp[]>([
      [
        resolve(srcDir, "styles/global.css"),
        [/^\s*--color-danger:[^;]*;/gm, /\.context-menu__item--danger\s*\{\s*color:\s*var\(--color-danger\);\s*\}/g],
      ],
      [resolve(srcDir, "pages/admin/adminControls.tsx"), [/\.admin-btn\.danger[^{]*\{[^}]*\}/g]],
    ]);

    const offenders = walk(srcDir).filter((file) => {
      if (file.endsWith(".test.ts") || file.endsWith(".test.tsx")) return false;
      const text = (allowed.get(file) ?? []).reduce((acc, re) => acc.replace(re, ""), readFileSync(file, "utf8"));
      return text.includes("--color-danger");
    });

    expect(offenders).toEqual([]);
  });
});

describe("--delay-ok", () => {
  it("is defined on the bare :root", () => {
    expect(resolveDecl(rootBlock, "--delay-ok")).toBeTruthy();
  });
});

describe("contrastRatio()", () => {
  it("is 21:1 for black on white and 1:1 for a colour on itself", () => {
    expect(contrastRatio("#000000", "#ffffff")).toBeCloseTo(21, 1);
    expect(contrastRatio("#187b80", "#187b80")).toBeCloseTo(1, 5);
  });

  it("is symmetric in its arguments", () => {
    expect(contrastRatio("#A8391F", "#ffffff")).toBeCloseTo(contrastRatio("#ffffff", "#A8391F"), 10);
  });
});

describe("readableInkOn()", () => {
  it("picks whichever ink clears AA on every step of the delay ramp, in both themes", () => {
    const ramp = [rootBlock, darkBlock].flatMap((block) => ["--d0", "--d1", "--d2", "--d3", "--d4"].map((prop) => resolveDecl(block, prop)!));
    for (const bg of ramp) {
      expect(contrastRatio(readableInkOn(bg), bg)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("goes light on the deep severe red and dark on the pale one", () => {
    expect(readableInkOn("#A8391F")).toBe("#ffffff");
    expect(readableInkOn("#F0837A")).not.toBe("#ffffff");
  });
});

describe("surfaceColorResolved()", () => {
  afterEach(() => {
    document.documentElement.style.removeProperty("--bg-surface");
  });

  it("falls back to the light surface when --bg-surface is unresolved (jsdom)", () => {
    expect(surfaceColorResolved()).toBe("#ffffff");
  });

  it("reads --bg-surface when the cascade provides it", () => {
    document.documentElement.style.setProperty("--bg-surface", "#141726");
    expect(surfaceColorResolved()).toBe("#141726");
  });
});

describe("chart entrance motion (ChartEnter.tsx)", () => {
  function motionAllowedBlocksContaining(selector: string): string[] {
    return [...globalCss.matchAll(/@media \(prefers-reduced-motion: no-preference\)/g)]
      .map((m) => ruleBody(globalCss.slice(m.index), "@media (prefers-reduced-motion: no-preference)"))
      .filter((block) => block.includes(selector));
  }

  it("draws a line on via --len, only inside a motion-allowed block", () => {
    const allowed = motionAllowedBlocksContaining(".chart-draw-on {");
    expect(globalCss.match(/\.chart-draw-on \{/g)).toHaveLength(1);
    expect(allowed).toHaveLength(1);
    const body = ruleBody(allowed[0], ".chart-draw-on {");
    expect(decl(body, "stroke-dasharray")).toBe("var(--len, 9999)");
    expect(decl(body, "stroke-dashoffset")).toBe("var(--len, 9999)");
    expect(decl(body, "transition")).toBe("stroke-dashoffset var(--dur-4) var(--ease-out)");
    expect(decl(ruleBody(allowed[0], ".chart-draw-on.chart-draw-on--active {"), "stroke-dashoffset")).toBe("0");
  });

  it("fades a staggered cell in via opacity, only inside a motion-allowed block", () => {
    const allowed = motionAllowedBlocksContaining(".chart-cell-enter {");
    expect(globalCss.match(/\.chart-cell-enter \{/g)).toHaveLength(1);
    expect(allowed).toHaveLength(1);
    const body = ruleBody(allowed[0], ".chart-cell-enter {");
    expect(decl(body, "opacity")).toBe("0");
    // --dur-2, not --dur-3: staggerDelay()'s cap plus this fade is the whole
    // grid's arrival, and that total has to fit the --dur-3 data budget.
    expect(decl(body, "transition")).toBe("opacity var(--dur-2) var(--ease-out)");
    // The target opacity is per-cell, not a flat 1 -- HourlyHeatmap's cells
    // encode sample density as opacity, and the fade-in must land on that
    // value rather than overriding it.
    expect(decl(ruleBody(allowed[0], ".chart-cell-enter.chart-cell-enter--in {"), "opacity")).toBe(
      "var(--cell-opacity, 1)",
    );
  });
});

describe("progressive reveal (RevealSection.tsx's useInView())", () => {
  function motionAllowedBlocksContaining(selector: string): string[] {
    return [...globalCss.matchAll(/@media \(prefers-reduced-motion: no-preference\)/g)]
      .map((m) => ruleBody(globalCss.slice(m.index), "@media (prefers-reduced-motion: no-preference)"))
      .filter((block) => block.includes(selector));
  }

  it("is transform-only and visible at rest -- never opacity: 0 -- only inside a motion-allowed block", () => {
    const allowed = motionAllowedBlocksContaining(".reveal {");
    expect(globalCss.match(/\.reveal \{/g)).toHaveLength(1);
    expect(allowed).toHaveLength(1);

    const body = ruleBody(allowed[0], ".reveal {");
    expect(decl(body, "opacity")).toBeNull();
    expect(decl(body, "transform")).toBe("translateY(16px)");
    expect(decl(body, "transition")).toBe("transform var(--dur-3) var(--ease-out)");

    const inBody = ruleBody(allowed[0], ".reveal.reveal--in {");
    expect(decl(inBody, "opacity")).toBeNull();
    expect(decl(inBody, "transform")).toBe("translateY(0)");
  });

  it("staggers the sections of one group off --stagger, so a tab enters once", () => {
    const allowed = motionAllowedBlocksContaining(".reveal {");
    const body = ruleBody(allowed[0], ".reveal {");
    expect(decl(body, "transition-delay")).toBe("calc(var(--stagger, 0) * var(--dur-1))");
  });

  it("keeps no per-child entrance classes for sections that already enter with their parent", () => {
    // A bar that grows and a number that fades inside a section that is
    // itself revealing is the same entrance played twice.
    expect(globalCss).not.toContain(".ov-anim-fade");
    expect(globalCss).not.toContain(".ov-anim-grow-x");
    expect(globalCss).not.toContain("ov-grow-x");
  });
});

describe("tooltip surface", () => {
  it("no longer ships the CSS-only .tip pseudo-element tooltip", () => {
    expect(globalCss).not.toContain("content: attr(data-tip)");
    expect(globalCss).not.toContain(".tip--below");
  });

  it("paints the Tooltip primitive from the tooltip and elevation tokens", () => {
    const tooltipBlock = ruleBody(globalCss, ".tooltip {");
    expect(decl(tooltipBlock, "background")).toBe("var(--tooltip-bg)");
    expect(decl(tooltipBlock, "color")).toBe("var(--tooltip-fg)");
    expect(decl(tooltipBlock, "box-shadow")).toBe("var(--el-2)");
    expect(decl(tooltipBlock, "pointer-events")).toBe("none");
    expect(decl(tooltipBlock, "position")).toBe("fixed");
  });
});

// The tab bar's height is a number in Sidebar.tsx (it positions the More
// sheet above the bar) and a length in global.css (it reserves the same
// space under the routed content) and in scope.css (it lifts a staged
// control's sticky Apply footer above the bar). Edited in one place only,
// the bar either overlaps what sits above it or leaves a gap, and nothing
// else notices.
describe("mobile tab bar height", () => {
  it("is the same value in Sidebar.tsx, global.css and scope.css", () => {
    const ts = readFileSync(resolve(process.cwd(), "src/components/Sidebar.tsx"), "utf8");
    const fromTs = ts.match(/const MOBILE_TABBAR_HEIGHT_PX = (\d+);/)?.[1];
    expect(fromTs, "MOBILE_TABBAR_HEIGHT_PX not found in Sidebar.tsx").toBeDefined();

    const css = readFileSync(resolve(process.cwd(), "src/styles/global.css"), "utf8");
    const fromCss = css.match(/\.app-main \{ padding-bottom: calc\((\d+)px \+ env\(safe-area-inset-bottom\)\)/)?.[1];
    expect(fromCss, "the .app-main mobile padding rule was not found").toBeDefined();

    expect(fromCss).toBe(fromTs);

    const scopeCss = readFileSync(resolve(process.cwd(), "src/components/scope/scope.css"), "utf8");
    const fromScope = scopeCss.match(/\.scope-apply \{\s*bottom: calc\((\d+)px \+ env\(safe-area-inset-bottom\)\)/)?.[1];
    expect(fromScope, "the .scope-apply mobile offset rule was not found").toBeDefined();
    expect(fromScope).toBe(fromTs);
  });
});

// The sheet's peek height drives its own inline height from TS, while the
// map's playback transport has to clear that height from CSS. Nothing links
// them at runtime, so raising one alone silently hides the transport behind
// the sheet at its resting height.
describe("bottom sheet peek height", () => {
  it("is the same value in bottomSheetSnap.ts and operationsMap.css", () => {
    const ts = readFileSync(resolve(process.cwd(), "src/components/bottomSheetSnap.ts"), "utf8");
    const fromTs = ts.match(/SNAP_HEIGHT_VH[^=]*=\s*\{\s*peek:\s*(\d+)/)?.[1];
    expect(fromTs, "SNAP_HEIGHT_VH.peek not found in bottomSheetSnap.ts").toBeDefined();

    const css = readFileSync(resolve(process.cwd(), "src/tabs/map/operationsMap.css"), "utf8");
    const fromCss = css.match(/\.ops-playback \{ bottom: calc\((\d+)vh \+ \d+px\); \}/)?.[1];
    expect(fromCss, "the .ops-playback mobile offset rule was not found").toBeDefined();

    expect(fromCss).toBe(fromTs);
  });
});

describe("accentColorResolved()", () => {
  it("falls back to the light theme's --accent when it is unresolved (jsdom)", () => {
    expect(accentColorResolved().toLowerCase()).toBe(resolveDecl(rootBlock, "--accent")!.toLowerCase());
  });

  it("falls back to the light theme's surface the same way", () => {
    expect(surfaceColorResolved().toLowerCase()).toBe(resolveDecl(rootBlock, "--bg-surface")!.toLowerCase());
  });
});

describe("delayRampVar()", () => {
  it.each([
    [0, "var(--d0)"],
    [1.49, "var(--d0)"],
    [1.5, "var(--d1)"],
    [2.49, "var(--d1)"],
    [2.5, "var(--d2)"],
    [3.5, "var(--d3)"],
    [4.99, "var(--d3)"],
    [5, "var(--d4)"],
    [12, "var(--d4)"],
  ])("colours %s minutes as %s", (minutes, token) => {
    expect(delayRampVar(minutes)).toBe(token);
  });

  it("is one step table, the same one every legend labels", () => {
    expect(DELAY_RAMP_STEPS.map((step) => step.color)).toEqual(["var(--d0)", "var(--d1)", "var(--d2)", "var(--d3)", "var(--d4)"]);
    for (const [i, step] of DELAY_RAMP_STEPS.entries()) {
      const from = i === 0 ? 0 : DELAY_RAMP_STEPS[i - 1].below;
      expect(delayRampVar(from)).toBe(step.color);
    }
    expect(DELAY_RAMP_STEPS[DELAY_RAMP_STEPS.length - 2].below).toBe(HEAVY_DELAY_MIN);
  });

  it("gives a delay the same colour whatever else the view holds, so a seven-minute delay is never the calm end", () => {
    expect(delayRampVar(7.3)).toBe(delayRampVar(10.6));
    expect(delayRampVar(7.3)).not.toBe(delayRampVar(0));
  });

  it("keeps a small delay at the calm end, even when it is the largest in its view", () => {
    expect(delayRampVar(1.8)).not.toBe(delayRampVar(3.5));
    expect(delayRampVar(1.8)).not.toBe(delayRampVar(HEAVY_DELAY_MIN));
  });

  it("paints early running like no delay", () => {
    expect(delayRampVar(-2)).toBe(delayRampVar(0));
  });

  it("never reaches the alarm colours, however large the delay", () => {
    for (const minutes of [5, 18, 60]) {
      expect(delayRampVar(minutes)).not.toContain("--delay-severe");
      expect(delayRampVar(minutes)).not.toContain("--color-danger");
    }
  });
});

describe("semantic tokens carry no raw colour literals", () => {
  // A reskin edits the primitive block only; a raw hex/rgb/hsl on a semantic
  // name outside it is a value the next reskin would miss.
  const RAW_COLOR_RE = /#[0-9A-Fa-f]{3,8}\b|rgba?\(|hsla?\(/;

  it("every non-primitive declaration in :root and the dark block is a var() reference (or a composition of one), never a raw literal", () => {
    for (const [name, block] of [
      ["root", rootBlock],
      ["dark", darkBlock],
    ] as const) {
      const offenders: string[] = [];
      for (const m of block.matchAll(/(--[a-zA-Z0-9-]+)\s*:\s*([^;]+);/g)) {
        const [, prop, value] = m;
        if (prop.startsWith("--p-")) continue;
        if (RAW_COLOR_RE.test(value)) offenders.push(`${prop}: ${value.trim()}`);
      }
      expect(offenders, `${name} block`).toEqual([]);
    }
  });
});

describe("the primitive palette lives only on the bare :root", () => {
  it("the dark block declares no --p-* of its own", () => {
    const darkPrimitives = [...darkBlock.matchAll(/(--p-[a-zA-Z0-9-]+)\s*:/g)].map((m) => m[1]);
    expect(darkPrimitives).toEqual([]);
  });

  it("every primitive is declared exactly once, on the bare :root", () => {
    const rootPrimitiveNames = [...rootBlock.matchAll(/(--p-[a-zA-Z0-9-]+)\s*:/g)].map((m) => m[1]);
    expect(new Set(rootPrimitiveNames).size).toBe(rootPrimitiveNames.length);
    expect(rootPrimitiveNames.length).toBeGreaterThan(0);
  });

  it("every var(--p-*) a semantic token references names a primitive declared on :root", () => {
    const declaredPrimitives = new Set([...rootBlock.matchAll(/(--p-[a-zA-Z0-9-]+)\s*:/g)].map((m) => m[1]));
    const referenced = new Set(
      [...rootBlock.matchAll(/var\((--p-[a-zA-Z0-9-]+)/g), ...darkBlock.matchAll(/var\((--p-[a-zA-Z0-9-]+)/g)].map(
        (m) => m[1],
      ),
    );
    const undeclared = [...referenced].filter((name) => !declaredPrimitives.has(name));
    expect(undeclared).toEqual([]);
  });

  it("every declared custom property resolves to a value in both themes (no dangling reference, no cycle)", () => {
    const names = new Set([...rootBlock.matchAll(/(--[a-zA-Z0-9-]+)\s*:/g)].map((m) => m[1]));
    for (const block of [rootBlock, darkBlock]) {
      for (const name of names) {
        expect(() => resolveDecl(block, name), name).not.toThrow();
      }
    }
  });
});

describe("every dark-theme token has a light counterpart", () => {
  it("the dark block only ever overrides a semantic name the bare :root already declares", () => {
    const rootNames = new Set([...rootBlock.matchAll(/(--[a-zA-Z0-9-]+)\s*:/g)].map((m) => m[1]));
    const darkNames = [...darkBlock.matchAll(/(--[a-zA-Z0-9-]+)\s*:/g)].map((m) => m[1]);
    const unknown = darkNames.filter((n) => !rootNames.has(n));
    expect(unknown).toEqual([]);
  });
});

describe("reference chip tokens", () => {
  const JUDGEMENTS = ["worse", "better", "flat"];

  it.each(JUDGEMENTS.flatMap((j) => [[j, "light", rootBlock], [j, "dark", darkBlock]] as const))(
    "%s ink clears 4.5:1 on its own ground, %s theme",
    (judgement, _theme, block) => {
      const ink = resolveDecl(block, `--chip-${judgement}-ink`)!;
      const bg = resolveDecl(block, `--chip-${judgement}-bg`)!;
      expect(contrastRatio(ink, bg)).toBeGreaterThanOrEqual(4.5);
    },
  );

  it("gives each judgement its own pair, so direction does not rest on one shared tone", () => {
    for (const block of [rootBlock, darkBlock]) {
      const bgs = JUDGEMENTS.map((j) => resolveDecl(block, `--chip-${j}-bg`));
      expect(new Set(bgs).size).toBe(3);
    }
  });

  it("styles each judgement class from its tokens", () => {
    for (const j of JUDGEMENTS) {
      const rule = ruleBody(globalCss, `.reference-chip--${j} {`);
      expect(decl(rule, "background")).toBe(`var(--chip-${j}-bg)`);
      expect(decl(rule, "color")).toBe(`var(--chip-${j}-ink)`);
    }
  });
});
