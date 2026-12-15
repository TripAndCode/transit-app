import { describe, expect, it } from "vitest";
import i18n from "../../i18n";
import { parseScope } from "../../api/scope";
import { barConditions, type BarLayout } from "./barConditions";
import { scopeTokens, type ConditionKey } from "./scopePhrases";

const D = { from: "2026-09-01", to: "2026-09-30" };
const scopeOf = (qs: string) => parseScope(new URLSearchParams(qs), D);
const keys = (l: BarLayout) => l.conditions.map((c) => c.key);
const cond = (l: BarLayout, key: ConditionKey) => l.conditions.find((c) => c.key === key);
const PERIOD_ONLY = { from: true, to: true, dow: false, time_band: false, hour: false, service: false, routes: false, stop: false, dir: false, late: false, early: false };

describe("barConditions", () => {
  it("shows every condition before the screen's first answer", () => {
    const layout = barConditions(scopeOf("dow=weekday"), undefined, D, null);
    expect(keys(layout)).toEqual(["period", "days", "service", "time", "routes", "tolerance"]);
    expect(layout.conditions.every((c) => !c.unused)).toBe(true);
  });

  it("shows the timetable at its default wherever the screen uses it, unchanged", () => {
    const layout = barConditions(scopeOf(""), { from: true, to: true, service: true }, D, null);
    expect(cond(layout, "service")).toEqual({ key: "service", unused: false, changed: false });
  });

  it("hides an unused condition left at its default", () => {
    expect(keys(barConditions(scopeOf(""), PERIOD_ONLY, D, null))).toEqual(["period"]);
  });

  it("greys an unused condition that differs from its default", () => {
    expect(barConditions(scopeOf("dow=weekday&late=120"), PERIOD_ONLY, D, null).conditions).toEqual([
      { key: "period", unused: false, changed: false },
      { key: "days", unused: true, changed: true },
      { key: "tolerance", unused: true, changed: true },
    ]);
  });

  it("judges an unused period only once its default is known", () => {
    const scope = scopeOf("from=2026-04-01&to=2026-04-07");
    const applied = { from: false, to: false };
    expect(cond(barConditions(scope, applied, null, null), "period")).toBeUndefined();
    expect(cond(barConditions(scope, applied, D, null), "period")).toEqual({ key: "period", unused: true, changed: true });
  });

  it("reads the band where the screen bands the day but takes no hour", () => {
    const layout = barConditions(scopeOf("hour=7-9"), { time_band: true, hour: false }, D, null);
    expect(layout.unusedHour).toBe(true);
    expect(layout.shown.hour).toBeNull();
    expect(cond(layout, "time")).toEqual({ key: "time", unused: false, changed: false });
  });

  it("greys the hour where the screen uses neither band nor hour", () => {
    const layout = barConditions(scopeOf("hour=7-9"), PERIOD_ONLY, D, null);
    expect(layout.unusedHour).toBe(false);
    expect(layout.shown.hour).toEqual([7, 9]);
    expect(cond(layout, "time")).toEqual({ key: "time", unused: true, changed: true });
  });

  it("never counts a route page's own route as changed", () => {
    const scope = scopeOf("routes=101");
    const own = barConditions(scope, undefined, D, "101");
    expect(cond(own, "routes")?.changed).toBe(false);
    expect(own.onPageRoute).toBe(true);
    expect(cond(barConditions(scope, undefined, D, "102"), "routes")?.changed).toBe(true);
  });

  it("orders the conditions as the bar does", () => {
    const layout = barConditions(scopeOf("service=%E5%B9%B3%E6%97%A5&stop=S1&dir=0&early=60"), undefined, D, null);
    expect(keys(layout)).toEqual(["period", "days", "service", "time", "routes", "stop", "dir", "tolerance", "early"]);
  });

  it.each(["", "hour=7-9", "service=%E5%B9%B3%E6%97%A5", "routes=101&dow=weekday"])(
    "shows a condition exactly when the scope has a token for it, and the timetable always (%s)",
    (qs) => {
      const scope = scopeOf(qs);
      const ctx = { t: i18n.getFixedT("en"), agencyName: "x", routeLabel: (c: string) => c };
      const tokenKeys = new Set(scopeTokens(scope, ctx).map((tok) => tok.key));
      tokenKeys.delete("agency");
      tokenKeys.add("service");
      expect(keys(barConditions(scope, undefined, D, null)).sort()).toEqual([...tokenKeys].sort());
    },
  );

  it("keeps a locked condition on the bar, neither unused nor changed, whatever the scope holds", () => {
    const LOCKED = new Set<ConditionKey>(["time"]);
    const band = barConditions(scopeOf("time_band=morning"), PERIOD_ONLY, D, null, LOCKED);
    expect(cond(band, "time")).toEqual({ key: "time", unused: false, changed: false, locked: true });
    expect(keys(barConditions(scopeOf(""), PERIOD_ONLY, D, null, LOCKED))).toEqual(["period", "time"]);
  });

  it("notes no unused hour when the time is locked", () => {
    const layout = barConditions(scopeOf("hour=7-9"), { hour: false, time_band: true }, D, null, new Set(["time"]));
    expect(layout.unusedHour).toBe(false);
    expect(cond(layout, "time")?.locked).toBe(true);
  });

  it("keeps the timetable out of the scope's tokens at its default, which saved views and statements name", () => {
    const ctx = { t: i18n.getFixedT("en"), agencyName: "x", routeLabel: (c: string) => c };
    expect(scopeTokens(scopeOf(""), ctx).map((tok) => tok.key)).not.toContain("service");
  });
});
