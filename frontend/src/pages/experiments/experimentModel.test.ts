import { beforeEach, describe, expect, it } from "vitest";
import i18n from "../../i18n";
import { differenceText, shownFigure, withheldReason } from "./experimentModel";
import type { ExperimentCell } from "./experimentsApi";

const LIMITS = { min_coverage_pct: 70, max_ci_half_width_pp: 3, max_clamp_pct: 5 };

function cell(overrides: Partial<ExperimentCell> = {}): ExperimentCell {
  return {
    samples: 420,
    days_observed: 7,
    shown: true,
    reason: "predicted_basis",
    on_time_pct: 95,
    on_time_ci_low: 92.5,
    on_time_ci_high: 96.8,
    on_time_ci_half_width: 2.2,
    avg_delay_min: 0.8,
    avg_delay_ci_low: 0.8,
    avg_delay_ci_high: 0.9,
    observed_trips: 420,
    coverage_planned_trips: 420,
    coverage_pct: 100,
    clamp_pct: 0,
    planned_trips: 420,
    plan_days: 7,
    planned_trips_per_day: 60,
    planned_reason: null,
    service_delivered_pct: null,
    service_delivered_ci_low: null,
    service_delivered_ci_high: null,
    service_delivered_reason: "feed_unverified",
    ...overrides,
  };
}

describe("experimentModel", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("en");
  });

  it("prints a shown figure with its interval", () => {
    expect(shownFigure(cell(), "on_time")).toEqual({ value: "95.0%", interval: { low: "92.5", high: "96.8" } });
    expect(shownFigure(cell(), "planned")).toEqual({ value: "60.0", interval: null });
  });

  it("never prints a withheld figure, even zero", () => {
    const withheld = cell({ shown: false, reason: "no_data", samples: 0, on_time_pct: null, avg_delay_min: null });
    expect(shownFigure(withheld, "on_time")).toBeNull();
    expect(shownFigure(withheld, "avg_delay")).toBeNull();
    expect(shownFigure(cell(), "service_delivered")).toBeNull();
  });

  it("words the reason a figure is withheld", () => {
    const wide = cell({ shown: false, reason: "ci_wide", on_time_pct: null, on_time_ci_low: null, on_time_ci_high: null, on_time_ci_half_width: 17.7 });
    expect(withheldReason(wide, "on_time", LIMITS, i18n.t)).toBe("On-time % interval ±17.7 points (wider than ±3)");
    expect(withheldReason(cell(), "service_delivered", LIMITS, i18n.t)).toBe("The feed's reporting of trips not run is unverified");
    expect(withheldReason(cell({ shown: false, reason: "zero_delay_feed" }), "avg_delay", LIMITS, i18n.t)).toBe(
      "The feed reports zero delay only",
    );
  });

  it("names the route's unsplit plan, not the feed, when coverage cannot be measured for it", () => {
    const unsplit = cell({ shown: false, reason: "coverage_unknown", on_time_pct: null, planned_reason: "route_plan_unknown", coverage_planned_trips: null });
    expect(withheldReason(unsplit, "on_time", LIMITS, i18n.t)).toBe("The plan is not split by route on every day");
    const unreadable = cell({ shown: false, reason: "coverage_unknown", on_time_pct: null, coverage_planned_trips: null, service_delivered_reason: "unreadable" });
    expect(withheldReason(unreadable, "on_time", LIMITS, i18n.t)).toMatch(/could not be read|couldn't be read|unreadable/i);
  });

  it("signs a difference and prints nothing for one not drawn", () => {
    expect(differenceText({ value: 7.5, ci_low: 3.1, ci_high: -0.2, reason: null })).toEqual({
      value: "+7.5",
      interval: { low: "+3.1", high: "-0.2" },
    });
    expect(differenceText({ value: null, ci_low: null, ci_high: null, reason: "cross_operator" })).toBeNull();
  });
});
