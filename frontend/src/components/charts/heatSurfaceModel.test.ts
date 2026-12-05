import { describe, it, expect } from "vitest";
import { DOWS, HOURS, SURFACE_DIM, THIN_OPACITY, bandSurface, bandThin, emptySurface, heatSurfaceDimRules, observedProfile, observedSurface, ringFor, surfaceHasData, worstHour } from "./heatSurfaceModel";
import { LOW_CONFIDENCE_SAMPLES } from "../../api/types";

describe("observedSurface", () => {
  it("pools cells of the same weekday and hour, weighted by samples", () => {
    // 2026-10-05 and 2026-10-12 are Mondays.
    const s = observedSurface([
      { date: "2026-10-05", hour: 8, avg_min: 2, samples: 10 },
      { date: "2026-10-12", hour: 8, avg_min: 4, samples: 30 },
      { date: "2026-10-11", hour: 8, avg_min: 1, samples: 5 }, // Sunday
    ]);
    expect(s[0][8]).toBeCloseTo(3.5, 6);
    expect(s[6][8]).toBe(1);
    expect(s[0][9]).toBeNull();
    expect(surfaceHasData(s)).toBe(true);
  });
  it("prefers the exact raw-seconds total when the cell carries it", () => {
    const s = observedSurface([{ date: "2026-10-05", hour: 8, avg_min: 2, samples: 10, sum_delay_sec: 1800 }]);
    expect(s[0][8]).toBe(3);
  });
  it("ignores empty cells and hours before the day", () => {
    const s = observedSurface([
      { date: "2026-10-05", hour: 8, avg_min: null, samples: 0 },
      { date: "2026-10-05", hour: 9, avg_min: 2, samples: 0 },
      { date: "2026-10-05", hour: -1, avg_min: 2, samples: 10 },
    ]);
    expect(s[0][8]).toBeNull();
    expect(s[0][9]).toBeNull();
    expect(s[0]).toHaveLength(HOURS);
    expect(surfaceHasData(s)).toBe(false);
  });
  it("runs on past 23 to an hour after midnight on the service day's clock", () => {
    const s = observedSurface([
      { date: "2026-10-05", hour: 8, avg_min: 2, samples: 10 },
      { date: "2026-10-05", hour: 25, avg_min: 4, samples: 10 },
    ]);
    expect(s.every((row) => row.length === 26)).toBe(true);
    expect(s[0][25]).toBe(4);
    expect(s[0][24]).toBeNull();
  });
});

describe("bandSurface past midnight", () => {
  it("draws an hour after midnight with its clock hour's band", () => {
    const observed = observedSurface([{ date: "2026-10-05", hour: 24, avg_min: 4, samples: 10 }]);
    const s = bandSurface([{ dow: 1, band: "late_night", expected_avg_min: 3 }], observed);
    expect(s[0]).toHaveLength(25);
    expect(s[0][24]).toBe(3);
  });
});

describe("observedProfile thin cells", () => {
  it("marks a weekday-hour pooled from fewer than the low-confidence floor of samples", () => {
    const { thin } = observedProfile([
      { date: "2026-10-05", hour: 8, avg_min: 2, samples: 10 },
      { date: "2026-10-12", hour: 8, avg_min: 2, samples: 10 },
      { date: "2026-10-05", hour: 9, avg_min: 2, samples: 40 },
    ]);
    expect(thin[0][8]).toBe(true);
    expect(thin[0][9]).toBe(false);
    expect(thin[0][10]).toBe(false);
  });
});

