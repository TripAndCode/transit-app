import { beforeAll, describe, expect, it } from "vitest";
import i18n from "../i18n";
import { buildRouteNames } from "../api/useRouteNames";
import type { Route } from "../api/types";
import { routeRowFor, routeRows } from "./paletteRoutes";

beforeAll(async () => {
  await i18n.changeLanguage("ja");
});

const t = i18n.t.bind(i18n);

function route(code: string, fields: Partial<Route>): Route {
  return { route_id: code, route_short_name: null, route_long_name: null, route_code: code, trip_headsigns: [], ...fields };
}

function rows(routes: Route[], query: string) {
  return routeRows(routes, buildRouteNames(routes, t), query, t);
}

describe("routeRows", () => {
  it("ranks a route named by the query above one that only runs to it", () => {
    const routes = [
      route("1", { route_short_name: "K1", route_long_name: "市内線", origin_name: "青森駅", destination_name: "観光物産館" }),
      route("2", { route_short_name: "K30", route_long_name: "観光通り線", origin_name: "青森駅", destination_name: "モヤヒルズ" }),
    ];
    expect(rows(routes, "観光").map((r) => r.label)).toEqual(["K30 観光通り線", "K1 市内線"]);
  });

  it("says a destination-only match is a destination, and covers only that variant", () => {
    const routes = [
      route("1", { route_short_name: "K1", route_long_name: "市内線", origin_name: "青森駅", destination_name: "観光物産館" }),
      route("2", { route_short_name: "K1", route_long_name: "市内線", origin_name: "青森駅", destination_name: "浪館" }),
    ];
    const [row] = rows(routes, "観光");
    expect(row).toMatchObject({ codes: ["1"], label: "K1 市内線", sublabel: "行き先：観光物産館" });
    expect(row.badge).toBeUndefined();
  });

  it("says an origin match is an origin", () => {
    const routes = [route("1", { route_short_name: "K1", route_long_name: "市内線", origin_name: "観光物産館", destination_name: "青森駅" })];
    expect(rows(routes, "観光")[0].sublabel).toBe("始点：観光物産館");
  });

  it("finds a route by the place it runs via, and says so", () => {
    const routes = [route("1", { route_short_name: "K1", route_long_name: "市内線", origin_name: "青森駅", via_name: "県庁前", destination_name: "浪館" })];
    expect(rows(routes, "県庁")[0]).toMatchObject({ codes: ["1"], sublabel: "経由：県庁前" });
  });

  it("finds a route by its whole route code, and only its whole code", () => {
    const routes = [route("905", { route_short_name: "K30", route_long_name: "観光通り線" })];
    expect(rows(routes, "905")[0]).toMatchObject({ codes: ["905"], sublabel: "系統コード：905" });
    expect(rows(routes, "90")).toEqual([]);
  });

  it("counts a headsign as a destination", () => {
    const routes = [route("1", { route_short_name: "K1", route_long_name: "市内線", trip_headsigns: ["観光物産館行"] })];
    expect(rows(routes, "観光")[0].sublabel).toBe("行き先：観光物産館行");
  });

  it("does not find a destination that only holds the query's letters scattered", () => {
    const routes = [route("1", { route_short_name: "K1", route_long_name: "市内線", origin_name: "青森駅", destination_name: "観音寺光町" })];
    expect(rows(routes, "観光")).toEqual([]);
  });

  it("merges variants that share a destination, naming it and how many origins there are", () => {
    const routes = ["新町", "古川", "浜田"].map((from, i) =>
      route(String(i + 1), { route_short_name: "K31", route_long_name: "観光通り線", origin_name: from, destination_name: "青森公立大学前" }),
    );
    expect(rows(routes, "観光")).toEqual([
      expect.objectContaining({ codes: ["1", "2", "3"], label: "K31 観光通り線", sublabel: "青森公立大学前 行き", badge: "始点の違う3通り" }),
    ]);
  });

  it("merges variants that share an origin, listing where they go", () => {
    const routes = ["流通団地", "南部工業団地"].map((to, i) =>
      route(String(i + 1), { route_short_name: "K38", route_long_name: "観光通り線", origin_name: "青森駅", destination_name: to }),
    );
    expect(rows(routes, "観光")[0]).toMatchObject({
      codes: ["1", "2"],
      sublabel: "青森駅 → 流通団地、南部工業団地",
      badge: "行き先の違う2通り",
    });
  });

  it("only counts the variants of a merged row that share nothing it can name", () => {
    const routes = [
      route("111", { route_short_name: "12", route_long_name: "12号線" }),
      route("222", { route_short_name: "12", route_long_name: "12号線" }),
    ];
    const [row] = rows(routes, "号線");
    expect(row).toMatchObject({ codes: ["111", "222"], label: "12号線", badge: "2通り" });
    expect(row.sublabel).toBeUndefined();
  });

  it("names the terminals of variants that run the same way", () => {
    const routes = ["1", "2"].map((code) =>
      route(code, { route_short_name: "12", route_long_name: "12号線", origin_name: "駅前", destination_name: "団地" }),
    );
    expect(rows(routes, "12")[0]).toMatchObject({ codes: ["1", "2"], sublabel: "駅前 → 団地", badge: "2通り" });
  });

  it("never treats a loop as sharing a destination", () => {
    const routes = [
      route("1", { route_short_name: "C", route_long_name: "循環線", origin_name: "駅前", is_loop: true }),
      route("2", { route_short_name: "C", route_long_name: "循環線", origin_name: "団地", is_loop: true }),
    ];
    const [row] = rows(routes, "循環");
    expect(row.badge).toBe("2通り");
    expect(row.sublabel).toBeUndefined();
  });

  it("never says variants that run both ways are bound for one end", () => {
    const sharedEnd = ["駅前", "団地"].map((from, i) =>
      route(String(i + 1), { route_short_name: "B1", route_long_name: "往復線", origin_name: from, destination_name: "港", bidirectional: true }),
    );
    const sharedStart = ["港", "団地"].map((to, i) =>
      route(String(i + 1), { route_short_name: "B1", route_long_name: "往復線", origin_name: "駅前", destination_name: to, bidirectional: true }),
    );
    for (const routes of [sharedEnd, sharedStart]) {
      const [row] = rows(routes, "往復");
      expect(row.badge).toBe("2通り");
      expect(row.sublabel).toBeUndefined();
    }
  });

  it("names the ends of variants that all run both ways between them", () => {
    const routes = ["1", "2"].map((code) =>
      route(code, { route_short_name: "B1", route_long_name: "往復線", origin_name: "駅前", destination_name: "港", bidirectional: true }),
    );
    expect(rows(routes, "往復")[0]).toMatchObject({ sublabel: "駅前 ⇄ 港", badge: "2通り" });
  });

  it("gives a single variant where it runs", () => {
    const routes = [route("1", { route_short_name: "K30", route_long_name: "観光通り線", origin_name: "青森駅", destination_name: "モヤヒルズ" })];
    expect(rows(routes, "観光")[0]).toEqual(
      expect.objectContaining({ codes: ["1"], label: "K30 観光通り線", sublabel: "青森駅 → モヤヒルズ" }),
    );
    expect(rows(routes, "観光")[0].badge).toBeUndefined();
  });

  it("keeps one row when the query names a line and another variant's destination", () => {
    const routes = [
      route("1", { route_short_name: "K30", route_long_name: "観光通り線", origin_name: "青森駅", destination_name: "モヤヒルズ" }),
      route("2", { route_short_name: "K30", route_long_name: "観光通り線", origin_name: "青森駅", destination_name: "観光物産館" }),
    ];
    const result = rows(routes, "観光");
    expect(result).toHaveLength(1);
    expect(result[0].codes).toEqual(["1", "2"]);
    expect(result[0].sublabel).toBe("青森駅 → モヤヒルズ、観光物産館");
  });

  it("lists a route the feed names nothing for under its code", () => {
    const routes = [route("905", { route_id: "905", destination_name: "観光物産館" })];
    const [row] = rows(routes, "観光");
    expect(row.codes).toEqual(["905"]);
    expect(row.label).toContain("905");
  });

  it("matches full-width digits and letters as their half-width forms", () => {
    const routes = [route("1", { route_short_name: "K30", route_long_name: "観光通り線", origin_name: "青森駅", destination_name: "第２団地" })];
    expect(rows(routes, "ｋ３０").map((r) => r.codes)).toEqual([["1"]]);
    expect(rows(routes, "第2").map((r) => r.sublabel)).toEqual(["行き先：第２団地"]);
  });

  it("skips routes without a route_code", () => {
    const routes = [route("1", { route_code: null, route_short_name: "K30", route_long_name: "観光通り線" })];
    expect(rows(routes, "観光")).toEqual([]);
  });
});

describe("routeRowFor", () => {
  const routes = [
    route("111", { route_short_name: "12", route_long_name: "12号線" }),
    route("222", { route_short_name: "12", route_long_name: "12号線" }),
  ];
  const names = buildRouteNames(routes, t);

  it("rebuilds a remembered row from its codes", () => {
    expect(routeRowFor(["111", "222"], routes, names, t)).toMatchObject({ codes: ["111", "222"], label: "12号線", badge: "2通り" });
  });

  it("keeps the codes still in the feed", () => {
    expect(routeRowFor(["111", "999"], routes, names, t)).toMatchObject({ codes: ["111"], label: "12号線" });
  });

  it("drops a row none of whose codes are left", () => {
    expect(routeRowFor(["999"], routes, names, t)).toBeNull();
  });
});
