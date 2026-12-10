import { describe, expect, it } from "vitest";
import i18n from "../../i18n";
import { SCOPE_EXTRAS_NONE, type Scope } from "../../api/scope";
import {
  conditionUsed,
  coverageSentence,
  durationLabel,
  isScopeConditionOff,
  mergeScopeApplied,
  periodDays,
  periodHint,
  scopeTitle,
  scopeTokens,
  suggestedViewName,
  tokenChanged,
} from "./scopePhrases";

const base: Scope = {
  ...SCOPE_EXTRAS_NONE,
  from: "2026-09-01",
  to: "2026-09-28",
  dow: "all",
  time_band: "all",
  service: "all",
  routes: [],
};

const GROUPS: Record<string, string> = { "61": "K37 観光通り線", "62": "K37 観光通り線", "63": "K37 観光通り線", "70": "A1 国道線" };

function tokens(lng: "ja" | "en", scope: Partial<Scope> = {}) {
  const t = i18n.getFixedT(lng);
  return scopeTokens(
    { ...base, ...scope },
    { t, agencyName: "青森市バス", routeLabel: (c) => `R${c}`, routeGroup: (c) => GROUPS[c] },
  );
}
const labels = (lng: "ja" | "en", scope: Partial<Scope> = {}) => tokens(lng, scope).map((tok) => `${tok.key}=${tok.label}`);

describe("scopeTokens", () => {
  it("says the default scope in words, in both languages", () => {
    expect(labels("ja")).toEqual([
      "agency=青森市バス",
      "routes=全系統",
      "period=9/1〜9/28",
      "days=すべての曜日",
      "time=全時間帯",
      "tolerance=5分以内",
    ]);
    expect(labels("en")).toEqual([
      "agency=青森市バス",
      "routes=all routes",
      "period=9/1 – 9/28",
      "days=every day",
      "time=all hours",
      "tolerance=within 5 min",
    ]);
  });

  it("names one route, counts several, and lists weekdays", () => {
    expect(labels("ja", { routes: ["50"] })).toContain("routes=R50");
    expect(labels("en", { routes: ["50", "51"] })).toContain("routes=2 routes");
    expect(labels("ja", { dow: "mon,wed" })).toContain("days=月・水");
  });

  it("names a line picked by name rather than counting its variants", () => {
    expect(labels("ja", { routes: ["61", "62", "63"] })).toContain("routes=K37 観光通り線 (3系統)");
    expect(labels("en", { routes: ["61", "62", "63"] })).toContain("routes=K37 観光通り線 (3 variants)");
    expect(labels("ja", { routes: ["61", "70"] })).toContain("routes=2系統");
  });

  it("says weekdays and weekends as days, not as timetables", () => {
    expect(labels("ja", { dow: "weekend" })).toContain("days=土日");
    expect(labels("en", { dow: "weekend" })).toContain("days=weekends");
    expect(labels("ja", { dow: "weekday" })).toContain("days=平日");
    expect(labels("en", { dow: "weekday" })).toContain("days=weekdays");
  });

  it("says a single hour as that hour", () => {
    expect(labels("ja", { hour: [7, 7] })).toContain("time=7時台");
  });

  it("shows an hour range in place of the band, mapped to the hour field", () => {
    const time = tokens("ja", { hour: [7, 9] }).find((tok) => tok.key === "time");
    expect(time).toEqual({ key: "time", label: "7時〜9時台", field: "hour" });
  });

  it("adds service, stop and direction only when set, in that order", () => {
    expect(tokens("ja").map((tok) => tok.key)).not.toContain("service");
    expect(labels("ja", { service: "平日", stop: "S1", dir: 0 }).slice(5, 8)).toEqual([
      "service=平日ダイヤ",
      "stop=選択した停留所",
      "dir=方面A",
    ]);
  });

  it("names the stop from the static GTFS and shows no id to a reader", () => {
    const t = i18n.getFixedT("en");
    const scope = { ...base, stop: "S1", dir: 0 as const };
    const phrases = { t, agencyName: "A", routeLabel: (c: string) => c, stopName: (id: string) => (id === "S1" ? "Central Station" : undefined) };
    const read = (ctx: object) => scopeTokens(scope, { ...phrases, ...ctx }).filter((tok) => tok.key === "stop" || tok.key === "dir").map((tok) => tok.label);
    expect(read({})).toEqual(["Central Station", "Direction A"]);
    expect(read({ stopName: () => undefined })).toEqual(["selected stop", "Direction A"]);
  });

  it("keeps the ids for an admin as secondary text after the words", () => {
    const t = i18n.getFixedT("en");
    const phrases = { t, agencyName: "A", routeLabel: (c: string) => c, showIds: true, stopName: () => "Central Station" };
    const placed = scopeTokens({ ...base, stop: "S1", dir: 1 }, phrases).filter((tok) => tok.key === "stop" || tok.key === "dir");
    expect(placed.map((tok) => [tok.label, tok.idTag])).toEqual([
      ["Central Station", "(S1)"],
      ["Direction B", "(direction_id 1)"],
    ]);
    expect(scopeTitle({ ...base, stop: "S1" }, phrases)).not.toContain("S1");
  });

  it("adds the early tolerance only when set, after direction and before the late tolerance", () => {
    expect(tokens("ja").map((tok) => tok.key)).not.toContain("early");
    const ja = tokens("ja", { dir: 1, early: 120 });
    expect(ja.map((tok) => tok.key).slice(-3)).toEqual(["dir", "early", "tolerance"]);
    expect(ja.find((tok) => tok.key === "early")).toEqual({ key: "early", label: "早発は2分まで", field: "early" });
    expect(labels("en", { early: 30 })).toContain("early=early by up to 30 s");
    expect(labels("ja", { early: "any", late: 60 }).slice(-2)).toEqual(["early=早発も定時扱い", "tolerance=1分以内"]);
    expect(labels("en", { early: "any" })).toContain("early=any early departure on time");
  });

  it("states the tolerance in minutes or seconds", () => {
    expect(labels("ja", { late: 180 })).toContain("tolerance=3分以内");
    expect(labels("en", { late: 90 })).toContain("tolerance=within 1.5 min");
    expect(labels("ja", { late: 30 })).toContain("tolerance=30秒以内");
  });

  it("writes the year when the period crosses one", () => {
    expect(labels("ja", { from: "2025-12-30", to: "2026-01-05" })).toContain("period=2025/12/30〜2026/1/5");
  });

  it("maps each token to the field scope_applied reports", () => {
    expect(
      Object.fromEntries(tokens("ja", { service: "平日", stop: "S1", dir: 1 }).map((tok) => [tok.key, tok.field])),
    ).toEqual({
      agency: null,
      routes: "routes",
      period: "from",
      days: "dow",
      time: "time_band",
      service: "service",
      stop: "stop",
      dir: "dir",
      tolerance: "late",
    });
  });
});

