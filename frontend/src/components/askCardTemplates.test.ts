import { afterEach, describe, expect, it } from "vitest";
import i18n from "../i18n";
import { unnamedRouteText } from "../api/useRouteNames";
import { buildCardTemplates, cardArgs, defaultsFor, needsRoute } from "./askCardTemplates";

const routeName = (code: string) =>
  code === "1001_2345" ? "70-3 Asahi Line" : unnamedRouteText(code, i18n.t.bind(i18n));

function summary(id: string, values: Record<string, unknown>) {
  const tpl = buildCardTemplates().find((card) => card.id === id);
  if (!tpl) throw new Error(`no ${id} card`);
  return tpl.buildSummary(values, i18n.t.bind(i18n), routeName);
}

describe("ranking card summaries, which also become the question in the conversation", () => {
  afterEach(async () => {
    await i18n.changeLanguage("en");
  });

  it("reads as a request, naming the service only when one is chosen", () => {
    expect(summary("top_delay", { k: 5, service_type: "all" })).toBe("5 most delayed routes");
    expect(summary("top_delay", { k: 5, service_type: "weekday" })).toBe("5 most delayed routes on weekdays");
    expect(summary("top_delay", { k: 8, service_type: "weekend" })).toBe("8 most delayed routes on weekends and holidays");
    expect(summary("ontime_rank", { k: 5, best_first: "false" })).toBe("5 least on-time routes");
    expect(summary("ontime_rank", { k: 5, best_first: "true" })).toBe("5 most on-time routes");
  });

  it("leaves an all-services ranking unqualified in Japanese too", async () => {
    await i18n.changeLanguage("ja");
    expect(summary("top_delay", { k: 5, service_type: "all" })).toBe("遅延の大きい系統：上位5件"); // i18n-ignore: expected copy
    expect(summary("top_delay", { k: 5, service_type: "weekday" })).toBe("遅延の大きい系統：上位5件（平日）"); // i18n-ignore: expected copy
  });
});

describe("route card summaries", () => {
  afterEach(async () => {
    await i18n.changeLanguage("en");
  });

  const routeCards = buildCardTemplates().flatMap((tpl) =>
    tpl.params.flatMap((p) => (p.kind === "route" ? [[tpl.id, p.name] as const] : [])),
  );

  it.each(routeCards)("%s names the route rather than its route_code", (id, param) => {
    const text = summary(id, { [param]: "1001_2345" });
    expect(text).toContain("70-3 Asahi Line");
    expect(text).not.toContain("1001_2345");
  });

  it.each(routeCards)("%s calls a route known only by its code an unnamed route, without a second noun", async (id, param) => {
    const en = summary(id, { [param]: "9" });
    expect(en).toContain("Unnamed route (ID 9)");
    expect(en).not.toMatch(/Route\s+Unnamed/i);
    await i18n.changeLanguage("ja");
    const ja = summary(id, { [param]: "9" });
    expect(ja).toContain("名称未登録の系統（ID 9）"); // i18n-ignore: expected copy
    expect(ja).not.toMatch(/(路線|系統)\s*名称未登録/); // i18n-ignore: expected copy
  });
});

describe("cardArgs, what a card sends to its tool", () => {
  const card = (id: string) => buildCardTemplates().find((tpl) => tpl.id === id)!;

  it("merges the card's fixed arguments under the chosen values", () => {
    expect(cardArgs(card("top_delay"), { k: 8, service_type: "weekday" })).toEqual({
      metric: "avg_delay",
      k: 8,
      service_type: "weekday",
    });
  });

  it("sends the on-time ranking's order as a boolean", () => {
    expect(cardArgs(card("ontime_rank"), { k: 5, best_first: "true" })).toEqual({ k: 5, best_first: true });
    expect(cardArgs(card("ontime_rank"), defaultsFor(card("ontime_rank")))).toEqual({ k: 5, best_first: false });
  });
});

describe("the landing's order", () => {
  it("lists the cards that run at once before those that need a route", () => {
    const ids = buildCardTemplates().map((tpl) => tpl.id);
    expect(ids).toEqual([
      "top_delay",
      "ontime_rank",
      "route_overview",
      "route_trend",
      "weekday_vs_weekend",
      "stop_hotspots",
      "stop_patterns",
    ]);
    const firstRoute = buildCardTemplates().findIndex(needsRoute);
    expect(buildCardTemplates().slice(firstRoute).every(needsRoute)).toBe(true);
  });
});
