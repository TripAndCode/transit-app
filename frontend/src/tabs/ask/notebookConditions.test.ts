import { describe, expect, it } from "vitest";
import i18n from "../../i18n";
import { parseScope } from "../../api/scope";
import { notebookConditions } from "./notebookConditions";

const D = { from: "2026-11-08", to: "2026-12-07" };
const scopeOf = (qs: string) => parseScope(new URLSearchParams(qs), D);
const ctx = (lng: "ja" | "en") => ({ t: i18n.getFixedT(lng), agencyName: "青森市バス", routeLabel: (c: string) => `Route ${c}` });

describe("notebookConditions, the line naming the conditions an analysis runs under", () => {
  it("names the operator, period, days, time and routes, in the order a reader says them", () => {
    expect(notebookConditions(scopeOf(""), ctx("ja"))).toBe(
      "分析は画面上部の条件で実行します。いまは青森市バス、11/8〜12/7、すべての曜日、全時間帯、全系統です。",
    );
  });

  it("joins the conditions with the language's own separator", () => {
    expect(notebookConditions(scopeOf(""), ctx("en"))).toMatch(
      /^Analyses run under the conditions at the top of the screen\. Right now: 青森市バス, [^、]+\.$/,
    );
  });

  it("names a timetable other than all and a picked route", () => {
    const line = notebookConditions(scopeOf("service=平日&routes=J20"), ctx("en"));
    expect(line).toContain("Route J20");
    expect(line).toMatch(/weekday/i);
    expect(line.indexOf("Route J20")).toBeGreaterThan(line.search(/weekday/i));
  });

  it("leaves out the conditions a thread does not store, even when changed on the screen", () => {
    const plain = notebookConditions(scopeOf(""), ctx("en"));
    expect(notebookConditions(scopeOf("late=120&early=60&dir=1&hour=8"), ctx("en"))).toBe(plain);
  });
});
