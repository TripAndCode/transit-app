import { describe, it, expect, beforeAll, afterAll } from "vitest";
import i18n from ".";

describe("English pluralization", () => {
  beforeAll(async () => await i18n.changeLanguage("en"));
  afterAll(async () => await i18n.changeLanguage("ja"));

  it("overview.routes_to_check.see_all uses the singular noun for count=1", () => {
    expect(i18n.t("overview.routes_to_check.see_all", { count: 1 })).toBe("See the 1 route →");
    expect(i18n.t("overview.routes_to_check.see_all", { count: 2 })).toBe("See all 2 routes →");
  });

  it("filters.routes.variant_count uses the singular noun for count=1", () => {
    expect(i18n.t("filters.routes.variant_count", { count: 1 })).toBe("(1 variant)");
    expect(i18n.t("filters.routes.variant_count", { count: 2 })).toBe("(2 variants)");
  });

  it("overview.concentration_legend uses the singular noun for count=1", () => {
    const of = { pct: 40, total: 9, min: 100 };
    expect(i18n.t("overview.concentration_legend", { count: 1, ...of })).toBe(
      "Of the delay on all 9 routes, including those observed fewer than 100 times, the top 1 route carries 40%.",
    );
    expect(i18n.t("overview.concentration_legend", { count: 2, ...of })).toBe(
      "Of the delay on all 9 routes, including those observed fewer than 100 times, the top 2 routes carry 40%.",
    );
  });

  it("overview.concentration_rest uses the singular noun for count=1", () => {
    expect(i18n.t("overview.concentration_rest", { count: 1, rest: 5 })).toBe("Remaining 1 route: 5%");
    expect(i18n.t("overview.concentration_rest", { count: 2, rest: 5 })).toBe("Remaining 2 routes: 5%");
  });

  it("admin.ops.agencies_stale uses the singular noun for count=1", () => {
    expect(i18n.t("admin.ops.agencies_stale", { count: 1 })).toBe("1 agency with stale aggregates");
    expect(i18n.t("admin.ops.agencies_stale", { count: 2 })).toBe("2 agencies with stale aggregates");
  });

  it("reports.raw_rows uses the singular noun for count=1", () => {
    expect(i18n.t("reports.raw_rows", { count: 1 })).toBe("Raw (1 row)");
    expect(i18n.t("reports.raw_rows", { count: 2 })).toBe("Raw (2 rows)");
  });

  it("app.feed_health.banner uses the singular noun for count=1", () => {
    expect(i18n.t("app.feed_health.banner", { count: 1 })).toBe(
      "1 implausible reading is left out of the figures. The figures shown already exclude it.",
    );
    expect(i18n.t("app.feed_health.banner", { count: 2 })).toBe(
      "2 implausible readings are left out of the figures. The figures shown already exclude them.",
    );
  });

  it("app.feed_health.banner reads as the plain Japanese statement of what was left out", () => {
    const ja = i18n.getFixedT("ja");
    expect(ja("app.feed_health.banner", { count: 112 })).toBe(
      "異常値112件を集計から除いています。表示中の数値は除外後の値です。",
    );
    expect(ja("app.feed_health.banner", { count: 2321 })).toBe(
      "異常値2,321件を集計から除いています。表示中の数値は除外後の値です。",
    );
    expect(ja("topbar.freshness.set_aside_note")).toBe("表示中の数値は除外後の値です。");
  });

  it("marey trip counts use the singular noun for count=1", () => {
    expect(i18n.t("mareyTripCount", { ns: "design", count: 1 })).toBe("1 trip");
    expect(i18n.t("mareyTripCount", { ns: "design", count: 2 })).toBe("2 trips");
    expect(i18n.t("mareyChartLabel", { ns: "design", count: 1, from: "07:00", to: "09:00" })).toBe(
      "Trips over time: 1 trip from 07:00 to 09:00. The table below lists the same trips.",
    );
    expect(i18n.t("mareyChartLabel", { ns: "design", count: 2, from: "07:00", to: "09:00" })).toBe(
      "Trips over time: 2 trips from 07:00 to 09:00. The table below lists the same trips.",
    );
  });
});