describe("scopeTitle", () => {
  it("joins the conditions for a saved-analysis title", () => {
    const t = i18n.getFixedT("ja");
    expect(scopeTitle({ ...base, routes: ["50"] }, { t, agencyName: "x", routeLabel: (c) => `R${c}` })).toBe(
      "R50・9/1〜9/28・すべての曜日・全時間帯・5分以内",
    );
  });
});

describe("periodDays", () => {
  it("counts both ends of the period", () => {
    expect(periodDays(base)).toBe(28);
    expect(periodDays({ from: "2026-09-16", to: "2026-09-16" })).toBe(1);
    expect(periodDays({ from: "2026-12-30", to: "2027-01-02" })).toBe(4);
  });
});

describe("tokenChanged", () => {
  const period = { from: "2026-09-01", to: "2026-09-28" };
  const changed = (scope: Partial<Scope>, p: { from: string; to: string } | null = period) =>
    tokens("en", scope)
      .filter((tok) => tokenChanged(tok.key, { ...base, ...scope }, p))
      .map((tok) => tok.key);

  it("marks nothing at the defaults", () => {
    expect(changed({})).toEqual([]);
  });

  it("marks each condition that differs from what a reset gives back", () => {
    expect(changed({ routes: ["50"], dow: "weekday", time_band: "morning" })).toEqual(["routes", "days", "time"]);
    expect(changed({ hour: [7, 9] })).toEqual(["time"]);
    expect(changed({ from: "2026-09-10" })).toEqual(["period"]);
  });

  it("marks the optional conditions whenever they show, since they show only when set", () => {
    expect(changed({ service: "平日", stop: "S1", dir: 0, early: 60 })).toEqual(["service", "stop", "dir", "early"]);
  });

  it("marks a tolerance only when it differs from the one the server applies by default", () => {
    expect(changed({ late: 300 })).toEqual([]);
    expect(changed({ late: 60 })).toEqual(["tolerance"]);
    expect(changed({ late: 180 })).toEqual(["tolerance"]);
  });

  it("leaves the period unmarked while the default period is unknown", () => {
    expect(changed({ from: "2026-09-10" }, null)).toEqual([]);
  });
});

describe("suggestedViewName", () => {
  const period = { from: "2026-09-01", to: "2026-09-28" };
  const ctx = (lng: "ja" | "en") => ({ t: i18n.getFixedT(lng), agencyName: "x", routeLabel: (c: string) => `R${c}` });

  it("names a view after the conditions it changes", () => {
    expect(suggestedViewName({ ...base, dow: "weekday", time_band: "morning" }, ctx("ja"), period)).toBe(
      "平日・朝(05-09)",
    );
  });

  it("falls back to the routes and the period when nothing is changed", () => {
    expect(suggestedViewName(base, ctx("ja"), period)).toBe("全系統・9/1〜9/28");
    expect(suggestedViewName(base, ctx("en"), period)).toBe("all routes, 9/1 – 9/28");
  });
});

