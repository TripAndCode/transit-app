import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { decl, ruleBody } from "../test/cssRules";

const css = readFileSync(resolve(__dirname, "./shellStrip.css"), "utf8");

describe("shellStrip.css", () => {
  it("gives the scope a full-width line of its own at every width, flush with the strip", () => {
    const slot = ruleBody(css, ".shell-strip__slot {");
    expect(decl(slot, "flex-basis")).toBe("100%");
    expect(decl(slot, "min-width")).toBe("0");
    expect(css).not.toMatch(/@media[^{]*\{\s*\.shell-strip__slot\s*\{/);
    expect(decl(ruleBody(css, ".shell-strip .scope {"), "margin-bottom")).toBe("0");
  });

  it("drops the scope's line on a screen with no bar, so no empty gap is left", () => {
    expect(decl(ruleBody(css, ".shell-strip__slot:empty {"), "display")).toBe("none");
  });

  it("scrolls with the pane and never clips the scope bar's popovers", () => {
    expect(css).not.toMatch(/position:\s*sticky/);
    expect(css).not.toMatch(/overflow(-[xy])?:\s*hidden/);
  });

  it("cuts a long agency name short with an ellipsis and keeps the caret in view", () => {
    const name = ruleBody(css, ".shell-strip__agency .agency-picker__name {");
    expect(decl(name, "overflow")).toBe("clip");
    expect(decl(name, "text-overflow")).toBe("ellipsis");
    expect(decl(name, "white-space")).toBe("nowrap");
    expect(decl(name, "min-width")).toBe("0");
    expect(decl(ruleBody(css, ".shell-strip__agency .agency-picker__caret {"), "flex-shrink")).toBe("0");
  });

  it("opens the agency menu at least as wide as an agency's name needs", () => {
    expect(decl(ruleBody(css, ".shell-strip__agency-menu {"), "min-width")).toMatch(/^\d+px$/);
  });
});
