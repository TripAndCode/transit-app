import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { decl, ruleBody } from "../test/cssRules";

const css = readFileSync(resolve(__dirname, "./sidebarOtherNav.css"), "utf8");

describe("sidebarOtherNav.css", () => {
  it("gives the active Other link the same soft accent pill as the destinations above", () => {
    const active = ruleBody(css, ".app-sidebar-desktop .other-nav-link.active {");
    expect(decl(active, "background")).toBe("var(--accent-soft)");
    expect(decl(active, "color")).toBe("var(--accent-strong)");
  });

  it("gives a calm hover, outranking the global underline", () => {
    const hover = ruleBody(css, ".app-sidebar-desktop .other-nav-link:hover {");
    expect(decl(hover, "background")).toBe("var(--hover-tint)");
    expect(decl(hover, "text-decoration")).toBe("none");
  });

  it("cuts the collapsed count dot's ring in the link's own fill, so no halo shows on a hovered or active pill", () => {
    expect(decl(ruleBody(css, "\n.rail-badge-dot {"), "box-shadow")).toBe("0 0 0 2px var(--bg-surface)");
    const hoverSel = ".app-sidebar-desktop .other-nav-link:hover .rail-badge-dot {";
    const activeSel = ".app-sidebar-desktop .other-nav-link.active .rail-badge-dot {";
    // The hover tint is translucent; stacking it over the surface repaints the hovered pill exactly.
    expect(decl(ruleBody(css, hoverSel), "box-shadow")).toBe("0 0 0 2px var(--hover-tint), 0 0 0 2px var(--bg-surface)");
    expect(decl(ruleBody(css, activeSel), "box-shadow")).toBe("0 0 0 2px var(--accent-soft)");
    // Equal specificity: the active rule comes last so a hovered current link keeps its pill's fill.
    expect(css.indexOf(activeSel)).toBeGreaterThan(css.indexOf(hoverSel));
  });
});
