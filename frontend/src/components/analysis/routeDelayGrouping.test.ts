import { describe, expect, it } from "vitest";
import { DELAY_RAMP_STEPS } from "../../styles/tokens";
import { routeDelayGroups, sortByAvgDesc } from "./routeDelayGrouping";

const row = (code: string, avg: number | null): unknown[] => [code, "all", avg, null, null, 100];
const avgs = (rows: unknown[][]) => rows.map((r) => r[2]);

describe("sortByAvgDesc", () => {
  it("puts the latest average first and a missing one last, without touching its input", () => {
    const rows = [7.09, 4.96, 4.2, 3.0, 2.44, 0, null, 1.2].map((v, i) => row(`r${i}`, v));
    const before = avgs(rows);
    expect(avgs(sortByAvgDesc(rows))).toEqual([7.09, 4.96, 4.2, 3.0, 2.44, 1.2, 0, null]);
    expect(avgs(rows)).toEqual(before);
  });

  it("keeps the API's order between equal averages", () => {
    const rows = [row("y", null), row("b", 3), row("x", null), row("a", 3), row("c", 4)];
    expect(sortByAvgDesc(rows).map((r) => r[0])).toEqual(["c", "b", "a", "y", "x"]);
  });
});

describe("routeDelayGroups", () => {
  it("cuts the sorted rows at the delay ramp's 5, 3.5 and 2.5 minutes, heaviest first", () => {
    const sorted = sortByAvgDesc([7.09, 4.96, 4.2, 3.0, 2.44, 0, null, 1.2].map((v, i) => row(`r${i}`, v)));
    expect(routeDelayGroups(sorted)).toEqual([
      // 4.96 prints as 5.0, so it sits with the rows it reads like.
      { color: DELAY_RAMP_STEPS[4].color, from: 5, to: null, start: 0, end: 2 },
      { color: DELAY_RAMP_STEPS[3].color, from: 3.5, to: 5, start: 2, end: 3 },
      { color: DELAY_RAMP_STEPS[2].color, from: 2.5, to: 3.5, start: 3, end: 4 },
      // A route with no average has nothing to rank it above the lightest.
      { color: DELAY_RAMP_STEPS[1].color, from: null, to: 2.5, start: 4, end: 8 },
    ]);
  });

  it("leaves out a group no route falls in", () => {
    const sorted = sortByAvgDesc([6, 3, 1].map((v, i) => row(`r${i}`, v)));
    expect(routeDelayGroups(sorted).map((g) => g.from)).toEqual([5, 2.5, null]);
  });

  it("has no groups for no rows", () => {
    expect(routeDelayGroups([])).toEqual([]);
  });
});
