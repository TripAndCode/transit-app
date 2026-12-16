import { describe, expect, it } from "vitest";
import i18n from "../../i18n";
import type { ConvMessage } from "../../api/types";
import { resultConditionTags } from "./resultConditions";

const ctx = (lng: "ja" | "en") => ({ t: i18n.getFixedT(lng), agencyName: "青森市バス", routeLabel: (c: string) => `Route ${c}` });

const THREAD = { dow: "all", time_band: "all", service: "all", from_date: "2026-11-08", to_date: "2026-12-07", routes: [] as string[] };

function answer(over: Partial<ConvMessage>): ConvMessage {
  return {
    id: 1,
    conversation_id: 1,
    role: "assistant",
    content: "",
    tool: "top_n",
    args: {},
    result: null,
    conditions: THREAD,
    created_at: "2026-12-08T00:00:00Z",
    ...over,
  } as ConvMessage;
}

describe("resultConditionTags, the conditions a result was answered under", () => {
  it("names the operator, then the period, days, time and routes in the scope bar's order", () => {
    expect(resultConditionTags(answer({}), ctx("ja"))).toEqual(["青森市バス", "11/8〜12/7", "すべての曜日", "全時間帯", "全系統"]);
  });

  it("takes a card's own dates over the thread's period, as the dispatch did", () => {
    const tags = resultConditionTags(answer({ args: { from_date: "2026-12-01", to_date: "2026-12-07" } }), ctx("ja"));
    expect(tags).toContain("12/1〜12/7");
    expect(tags).not.toContain("11/8〜12/7");
  });

  it("names a timetable other than all and the card's own route", () => {
    const tags = resultConditionTags(answer({ args: { route: "J20" }, conditions: { ...THREAD, service: "平日" } }), ctx("en"));
    expect(tags.at(-1)).toBe("Route J20");
    expect(tags.some((tag) => /weekday/i.test(tag))).toBe(true);
  });

  it("leaves out the period and routes a card saved before they were recorded", () => {
    const tags = resultConditionTags(answer({ conditions: { dow: "all", time_band: "all", service: "all" } }), ctx("ja"));
    expect(tags).toEqual(["青森市バス", "すべての曜日", "全時間帯"]);
  });

  it("names only the operator for a reply no card dispatch answered", () => {
    expect(resultConditionTags(answer({ tool: null, conditions: null }), ctx("ja"))).toEqual(["青森市バス"]);
  });

  it("names nothing before there is an answer", () => {
    expect(resultConditionTags(undefined, ctx("ja"))).toEqual([]);
  });
});
