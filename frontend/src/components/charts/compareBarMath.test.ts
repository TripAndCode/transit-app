import { describe, it, expect } from "vitest";
import i18n from "../../i18n";
import type { CompareSummary } from "../../api/types";
import {
  COMPARE_ROWS_SHOWN,
  axisShare,
  compareAxis,
  deltaFor,
  gapVerdict,
  largestGap,
  orderRows,
  parseCompareRows,
  periodLabel,
  summaryVerdict,
} from "./compareBarMath";

const rows = parseCompareRows([
  ["3", 3.4, "2.7", 0.7, 0.7, 120, 80],
  ["12", 3.8, 3.1, 0.7, 0.7],
  ["885", null, 1.1, "", ""],
  ["2", 2.2, 3.5, 1.3, 1.3],
]);

describe("parseCompareRows", () => {
  it("reads numbers, numeric strings and the sample counts, and keeps an absent half as null", () => {
    expect(rows[0]).toEqual({ route_code: "3", weekday: 3.4, weekend: 2.7, weekday_n: 120, weekend_n: 80 });
    expect(rows[2]).toEqual({ route_code: "885", weekday: null, weekend: 1.1, weekday_n: null, weekend_n: null });
  });
});

describe("orderRows", () => {
  it("sorts by the size of the printed gap, a missing side last, ties by route code", () => {
    expect(orderRows(rows).map((r) => r.route_code)).toEqual(["2", "12", "3", "885"]);
    expect(orderRows(parseCompareRows([["b", 1, 1], ["a", 1, 1]])).map((r) => r.route_code)).toEqual(["a", "b"]);
  });
  it("does not mutate its input", () => {
    const before = rows.map((r) => r.route_code);
    orderRows(rows);
    expect(rows.map((r) => r.route_code)).toEqual(before);
  });
});

describe("deltaFor / gapVerdict", () => {
  it("is weekday minus weekend to the printed tenth, null when either is missing", () => {
    expect(deltaFor(rows[0])).toBe(0.7);
    expect(deltaFor(rows[3])).toBe(-1.3);
    expect(deltaFor(rows[2])).toBeNull();
  });
  it("is 0, never -0, when the printed figures match", () => {
    const d = deltaFor(parseCompareRows([["x", 1.24, 1.2]])[0]);
    expect(Object.is(d, 0)).toBe(true);
  });
  it("names the later side and the size, null for a tie, null for a missing side", () => {
    expect(gapVerdict(rows[0])).toEqual({ later: "weekday", minutes: 0.7 });
    expect(gapVerdict(rows[3])).toEqual({ later: "weekend", minutes: 1.3 });
    expect(gapVerdict(parseCompareRows([["x", 1.24, 1.2]])[0])).toEqual({ later: null, minutes: 0 });
    expect(gapVerdict(rows[2])).toBeNull();
  });
});

describe("compareAxis / axisShare", () => {
  it("starts at zero and ends on a round step above the largest reading", () => {
    const axis = compareAxis(rows);
    expect(axis.low).toBe(0);
    expect(axis.high).toBeGreaterThanOrEqual(3.8);
    expect(axisShare(0, axis)).toBe(0);
    expect(axisShare(axis.high, axis)).toBe(1);
    expect(axisShare(null, axis)).toBeNull();
  });
  it("reaches below zero for a route that runs early, so its dot is not pinned to zero", () => {
    const axis = compareAxis(parseCompareRows([["e", -1.5, 2]]));
    expect(axis.low).toBeLessThan(0);
    expect(axisShare(-1.5, axis)!).toBeGreaterThan(0);
  });
  it("has a usable span when every reading is zero", () => {
    const axis = compareAxis(parseCompareRows([["z", 0, 0]]));
    expect(axis.high).toBeGreaterThan(axis.low);
  });
});

const SUMMARY: CompareSummary = {
  weekday_avg_min: 2.04,
  weekend_avg_min: 2.36,
  weekday_samples: 900,
  weekend_samples: 300,
  weekday_days: 20,
  weekend_days: 8,
  routes: 12,
  weekday_later: 3,
  weekend_later: 8,
  even: 1,
};

describe("summaryVerdict", () => {
  it("reads the two overall means as printed, the way a route's gap is read", () => {
    expect(summaryVerdict(SUMMARY)).toEqual({ later: "weekend", minutes: 0.4 });
    expect(summaryVerdict({ ...SUMMARY, weekday_avg_min: 3.15, weekend_avg_min: 2.1 })).toEqual({ later: "weekday", minutes: 1.1 });
  });
  it("states two means that print the same as no gap", () => {
    expect(summaryVerdict({ ...SUMMARY, weekday_avg_min: 1.12, weekend_avg_min: 1.08 })).toEqual({ later: null, minutes: 0 });
  });
});

describe("largestGap", () => {
  it("is the largest printed gap of any route, whichever side runs later", () => {
    expect(largestGap(rows)).toBe(1.3);
  });
  it("is null when no route has both sides", () => {
    expect(largestGap([])).toBeNull();
    expect(largestGap(parseCompareRows([["885", null, 1.1]]))).toBeNull();
  });
});

describe("periodLabel", () => {
  it("names each side by the agency's day type", () => {
    expect(periodLabel("weekday", i18n.t)).toBe("Weekday");
    expect(periodLabel("weekend", i18n.t)).toBe("Weekend/Holiday");
  });
});

it("lists ten routes before the rest fold", () => {
  expect(COMPARE_ROWS_SHOWN).toBe(10);
});
