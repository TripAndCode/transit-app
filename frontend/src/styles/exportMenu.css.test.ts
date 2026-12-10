// @vitest-environment node
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { decl, ruleBody } from "../test/cssRules";

const css = readFileSync(fileURLToPath(new URL("./global.css", import.meta.url)), "utf8");

describe("export menu styles", () => {
  it("opens a 248px panel whatever its labels' lengths", () => {
    expect(decl(ruleBody(css, ".export-menu__panel {"), "width")).toBe("248px");
  });

  it("gives every item a 44px row", () => {
    const body = ruleBody(css, ".export-menu__panel button,\n.export-menu__panel a {");
    expect(decl(body, "min-height")).toBe("44px");
  });

  it("fills the keyboard-focused row with the same pale fill as a hovered one", () => {
    const body = ruleBody(css, ".export-menu__panel button:focus-visible");
    expect(decl(body, "background")).toBe("var(--bg-soft)");
  });

  it("greys an item that cannot be pressed yet", () => {
    const body = ruleBody(css, '.export-menu__panel [aria-disabled="true"] {');
    expect(decl(body, "color")).toBe("var(--text-tertiary)");
    expect(decl(body, "cursor")).toBe("default");
  });

  it("draws a group's heading and the line between groups", () => {
    expect(decl(ruleBody(css, ".export-menu__group-label {"), "color")).toBe("var(--text-tertiary)");
    expect(decl(ruleBody(css, ".export-menu__sep {"), "border-top")).toBe("1px solid var(--border-subtle)");
  });
});
