import { describe, it, expect } from "vitest";
import type { TFunction } from "i18next";
import i18n from "../../i18n";
import type { DefinitionMeta, ToolResult } from "../../api/types";
import { resultScopeSentence } from "./resultScope";
import { formatDuration } from "../../utils/format";

const t: TFunction = i18n.getFixedT("en");

const STAMP: DefinitionMeta = {
  preset: "standard_m1_p5",
  early_tolerance_sec: 60,
  late_tolerance_sec: 300,
  early_departure_sec: null,
  exclusion_threshold_sec: 7200,
  measurement_point: "all_stops_all_observations",
  dedup_rule: "latest_observation_per_stop_event",
  method_version: "2026.11.0",
  source: "aggregates",
  built_at: "2026-11-05T15:30:00Z",
  value_basis: "feed_prediction",
  timetable_versions: null,
  source_mix: null,
  feed_quality: null,
};

const table: ToolResult = {
  kind: "table",
  summary: "",
  columns: ["route_code", "avg_min", "samples"],
  rows: [
    ["A", 1.2, 1200],
    ["B", 2.4, 34],
  ],
};

const series = {
  kind: "series",
  summary: "",
  series: [
    { date: "2026-08-01", avg_min: 4.1, samples: 30 },
    { date: "2026-08-02", avg_min: 4.4, samples: 28 },
  ],
} as unknown as ToolResult;

describe("resultScopeSentence", () => {
  it("states the on-time rule only for a result whose figures are on-time rates", () => {
    const rule = t("definitionMeta.on_time_late_early_named", {
      preset: t("definitionMeta.preset.standard_m1_p5"), late: formatDuration(300), early: formatDuration(60) });
    const rates: ToolResult = { ...table, columns: ["route_code", "on_time_pct", "avg_min", "samples"],
      rows: [["A", 91.2, 1.2, 1200]] };
    expect(resultScopeSentence({ result: rates, definition: STAMP }, t)).toContain(rule);
    expect(resultScopeSentence({ result: table, definition: STAMP }, t)).not.toContain("On time");
  });

  it("says how many observations a table's rows rest on", () => {
    expect(resultScopeSentence({ result: table, definition: null }, t)).toBe("Based on 1,234 observations.");
  });

  it("sums a series' points", () => {
    expect(resultScopeSentence({ result: series, definition: null }, t)).toBe("Based on 58 observations.");
  });

  it("follows with what the values are, which readings are dropped, how repeats count and the method stamp", () => {
    const sentence = resultScopeSentence({ result: table, definition: STAMP }, t)!;
    expect(sentence.startsWith("Based on 1,234 observations.")).toBe(true);
    expect(sentence).toContain(t("definitionMeta.valueBasis.feed_prediction"));
    expect(sentence).toContain(t("definitionMeta.exclusion_hours", { count: 2 }));
    expect(sentence).toContain(t("definitionMeta.dedupRule.latest_observation_per_stop_event"));
    expect(sentence).toMatch(/Method version 2026\.11\.0/);
  });

  it("leaves the count out when the result has no observation column", () => {
    const kv: ToolResult = { kind: "kv", summary: "", pairs: [["mean", 2]] };
    const sentence = resultScopeSentence({ result: kv, definition: STAMP }, t)!;
    expect(sentence).not.toMatch(/observation/i);
    expect(sentence).toMatch(/Method version 2026\.11\.0/);
  });

  it("has nothing to say without observations or a definition", () => {
    const kv: ToolResult = { kind: "kv", summary: "", pairs: [["mean", 2]] };
    expect(resultScopeSentence({ result: kv, definition: null }, t)).toBeNull();
    expect(resultScopeSentence({ result: kv, definition: undefined }, t)).toBeNull();
  });

  it("does not claim observations for a result whose sample column sums to zero", () => {
    const empty: ToolResult = { ...table, rows: [["A", null, 0]] };
    expect(resultScopeSentence({ result: empty, definition: null }, t)).toBeNull();
  });

  it("speaks Japanese in Japanese", () => {
    const ja: TFunction = i18n.getFixedT("ja");
    expect(resultScopeSentence({ result: table, definition: null }, ja)).toBe("1,234件の観測に基づきます。");
  });
});
