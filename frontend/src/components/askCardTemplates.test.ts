import { afterEach, describe, expect, it } from "vitest";
import i18n from "../i18n";
import { unnamedRouteText } from "../api/useRouteNames";
import { buildCardTemplates, cardArgs, cardSubmission, defaultsFor, effectiveRoute, needsRoute, scopedValues } from "./askCardTemplates";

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

  it("reads as a request", () => {
    expect(summary("top_delay", { k: 5 })).toBe("5 most delayed routes");
    expect(summary("top_delay", { k: 8 })).toBe("8 most delayed routes");
    expect(summary("ontime_rank", { k: 5, best_first: false })).toBe("5 least on-time routes");
  });

  it("reads as a request in Japanese too", async () => {
    await i18n.changeLanguage("ja");
    expect(summary("top_delay", { k: 5 })).toBe("遅延の大きい系統：上位5件"); // i18n-ignore: expected copy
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
    expect(cardArgs(card("top_delay"), { k: 8 })).toEqual({ metric: "avg_delay", k: 8 });
  });

  it("leaves the day type to the scope bar: no card sends one of its own", () => {
    for (const tpl of buildCardTemplates()) expect(cardArgs(tpl, defaultsFor(tpl))).not.toHaveProperty("service_type");
  });

  it("runs the rankings on five routes, the on-time one worst first", () => {
    expect(cardArgs(card("top_delay"), defaultsFor(card("top_delay")))).toEqual({ metric: "avg_delay", k: 5 });
    expect(cardArgs(card("ontime_rank"), defaultsFor(card("ontime_rank")))).toEqual({ k: 5, best_first: false });
  });
});

describe("the route an analysis runs on, bounded by the scope bar's routes", () => {
  it("takes the pick as it is when the scope names no route", () => {
    expect(effectiveRoute("J20", [])).toBe("J20");
    expect(effectiveRoute(null, [])).toBeNull();
  });

  it("takes a pick inside the scope", () => {
    expect(effectiveRoute("J20", ["J20", "K01"])).toBe("J20");
  });

  it("drops a pick the scope leaves out, since the analysis would read none of its data", () => {
    expect(effectiveRoute("X99", ["J20", "K01"])).toBeNull();
  });

  it("runs on the scope's one route when it names only one", () => {
    expect(effectiveRoute(null, ["J20"])).toBe("J20");
    expect(effectiveRoute("X99", ["J20"])).toBe("J20");
  });

  it("applies the same bound to a card's route argument, under the name its tool takes", () => {
    const trend = buildCardTemplates().find((tpl) => tpl.id === "route_trend")!;
    expect(scopedValues(trend, { granularity: "week" }, ["J20"])).toEqual({ granularity: "week", route_code: "J20" });
    expect(scopedValues(trend, { granularity: "week", route_code: "X99" }, ["J20", "K01"])).toEqual({ granularity: "week", route_code: null });
    expect(scopedValues(trend, { granularity: "day", route_code: "X99" }, [])).toEqual({ granularity: "day", route_code: "X99" });
  });
});

describe("cardSubmission, one run of a card", () => {
  it("carries the tool, its arguments, and the question the thread shows", () => {
    const top = buildCardTemplates().find((tpl) => tpl.id === "top_delay")!;
    expect(cardSubmission(top, { k: 8 }, i18n.t.bind(i18n), routeName)).toEqual({
      tool: "top_n",
      args: { metric: "avg_delay", k: 8 },
      user_summary: "8 most delayed routes",
    });
  });

  it("names the question by the arguments it sends", () => {
    const card = (id: string) => buildCardTemplates().find((tpl) => tpl.id === id)!;
    expect(cardSubmission(card("top_delay"), {}, i18n.t.bind(i18n), routeName)).toEqual({
      tool: "top_n",
      args: { metric: "avg_delay", k: 5 },
      user_summary: "5 most delayed routes",
    });
    expect(cardSubmission(card("ontime_rank"), {}, i18n.t.bind(i18n), routeName)).toEqual({
      tool: "on_time",
      args: { k: 5, best_first: false },
      user_summary: "5 least on-time routes",
    });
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
