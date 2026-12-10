import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { decl, ruleBody } from "../test/cssRules";

const css = readFileSync(resolve(__dirname, "./sidebarRail.css"), "utf8");

describe("sidebarRail.css", () => {
  it("lets only the rail's middle scroll, and only vertically", () => {
    const scroll = ruleBody(css, ".app-sidebar-desktop .rail-scroll {");
    expect(decl(scroll, "flex")).toBe("1 1 auto");
    expect(decl(scroll, "min-height")).toBe("0");
    expect(decl(scroll, "overflow-y")).toBe("auto");
    expect(decl(scroll, "overflow-x")).toBe("hidden");
  });

  it("pins the account row below a soft separator", () => {
    const foot = ruleBody(css, ".app-sidebar-desktop .rail-foot {");
    expect(decl(foot, "flex")).toBe("none");
    expect(decl(foot, "border-top")).toBe("1px solid var(--border-soft)");
  });

  it("leaves room above the first station for its halo ring, without moving the rows", () => {
    const scroll = ruleBody(css, ".app-sidebar-desktop .rail-scroll {");
    expect(decl(scroll, "padding-top")).toBe("2px");
    expect(decl(scroll, "margin-top")).toBe("-2px");
  });

  it("draws no scrollbar in the collapsed rail, where one would cover the icon column", () => {
    const collapsed = ruleBody(css, ".app-sidebar-desktop .rail-scroll--collapsed {");
    expect(decl(collapsed, "scrollbar-width")).toBe("none");
  });

  it("hides the collapsed rail's scrollbar in Safari releases without scrollbar-width too", () => {
    const webkit = ruleBody(css, ".app-sidebar-desktop .rail-scroll--collapsed::-webkit-scrollbar {");
    expect(decl(webkit, "display")).toBe("none");
  });

  it("draws the focus ring inside the scrolling middle, where an outside ring would be clipped", () => {
    const ring = ruleBody(css, ".app-sidebar-desktop .rail-scroll :focus-visible {");
    expect(decl(ring, "outline-offset")).toBe("-2px");
  });
});