describe("isScopeConditionOff", () => {
  const token = (scope: Partial<Scope>, key: string) => tokens("en", scope).find((tok) => tok.key === key)!;

  it("marks a set condition the screen's data reports it did not use", () => {
    const scope = { ...base, time_band: "morning" } as Scope;
    expect(isScopeConditionOff(token(scope, "time"), scope, { time_band: false })).toBe(true);
  });

  it("leaves a condition alone when it was used, when nothing is reported, or when it is at its default", () => {
    const scope = { ...base, time_band: "morning" } as Scope;
    expect(isScopeConditionOff(token(scope, "time"), scope, { time_band: true })).toBe(false);
    expect(isScopeConditionOff(token(scope, "time"), scope, undefined)).toBe(false);
    expect(isScopeConditionOff(token(base, "time"), base, { time_band: false })).toBe(false);
    expect(isScopeConditionOff(token(base, "agency"), base, { time_band: false })).toBe(false);
  });
});

describe("conditionUsed", () => {
  it("counts every condition used while the screen has said nothing", () => {
    expect(conditionUsed("days", undefined)).toBe(true);
    expect(conditionUsed("stop", null)).toBe(true);
  });

  it("drops a condition only when every field its control sets went unused", () => {
    expect(conditionUsed("days", { dow: false, service: true })).toBe(true);
    expect(conditionUsed("days", { dow: false, service: false })).toBe(false);
    expect(conditionUsed("time", { time_band: false, hour: true })).toBe(true);
    expect(conditionUsed("time", { time_band: false, hour: false })).toBe(false);
    expect(conditionUsed("period", { from: false, to: false })).toBe(false);
    expect(conditionUsed("tolerance", { late: false })).toBe(false);
  });

  it("counts a field the screen did not report on as used", () => {
    expect(conditionUsed("routes", { dow: false })).toBe(true);
  });
});

describe("durationLabel", () => {
  it("prints a span the way the scope bar does, seconds under a minute and else minutes to a tenth, its figure held to its unit", () => {
    const en = i18n.getFixedT("en");
    const ja = i18n.getFixedT("ja");
    expect([45, 60, 90, 300].map((sec) => durationLabel(sec, en))).toEqual(["45\u00a0s", "1\u00a0min", "1.5\u00a0min", "5\u00a0min"]);
    expect([45, 60, 90, 300].map((sec) => durationLabel(sec, ja))).toEqual(["45秒", "1分", "1.5分", "5分"]);
  });
});

describe("mergeScopeApplied", () => {
  it("counts a condition as used when any section used it", () => {
    expect(mergeScopeApplied({ late: false, stop: false, routes: true }, { late: true, stop: false })).toEqual({
      late: true,
      stop: false,
      routes: true,
    });
  });

  it("knows nothing until every section has answered", () => {
    expect(mergeScopeApplied({ late: false }, undefined)).toBeUndefined();
  });
});

type Coverage = Parameters<typeof coverageSentence>[0];

/** Every day of the period not listed in `missing` or `pending` is observed. */
function coverage(from: string, to: string, missing: string[], pending: string[] = []): Coverage {
  const days = periodDays({ from, to });
  const unobserved = new Set([...missing, ...pending]);
  const observed: string[] = [];
  for (let i = 0; i < days; i++) {
    const day = new Date(Date.parse(`${from}T00:00:00Z`) + i * 86_400_000).toISOString().slice(0, 10);
    if (!unobserved.has(day)) observed.push(day);
  }
  return {
    days,
    observed_days: observed.length,
    first_observed: observed[0] ?? null,
    last_observed: observed.at(-1) ?? null,
    missing,
    pending,
    ctx: { from, to },
  };
}

const NOV = { from: "2026-11-01", to: "2026-11-30" };
const novDays = (n: number) => Array.from({ length: n }, (_, i) => `2026-11-${String(i + 1).padStart(2, "0")}`);
const sentence = (lng: "ja" | "en", cov: Coverage, period = NOV) => coverageSentence(cov, period, i18n.getFixedT(lng));

