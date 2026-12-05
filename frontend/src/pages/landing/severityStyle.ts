/** The welcome page's four tiers of a feed's on-time rate and freshness.
 *  They grade a rate, not minutes of delay, so they are not the delay ramp
 *  and carry no minute cuts. */
export type LandingBand = "ok" | "mild" | "moderate" | "severe";

/** Fixture bands add "offline" (a feed with nothing to report). */
export type FixtureBand = LandingBand | "offline";

const OFFLINE_FILL = "#101830";
const OFFLINE_RING = "0 0 0 2px #8C97B5";
const RING = "0 0 0 2px #101830";

// The light theme's `--delay-severe` is a dark rust tuned for white paper and
// falls below 3:1 on the always-dark stage. `--p-rust-50`, the dark theme's
// value for it, never changes with the theme.
const SEVERE_FILL = "var(--p-rust-50)";

/** Each tier's fill on the welcome page's tables. Only `severe` follows the
 *  theme; the other three are fixed fills. */
export const LANDING_BAND_FILL: Readonly<Record<LandingBand, string>> = {
  ok: "#2EA87A",
  mild: "#C99A2E",
  moderate: "#D4622A",
  severe: "var(--delay-severe)",
};

/** The fill a stage dot or marker paints in, for the always-dark observatory
 *  stage and Bus Town panel (never theme-dependent: both stay dark in light
 *  and dark mode alike). */
export function fixtureFill(band: FixtureBand): string {
  if (band === "offline") return OFFLINE_FILL;
  if (band === "severe") return SEVERE_FILL;
  return LANDING_BAND_FILL[band];
}

/** The ring (box-shadow) around a stage dot or marker, same dark-stage-only
 *  scope as `fixtureFill`. */
export function fixtureRing(band: FixtureBand): string {
  return band === "offline" ? OFFLINE_RING : RING;
}
