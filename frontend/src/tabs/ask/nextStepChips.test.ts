import { describe, it, expect } from "vitest";
import i18n from "../../i18n";
import { askedFrom, buildNextStepChips, type NextStepAction } from "./nextStepChips";

const t = i18n.getFixedT("en");

describe("buildNextStepChips", () => {
  it("returns no chips for a dispatch-free (LLM follow-up) message", () => {
    expect(
      buildNextStepChips({ tool: null, args: null, conditions: null, t }),
    ).toEqual([]);
  });

  it("offers to re-run the same analysis at the morning peak, under the conditions it was answered under", () => {
    const conditions = { dow: "weekday", time_band: "all", service: "all" };
    const chips = buildNextStepChips({ tool: "top_n", args: { n: 5 }, conditions, t });
    const chip = chips.find((c) => c.action.kind === "rerun");
    expect(chip?.action).toEqual({
      kind: "rerun",
      tool: "top_n",
      args: { n: 5 },
      conditions,
      patch: { time_band: "morning" },
      summary: "View morning peak only",
    });
  });

  it("omits the morning-peak chip when already scoped to morning", () => {
    const chips = buildNextStepChips({
      tool: "top_n",
      args: {},
      conditions: { dow: "all", time_band: "morning", service: "all" },
      t,
    });
    expect(chips.some((c) => c.action.kind === "rerun")).toBe(false);
  });

  it("offers the map chip when args carries a route (either 'route' or 'route_code')", () => {
    const withRoute = buildNextStepChips({
      tool: "segment_hotspots",
      args: { route: "A05" },
      conditions: null,
      t,
    });
    expect(withRoute.find((c) => c.action.kind === "map")?.action).toEqual({ kind: "map", route: "A05" });

    const withRouteCode = buildNextStepChips({
      tool: "route_stats",
      args: { route_code: "K12" },
      conditions: null,
      t,
    });
    expect(withRouteCode.find((c) => c.action.kind === "map")?.action).toEqual({ kind: "map", route: "K12" });
  });

  it("omits the map chip when args has no route", () => {
    const chips = buildNextStepChips({ tool: "top_n", args: {}, conditions: null, t });
    expect(chips.some((c) => c.action.kind === "map")).toBe(false);
  });

  it("offers to ask a card's analysis again over the period before, under its other conditions", () => {
    const conditions = { dow: "weekday", time_band: "all", service: "all", from_date: "2026-08-15", to_date: "2026-08-28" };
    const chips = buildNextStepChips({ tool: "top_n", args: { k: 5 }, conditions, t });
    expect(chips.find((c) => c.id === "compare_previous")?.action).toEqual({
      kind: "rerun",
      tool: "top_n",
      args: { k: 5 },
      conditions,
      patch: { from_date: "2026-08-01", to_date: "2026-08-14" },
      summary: "Compare with the period before",
    });
  });

  it("shifts an answer's own dates, which win over its conditions' period", () => {
    const conditions = { dow: "all", from_date: "2026-09-01", to_date: "2026-09-30" };
    const chips = buildNextStepChips({
      tool: "time_series",
      args: { route: "A05", from_date: "2026-08-15", to_date: "2026-08-28" },
      conditions,
      t,
    });
    expect(chips.find((c) => c.id === "compare_previous")?.action).toEqual({
      kind: "rerun",
      tool: "time_series",
      args: { route: "A05", from_date: "2026-08-01", to_date: "2026-08-14" },
      conditions,
      patch: {},
      summary: "Compare with the period before",
    });
  });

  it("moves a longer period back by whole weeks, so the earlier one ends before it starts and keeps its weekdays", () => {
    const conditions = { dow: "all", from_date: "2026-07-01", to_date: "2026-07-30" };
    const chips = buildNextStepChips({ tool: "top_n", args: {}, conditions, t });
    const action = chips.find((c) => c.id === "compare_previous")?.action;
    expect(action).toMatchObject({ patch: { from_date: "2026-05-27", to_date: "2026-06-25" } });
  });

  it("compares a single day with the same weekday a week before", () => {
    const chips = buildNextStepChips({ tool: "top_n", args: {}, conditions: { from_date: "2026-07-01", to_date: "2026-07-01" }, t });
    expect(chips.find((c) => c.id === "compare_previous")?.action).toMatchObject({
      patch: { from_date: "2026-06-24", to_date: "2026-06-24" },
    });
  });

  it("omits the compare-previous chip when the answer records no period", () => {
    const chips = buildNextStepChips({ tool: "top_n", args: {}, conditions: { dow: "weekday" }, t });
    expect(chips.some((c) => c.id === "compare_previous")).toBe(false);
  });

  it("offers a weekly trend again by month, under the conditions it was answered under", () => {
    const conditions = { dow: "weekday", time_band: "all", service: "all" };
    const args = { route_code: "A05", metric: "avg_delay", granularity: "week" };
    const chips = buildNextStepChips({ tool: "trend", args, conditions, t });
    expect(chips.find((c) => c.id === "by_month")?.action).toEqual({
      kind: "rerun",
      tool: "trend",
      args: { ...args, granularity: "month" },
      conditions,
      patch: {},
      summary: "View by month",
    });
    expect(chips.some((c) => c.id === "by_week")).toBe(false);
  });

  it("offers a monthly trend again by week", () => {
    const args = { route_code: "A05", granularity: "month" };
    const chips = buildNextStepChips({ tool: "trend", args, conditions: null, t });
    expect(chips.find((c) => c.id === "by_week")?.action).toMatchObject({
      kind: "rerun",
      args: { route_code: "A05", granularity: "week" },
      summary: "View by week",
    });
    expect(chips.some((c) => c.id === "by_month")).toBe(false);
  });

  it("offers a day-bucketed series by week and by month", () => {
    const chips = buildNextStepChips({ tool: "time_series", args: { route: "A05" }, conditions: null, t });
    expect(chips.filter((c) => c.id.startsWith("by_")).map((c) => c.id)).toEqual(["by_week", "by_month"]);
  });

  it("offers no bucket width for an analysis that is not a series", () => {
    const chips = buildNextStepChips({ tool: "top_n", args: { granularity: "week" }, conditions: null, t });
    expect(chips.some((c) => c.id.startsWith("by_"))).toBe(false);
  });

  it("orders chips: re-runs, map, compare", () => {
    const chips = buildNextStepChips({
      tool: "time_series",
      args: { route: "A05", from_date: "2026-08-15", to_date: "2026-08-28" },
      conditions: { dow: "all", time_band: "all", service: "all" },
      t,
    });
    expect(chips.map((c) => c.id)).toEqual(["morning_peak", "by_week", "by_month", "view_map", "compare_previous"]);
  });

  it("gives every chip a non-empty, verb-phrased label", () => {
    const chips = buildNextStepChips({
      tool: "time_series",
      args: { route: "A05", from_date: "2026-08-15", to_date: "2026-08-28" },
      conditions: null,
      t,
    });
    for (const chip of chips) expect(chip.label.length).toBeGreaterThan(0);
  });
});