describe("bandSurface", () => {
  const observed = observedSurface([6, 8, 20, 22].map((hour) => ({ date: "2026-10-05", hour, avg_min: 1, samples: 40 })));
  it("draws a band's average across the band's hours that were observed", () => {
    // Bands come from api/timeBands.ts: morning is 05-09, night 20-24.
    const s = bandSurface([{ dow: 1, band: "morning", expected_avg_min: 3 }, { dow: 1, band: "night", expected_avg_min: 1 }], observed);
    expect(s[0][6]).toBe(3);
    expect(s[0][8]).toBe(3);
    expect(s[0][20]).toBe(1);
    expect(s[0][22]).toBe(1);
  });
  it("leaves an hour no trip ran in empty, as the hourly profile does", () => {
    const s = bandSurface([{ dow: 1, band: "morning", expected_avg_min: 3 }], observed);
    expect(s[0][7]).toBeNull();
    expect(s[0][5]).toBeNull();
    expect(s[0][9]).toBeNull();
  });
  it("skips cells without a value or outside the week", () => {
    const s = bandSurface([{ dow: 1, band: "morning", expected_avg_min: null }, { dow: 8, band: "morning", expected_avg_min: 2 }], observed);
    expect(surfaceHasData(s)).toBe(false);
  });
  it("carries a band's low confidence onto its observed hours only", () => {
    const tuesday = observedSurface([{ date: "2026-10-06", hour: 6, avg_min: 1, samples: 40 }]);
    const thin = bandThin([{ dow: 2, band: "morning", expected_avg_min: 2, low_confidence: true }], tuesday);
    expect(thin[1][6]).toBe(true);
    expect(thin[1][7]).toBe(false); // in the band, but nothing ran: empty, not faint
    expect(thin[1][9]).toBe(false);
  });
  it("rests a thin cell above the hover dim, so a hover still narrows the surface", () => {
    expect(THIN_OPACITY).toBeGreaterThan(SURFACE_DIM);
  });
});

describe("ringFor", () => {
  it("rings the ramp's two heaviest steps, nothing for a quiet or empty cell", () => {
    expect(ringFor(null)).toBe("0px");
    expect(ringFor(3.4)).toBe("0px");
    expect(ringFor(3.5)).toBe("1px");
    expect(ringFor(4.9)).toBe("1px");
    expect(ringFor(5)).toBe("2px");
  });
});

describe("heatSurfaceDimRules", () => {
  it("emits one rule per (hour, weekday) that dims every cell in neither that column nor that row", () => {
    const css = heatSurfaceDimRules();
    // The lowest of the surface's own dim, a linked chart's dim and the cell's
    // resting opacity, so neither dim can brighten a thin cell or the other.
    const rule = "{opacity:min(var(--focus-dim),var(--mark-opacity),.55)}";
    expect(css.split(rule).length - 1).toBe(HOURS * DOWS);
    expect(css).toContain(`.heat-surface[data-focus-hour="8"][data-focus-dow="1"] .heat-surface__cell:not([data-hour="8"]):not([data-dow="1"])${rule}`);
    expect(SURFACE_DIM).toBe(0.55);
    expect(css).not.toMatch(/transition|width|height/);
  });
  it("emptySurface is 7 × 24 nulls", () => {
    const s = emptySurface();
    expect(s).toHaveLength(7);
    expect(s.every((row) => row.length === 24 && row.every((v) => v === null))).toBe(true);
  });
});

describe("worstHour", () => {
  it("names the weekday and hour with the highest pooled delay", () => {
    const cells = [
      { date: "2026-10-09", hour: 18, avg_min: 8.5, samples: 400 }, // Fri
      { date: "2026-10-09", hour: 17, avg_min: 6.0, samples: 400 },
      { date: "2026-10-05", hour: 8, avg_min: 7.0, samples: 400 }, // Mon
    ];
    expect(worstHour(observedProfile(cells))).toEqual({ dow: 5, hour: 18, avg_min: 8.5 });
  });
  it("passes over an hour too few observations back, as the band headline does", () => {
    const cells = [
      { date: "2026-10-09", hour: 3, avg_min: 40, samples: LOW_CONFIDENCE_SAMPLES - 1 },
      { date: "2026-10-09", hour: 18, avg_min: 8.5, samples: 400 },
    ];
    expect(worstHour(observedProfile(cells))).toEqual({ dow: 5, hour: 18, avg_min: 8.5 });
  });
  it("has nothing to name when every hour is thin or empty", () => {
    expect(worstHour(observedProfile([{ date: "2026-10-09", hour: 3, avg_min: 4, samples: 2 }]))).toBeNull();
    expect(worstHour(observedProfile([]))).toBeNull();
  });
});

