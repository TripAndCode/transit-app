// `--delay-severe` is theme-aware, and the split is load-bearing rather than
// cosmetic: each theme's value clears WCAG AA (4.5:1) as text on that theme's
// own --bg-surface, and no single hex satisfies both -- dark enough to read on
// white is too dark to read on a near-black page, and the reverse. The cascade
// is the single source of truth; tokens.test.ts asserts both directions of
// the invariant, including that the cross-theme pairs still fail.
//
// TWO surfaces, deliberately split -- pick by how the caller renders a colour:
//  - DOM/React (an inline `style` prop or an SVG paint): use the literal
//    `var(--x)` string (`delayRampVar()` for the delay ramp). The cascade
//    resolves it to the active theme's colour, so these consumers recolour on
//    a theme toggle with no re-render.
//  - MapLibre paint expressions and canvas, which CANNOT consume var(): call a
//    `*Resolved()` function, which returns a real parseable hex. These call
//    sites subscribe to `useThemeSignal` and rebuild on toggle (see
//    useOperationsMapLayers).

// Light-mode values -- the fallback when the CSS custom property can't be
// resolved (e.g. under jsdom, which doesn't apply global.css's cascade; tests
// see these unless they set the property inline).
// NOTE: each must stay in sync with global.css's base `:root` declaration --
// there's no build-time link between the two, so a change to one must be
// mirrored in the other by hand. tokens.test.ts holds them to it.
const SEVERE_FALLBACK = "#A8391F";
const SURFACE_FALLBACK = "#ffffff";
const ACCENT_FALLBACK = "#3355E0";
const MUTED_FALLBACK = "#5E6982";

/** Resolve a CSS custom property to a concrete color for callers that need a
 *  real, parseable string -- MapLibre paint expressions, which can't consume
 *  `var()`. Reads the live cascade so it tracks the active theme; falls back
 *  to the light-mode value when unresolved (SSR / jsdom). */
function cssColor(prop: string, fallback: string): string {
  if (typeof document === "undefined") return fallback;
  const v = getComputedStyle(document.documentElement).getPropertyValue(prop).trim();
  return v || fallback;
}

/** The active theme's `--delay-severe` as a concrete hex, for a map mark that
 *  takes the severe tone (the selected stop). DOM consumers use the literal
 *  `var(--delay-severe)` instead. */
export function severeColorResolved(): string {
  return cssColor("--delay-severe", SEVERE_FALLBACK);
}

/** The active theme's `--bg-surface` as a concrete hex. Map marks ring
 *  themselves in it so they separate from the basemap in either theme without
 *  a heavy dark casing. */
export function surfaceColorResolved(): string {
  return cssColor("--bg-surface", SURFACE_FALLBACK);
}

/** The active theme's `--accent` as a concrete hex, for map layers that carry
 *  the product accent (the selected trip's reported trail). */
export function accentColorResolved(): string {
  return cssColor("--accent", ACCENT_FALLBACK);
}

/** The active theme's `--text-tertiary` as a concrete hex, for a map mark
 *  that stands for "not enough data" rather than any step of the delay ramp. */
export function mutedColorResolved(): string {
  return cssColor("--text-tertiary", MUTED_FALLBACK);
}