describe("askedFrom", () => {
  const rerun: NextStepAction = {
    kind: "rerun", tool: "top_n", args: {}, conditions: null, patch: { time_band: "morning" }, summary: "View morning peak only",
  };
  const compare: NextStepAction = {
    kind: "rerun", tool: "top_n", args: {}, conditions: null, patch: { from_date: "2026-08-01", to_date: "2026-08-14" }, summary: "Compare with the period before",
  };

  it("names a new step by the question it came from and the change", () => {
    expect(askedFrom(rerun, "Which routes ran late?", t)).toMatchObject({ summary: "Which routes ran late? · View morning peak only" });
    expect(askedFrom(compare, "Which routes ran late?", t)).toMatchObject({ summary: "Which routes ran late? · Compare with the period before" });
  });

  it("takes the question's first line, and the change alone when there is no question", () => {
    expect(askedFrom(rerun, "Which routes ran late?\nBy stop", t)).toMatchObject({ summary: "Which routes ran late? · View morning peak only" });
    expect(askedFrom(rerun, "", t)).toEqual(rerun);
  });

  it("leaves an action that starts no step as it is", () => {
    const map: NextStepAction = { kind: "map", route: "A05" };
    expect(askedFrom(map, "Which routes ran late?", t)).toEqual(map);
  });
});
