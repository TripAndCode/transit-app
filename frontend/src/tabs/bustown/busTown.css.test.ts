// @vitest-environment node
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, it, expect } from "vitest";
import { decl, ruleBody } from "../../test/cssRules";

const css = readFileSync(resolve(__dirname, "./busTown.css"), "utf-8");

/** Every selector a stylesheet declares a rule for, including rules inside
 *  `@media`, comma lists split apart — so a scoping check can tell a bare
 *  `.scrub-input` from `.bus-town-controls .scrub-input`, and a rule added
 *  inside the phone block is not exempt. Reads the text before each `{`
 *  rather than splitting on `}`: a flat split on `}` loses the first selector
 *  after an at-rule's `{`, because it ends up glued to the at-rule's prelude.
 *  Not for stylesheets with `@keyframes`, whose stops would read as
 *  selectors. */
function allSelectors(stylesheet: string): string[] {
  const src = stylesheet.replace(/\/\*[\s\S]*?\*\//g, "");
  const out: string[] = [];
  for (const [head] of src.matchAll(/[^{}]+(?=\{)/g)) {
    const trimmed = head.trim();
    if (trimmed.startsWith("@")) continue;
    for (const selector of trimmed.split(",")) {
      const s = selector.trim();
      if (s) out.push(s);
    }
  }
  return out;
}

const PHONE_MEDIA = "@media (max-width: 640px) {";

describe("busTown.css scrubber scope", () => {
  it("never styles a bare .scrub-input, which the Map tab's PlaybackRail and MareyDiagram also use", () => {
    const selectors = allSelectors(css);
    // Pins that the walker actually found rules, including one nested inside
    // the phone @media block, rather than passing on an empty list.
    expect(selectors).toContain(".bus-town-controls .bus-town-scrub");
    expect(selectors).toContain(".bus-town-page .ui-page-header__title");
    const unscoped = selectors.filter(
      (selector) => /\.scrub-input\b/.test(selector) && !selector.startsWith(".bus-town-controls "),
    );
    expect(unscoped).toEqual([]);
  });

  it("matches the slider's height to the play button's and draws the rail on its track", () => {
    const outsidePhone = css.slice(0, css.indexOf(PHONE_MEDIA));
    const slider = ruleBody(outsidePhone, ".bus-town-controls .scrub-input {");
    expect(decl(slider, "height")).toBe(decl(ruleBody(outsidePhone, ".bus-town-play-button {"), "height"));
    expect(decl(slider, "border")).toBe("0");
    const track = ruleBody(css, ".bus-town-controls .scrub-input::-webkit-slider-runnable-track {");
    expect(decl(track, "background")).toBe("var(--border-subtle)");
    const phone = ruleBody(css, PHONE_MEDIA);
    expect(decl(ruleBody(phone, ".bus-town-controls .scrub-input {"), "height")).toBe(
      decl(ruleBody(phone, ".bus-town-play-button {"), "height"),
    );
  });

  it("scopes the scrubber's former flex share to its new column wrapper", () => {
    expect(decl(ruleBody(css, ".bus-town-controls .bus-town-scrub {"), "flex")).toBe("1 1 160px");
  });
});

describe("busTown.css canvas overlay", () => {
  it("positions the clock overlay inside a relatively-positioned frame", () => {
    expect(decl(ruleBody(css, ".bus-town-canvas-frame {"), "position")).toBe("relative");
    expect(decl(ruleBody(css, ".bus-town-clock {"), "position")).toBe("absolute");
  });
});

describe("busTown.css phone layout (BP.sm)", () => {
  const phone = ruleBody(css, PHONE_MEDIA);

  it("shrinks the page title and tightens the header gap, scoped under the page's own root", () => {
    expect(decl(ruleBody(phone, ".bus-town-page .ui-page-header__title {"), "font-size")).toBe("var(--text-xl)");
    expect(decl(ruleBody(phone, ".bus-town-page .ui-page-header {"), "margin-bottom")).toBe("12px");
    expect(decl(ruleBody(phone, ".bus-town-page .ui-page-header__text {"), "gap")).toBe("2px");
  });

  it("narrows the page and stage padding so the canvas gets (nearly) the full content width", () => {
    expect(decl(ruleBody(phone, ".bus-town-page {"), "padding")).toBe("24px 16px 56px");
    expect(decl(ruleBody(phone, ".bus-town-stage {"), "padding")).toBe("10px 6px");
  });

  it("gives the canvas a taller box than the desktop 16 / 10 ratio", () => {
    expect(decl(ruleBody(phone, ".bus-town-canvas {"), "aspect-ratio")).toBe("4 / 3");
  });

  it("keeps the desktop canvas ratio outside the phone block", () => {
    const outsidePhone = css.slice(0, css.indexOf(PHONE_MEDIA));
    expect(decl(ruleBody(outsidePhone, ".bus-town-canvas {"), "aspect-ratio")).toBe("16 / 10");
  });

  it("grows the play button, the speed pills and the day pills to the 44px touch-target floor", () => {
    expect(decl(ruleBody(phone, ".bus-town-play-button {"), "width")).toBe("44px");
    expect(decl(ruleBody(phone, ".bus-town-play-button {"), "height")).toBe("44px");
    expect(allSelectors(phone)).toEqual(expect.arrayContaining([".bus-town-speed-pill", ".bus-town-day-pill"]));
    const pills = ruleBody(phone, ".bus-town-day-pill {");
    expect(decl(pills, "min-width")).toBe("44px");
    expect(decl(pills, "min-height")).toBe("44px");
    expect(decl(pills, "padding")).toBe("4px 12px");
  });

  it("runs the day pills as one scrolling row on a phone, so a fortnight of days does not push the day below the fold", () => {
    const strip = ruleBody(phone, ".bus-town-day-pills {");
    expect(decl(strip, "flex-wrap")).toBe("nowrap");
    expect(decl(strip, "overflow-x")).toBe("auto");
    // The scroll box clips the pills' focus ring (2px outline, 2px offset)
    // unless it pads that much and gives the padding back as margin.
    expect(decl(strip, "padding")).toBe("4px");
    expect(decl(strip, "margin")).toBe("-4px");
    expect(decl(ruleBody(phone, ".bus-town-day-pill {"), "flex")).toBe("none");
    const outsidePhone = css.slice(0, css.indexOf(PHONE_MEDIA));
    expect(decl(ruleBody(outsidePhone, ".bus-town-day-pills {"), "flex-wrap")).toBe("wrap");
  });

  it("keeps the desktop play button at its own size outside the phone block", () => {
    const outsidePhone = css.slice(0, css.indexOf(PHONE_MEDIA));
    expect(decl(ruleBody(outsidePhone, ".bus-town-play-button {"), "width")).toBe("32px");
    expect(decl(ruleBody(outsidePhone, ".bus-town-play-button {"), "height")).toBe("32px");
  });
});
