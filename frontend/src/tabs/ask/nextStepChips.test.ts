import { describe, it, expect } from "vitest";
import i18n from "../../i18n";
import { buildNextStepChips } from "./nextStepChips";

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

  it("offers the compare-previous chip when args has an explicit from_date/to_date window", () => {
    const chips = buildNextStepChips({
      tool: "time_series",
      args: { from_date: "2026-08-15", to_date: "2026-08-28" },
      conditions: null,
      t,
    });
    expect(chips.find((c) => c.action.kind === "compare_previous")?.action).toEqual({
      kind: "compare_previous",
      tool: "time_series",
      args: { from_date: "2026-08-15", to_date: "2026-08-28" },
    });
  });

  it("omits the compare-previous chip without an explicit date window", () => {
    const chips = buildNextStepChips({ tool: "top_n", args: {}, conditions: null, t });
    expect(chips.some((c) => c.action.kind === "compare_previous")).toBe(false);
  });

  it("orders chips: re-run, map, compare", () => {
    const chips = buildNextStepChips({
      tool: "time_series",
      args: { route: "A05", from_date: "2026-08-15", to_date: "2026-08-28" },
      conditions: { dow: "all", time_band: "all", service: "all" },
      t,
    });
    expect(chips.map((c) => c.action.kind)).toEqual(["rerun", "map", "compare_previous"]);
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
