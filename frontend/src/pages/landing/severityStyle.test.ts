import { describe, it, expect } from "vitest";
import { fixtureFill, LANDING_BAND_FILL } from "./severityStyle";

describe("fixtureFill", () => {
  it("pins the severe fill to the theme-independent rust primitive, not the per-theme delay-severe token", () => {
    expect(fixtureFill("severe")).not.toBe(LANDING_BAND_FILL.severe);
    expect(fixtureFill("severe")).toBe("var(--p-rust-50)");
  });

  it("reuses the welcome page's band fills for every other band", () => {
    expect(fixtureFill("ok")).toBe(LANDING_BAND_FILL.ok);
    expect(fixtureFill("mild")).toBe(LANDING_BAND_FILL.mild);
    expect(fixtureFill("moderate")).toBe(LANDING_BAND_FILL.moderate);
  });

  it("keeps the on-time-rate tiers off the delay ramp's tokens", () => {
    expect(Object.values(LANDING_BAND_FILL).join(" ")).not.toMatch(/--d\d/);
  });

  it("gives the offline band its own fill, distinct from the delay ramp", () => {
    expect(fixtureFill("offline")).toBe("#101830");
  });
});
