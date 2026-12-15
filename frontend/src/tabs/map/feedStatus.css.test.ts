// @vitest-environment node
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, it, expect } from "vitest";
import { decl, ruleBody } from "../../test/cssRules";

const css = readFileSync(resolve(__dirname, "./feedStatus.css"), "utf-8");

describe("feedStatus.css", () => {
  it("the live breath lives only inside the no-preference motion block, on the token scale", () => {
    const motion = ruleBody(css, "@media (prefers-reduced-motion: no-preference)");
    expect(motion).toMatch(
      /\.feed-status__line--normal > span\s*\{[^}]*animation:\s*feed-status-breathe calc\(var\(--dur-4\) \* 3\) var\(--ease-in-out\) infinite/,
    );
    expect(css.replace(motion, "")).not.toMatch(/feed-status-breathe/);
  });

  it("the breath changes opacity only, never colour or scale", () => {
    const keyframes = ruleBody(css, "@keyframes feed-status-breathe");
    expect(keyframes).toMatch(/opacity/);
    expect(keyframes).not.toMatch(/background|transform|box-shadow/);
  });

  it("spins the refresh icon only while the button is busy, and only when motion is welcome", () => {
    const motion = ruleBody(css, "@media (prefers-reduced-motion: no-preference)");
    expect(motion).toMatch(/\.feed-status__refresh\[aria-busy="true"\] svg\s*\{[^}]*animation:\s*feed-status-spin/);
    expect(css.replace(motion, "")).not.toMatch(/animation:/);
  });

  it("draws a stalled feed amber like a lagging one, never in an alarm colour", () => {
    const stale = ruleBody(css, ".feed-status__line--delayed > span,\n.feed-status__line--stale > span {");
    expect(decl(stale, "background")).toBe("var(--color-warning)");
    expect(css).not.toMatch(/--color-danger|--delay-bad|--color-error/);
  });

  it("draws a missing reading neutral rather than as a lag", () => {
    const unknown = ruleBody(css, ".feed-status__line--unknown > span {");
    expect(decl(unknown, "background")).toBe("var(--text-tertiary)");
  });

  it("keeps the dot a circle when the line wraps", () => {
    expect(decl(ruleBody(css, ".feed-status__line > span {"), "flex")).toBe("none");
  });

  it("takes no room for an empty result line", () => {
    expect(decl(ruleBody(css, ".feed-status__result:empty {"), "display")).toBe("none");
  });
});