/** Relative luminance per WCAG 2.x, for a `#rrggbb` string. */
function luminance(hex: string): number {
  const n = parseInt(hex.slice(1), 16);
  const channels = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((c) => {
    const v = c / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
}

/** WCAG contrast ratio between two `#rrggbb` colors, 1:1 to 21:1. Symmetric.
 *  Lives here rather than in a test helper because `readableInkOn` needs it at
 *  runtime, and a second copy would be free to drift from this one. */
export function contrastRatio(a: string, b: string): number {
  const [la, lb] = [luminance(a), luminance(b)];
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

// The two inks a mark's own label can use. Neither is pure black/near-white by
// accident: they are the darkest and lightest surfaces the product already
// paints, so a label sitting on a colored mark still belongs to the palette.
const INK_DARK = "#0F1119";
const INK_LIGHT = "#ffffff";

/** The ink that reads best on `bg` -- for text painted directly onto a
 *  data-colored mark, where the background is a ramp color rather than a
 *  theme surface and so cannot be assumed light or dark. */
export function readableInkOn(bg: string): string {
  return contrastRatio(INK_DARK, bg) >= contrastRatio(INK_LIGHT, bg) ? INK_DARK : INK_LIGHT;
}

/** The delay ramp's steps (`--d0`…`--d4` in global.css): each holds the
 *  mean delays from the previous step's `below` up to, not including, its
 *  own. This is the product's one list of delay cuts. Every chart, grid, map
 *  and legend of delay magnitude colours by these steps and labels these
 *  same cuts, so a colour means the same minutes wherever it appears; a
 *  threshold anything else draws (an outline, a band, a larger mark) is read
 *  off this list rather than typed again. Magnitude, never alarm: rust is
 *  kept for the last step, and nothing reaches the alarm red. Early or
 *  negative delays fall in the first step. */
export const DELAY_RAMP_STEPS: readonly { color: string; below: number }[] = [
  { color: "var(--d0)", below: 1.5 },
  { color: "var(--d1)", below: 2.5 },
  { color: "var(--d2)", below: 3.5 },
  { color: "var(--d3)", below: 5 },
  { color: "var(--d4)", below: Infinity },
];

/** The light theme's `--d0`…`--d4`, by the same rule as SEVERE_FALLBACK. */
const DELAY_RAMP_FALLBACKS = ["#90BFBC", "#71B381", "#B1870A", "#AD5F0F", "#9C4438"] as const;

/** The index into `DELAY_RAMP_STEPS` of a delay in minutes. A value that is
 *  not a number lands in the last step, as it never satisfies a `below`. */
export function delayStep(minutes: number): number {
  const i = DELAY_RAMP_STEPS.findIndex((step) => minutes < step.below);
  return i < 0 ? DELAY_RAMP_STEPS.length - 1 : i;
}

/** Where the last, heaviest step begins (5 minutes): the line a view draws
 *  when it marks "heavy" apart from the colour itself. */
export const HEAVY_DELAY_MIN = DELAY_RAMP_STEPS[DELAY_RAMP_STEPS.length - 2].below;

/** The ramp step for a delay in minutes, as a literal `var()` for the DOM. */
export function delayRampVar(minutes: number): string {
  return DELAY_RAMP_STEPS[delayStep(minutes)].color;
}

/** The active theme's five ramp colours as concrete hexes, calm to heavy. A
 *  canvas reads them once per theme rather than per mark per frame:
 *  `getComputedStyle` forces a style recalculation. */
export function delayRampColorsResolved(): string[] {
  return DELAY_RAMP_FALLBACKS.map((fallback, i) => cssColor(`--d${i}`, fallback));
}

/** The ramp step for a delay in minutes, as a concrete hex for MapLibre. */
export function delayRampResolved(minutes: number): string {
  return delayRampColorsResolved()[delayStep(minutes)];
}

/** The colour/cut pairs a MapLibre `step` expression needs after its
 *  `["step", <minutes>]` prefix: `[d0, 1.5, d1, 2.5, d2, 3.5, d3, 5, d4]`, each
 *  colour resolved for the active theme. Spread it rather than assembling the
 *  array by hand, so a map cannot drift from the ramp's cuts. */
export function delayRampStops(): [string, number, string, number, string, number, string, number, string] {
  const [d0, d1, d2, d3, d4] = delayRampColorsResolved();
  const [c1, c2, c3, c4] = DELAY_RAMP_STEPS.map((step) => step.below);
  return [d0, c1, d1, c2, d2, c3, d3, c4, d4];
}