describe("coverageSentence", () => {
  it("says nothing when the feed holds data on every day", () => {
    expect(sentence("ja", coverage(NOV.from, NOV.to, []))).toBeNull();
  });

  it("names the observed span and collapses consecutive missing days into runs", () => {
    const cov = coverage(NOV.from, NOV.to, ["2026-11-01", "2026-11-02", "2026-11-15"]);
    expect(sentence("ja", cov)).toBe("観測があるのは27日（11/3〜11/30）です。11/1〜11/2、11/15はデータがありません。");
    expect(sentence("en", cov)).toBe("Observed on 27 days (11/3 – 11/30). No data on 11/1 – 11/2, 11/15.");
  });

  it("names three runs and counts the remaining days, not the remaining runs", () => {
    const missing = ["2026-11-01", "2026-11-03", "2026-11-05", "2026-11-06", "2026-11-08", "2026-11-10", "2026-11-11", "2026-11-12"];
    const cov = coverage(NOV.from, NOV.to, missing);
    expect(sentence("ja", cov)).toBe("観測があるのは22日（11/2〜11/30）です。11/1、11/3、11/5〜11/6ほか4日はデータがありません。");
    expect(sentence("en", cov)).toBe("Observed on 22 days (11/2 – 11/30). No data on 11/1, 11/3, 11/5 – 11/6 and 4 more days.");
  });

  it("names a single observed day as one date", () => {
    const cov = coverage(NOV.from, NOV.to, novDays(29));
    expect(sentence("ja", cov)).toBe("観測があるのは1日（11/30）です。11/1〜11/29はデータがありません。");
    expect(sentence("en", cov)).toBe("Observed on 1 day (11/30). No data on 11/1 – 11/29.");
  });

  it("says the period holds no data when no day is observed", () => {
    const cov = coverage(NOV.from, NOV.to, novDays(30));
    expect(sentence("ja", cov)).toBe("この期間はデータがありません。");
    expect(sentence("en", cov)).toBe("No data in this period.");
  });

  it("says which days are not in yet, apart from the missing ones", () => {
    const period = { from: "2026-12-01", to: "2026-12-11" };
    const cov = coverage(period.from, period.to, [], ["2026-12-11"]);
    expect(sentence("ja", cov, period)).toBe("観測があるのは10日（12/1〜12/10）です。12/11は集計前です。");
    expect(sentence("en", cov, period)).toBe("Observed on 10 days (12/1 – 12/10). Data for 12/11 is not in yet.");
  });

  it("keeps the missing days apart from the pending ones when none is observed", () => {
    const period = { from: "2026-12-09", to: "2026-12-11" };
    const cov = coverage(period.from, period.to, ["2026-12-09", "2026-12-10"], ["2026-12-11"]);
    expect(sentence("ja", cov, period)).toBe("12/9〜12/10はデータがありません。12/11は集計前です。");
  });

  it("counts the period's days after the answered span as not in yet", () => {
    const period = { from: "2026-12-01", to: "2026-12-20" };
    const cov = coverage(period.from, "2026-12-11", [], ["2026-12-11"]);
    expect(sentence("ja", cov, period)).toBe("観測があるのは10日（12/1〜12/10）です。12/11〜12/20は集計前です。");
  });

  it("says nothing about a span that starts elsewhere than the period", () => {
    expect(sentence("ja", coverage("2026-11-02", NOV.to, ["2026-11-08"]))).toBeNull();
  });

  it("writes years when the period crosses one", () => {
    const period = { from: "2026-12-20", to: "2027-01-10" };
    const cov = coverage(period.from, period.to, ["2026-12-31", "2027-01-01"]);
    expect(sentence("ja", cov, period)).toBe(
      "観測があるのは20日（2026/12/20〜2027/1/10）です。2026/12/31〜2027/1/1はデータがありません。",
    );
  });
});

describe("periodHint", () => {
  it("is the period's length while coverage is unknown or full", () => {
    expect(periodHint(NOV, undefined, i18n.getFixedT("en"))).toBe("30 days");
    expect(periodHint(NOV, coverage(NOV.from, NOV.to, []), i18n.getFixedT("ja"))).toBe("30日");
  });

  it("adds how many of those days hold data when some do not", () => {
    const cov = coverage(NOV.from, NOV.to, ["2026-11-08", "2026-11-09"]);
    expect(periodHint(NOV, cov, i18n.getFixedT("ja"))).toBe("30日・観測28日");
    expect(periodHint(NOV, cov, i18n.getFixedT("en"))).toBe("30 days, 28 observed");
  });

  it("reads the observed count against the whole period when the answer covers less of it", () => {
    const period = { from: "2026-12-01", to: "2026-12-20" };
    const cov = coverage(period.from, "2026-12-11", [], ["2026-12-11"]);
    expect(periodHint(period, cov, i18n.getFixedT("ja"))).toBe("20日・観測10日");
  });

  it("is the period's length alone when the answer starts elsewhere", () => {
    const cov = coverage("2026-11-02", NOV.to, ["2026-11-08"]);
    expect(periodHint(NOV, cov, i18n.getFixedT("ja"))).toBe("30日");
  });
});
