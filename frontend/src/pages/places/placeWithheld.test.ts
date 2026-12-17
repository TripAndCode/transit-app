import { describe, expect, it } from "vitest";
import type { TFunction } from "i18next";
import i18n from "../../i18n";
import type { ComparabilityThresholds } from "../../api/types";
import type { OperatorObserved } from "./placesApi";
import { withheldNotes } from "./placeWithheld";

const en: TFunction = i18n.getFixedT("en");
const ja: TFunction = i18n.getFixedT("ja");
const limits: ComparabilityThresholds = { min_coverage_pct: 70, max_ci_half_width_pp: 3, max_clamp_pct: 5 };

function seen(over: Partial<OperatorObserved>): OperatorObserved {
  return {
    samples: 100, days: 10, shown: false, reason: "coverage_low", on_time: null, on_time_pct: null, ci_low: null,
    ci_high: null, ci_half_width: null, avg_delay_min: null, observed_trips: 50, coverage_planned_trips: 100, planned_trips: 100,
    delivered_missing: null, coverage_pct: 50, clamp_pct: 0,
    ...over,
  };
}

describe("withheldNotes", () => {
  it("says nothing when every operator's figures are shown", () => {
    expect(withheldNotes([{ agency_name: "A", observed: seen({ shown: true, reason: null }) }], limits, en)).toEqual([]);
  });

  it("names every low-coverage operator in one sentence", () => {
    const operators = [
      { agency_name: "JRバス中国", observed: seen({ coverage_pct: 41.2 }) },
      { agency_name: "呉市生活バス", observed: seen({ coverage_pct: 12 }) },
    ];
    expect(withheldNotes(operators, limits, ja)).toEqual([
      "JRバス中国、呉市生活バスは観測カバー率が70%未満のため、定時率と平均遅延は出していません。",
    ]);
    expect(withheldNotes(operators, limits, en)).toEqual([
      "On-time % and mean delay are not shown for JRバス中国, 呉市生活バス, as observation coverage is below 70%.",
    ]);
  });

  it("groups other operators by the reason the gate gives, in the operators' order", () => {
    const operators = [
      { agency_name: "A", observed: seen({ reason: "no_data", samples: 0 }) },
      { agency_name: "B", observed: seen({ reason: "coverage_low" }) },
      { agency_name: "C", observed: seen({ reason: "no_data", samples: 0 }) },
      { agency_name: "D", observed: seen({ shown: true, reason: null }) },
    ];
    expect(withheldNotes(operators, limits, en)).toEqual([
      "On-time % and mean delay are not shown for A, C. No observations in the period.",
      "On-time % and mean delay are not shown for B, as observation coverage is below 70%.",
    ]);
  });

  it("states a wide interval with each operator's own width", () => {
    const operators = [
      { agency_name: "A", observed: seen({ reason: "ci_wide", ci_half_width: 4.2 }) },
      { agency_name: "B", observed: seen({ reason: "ci_wide", ci_half_width: 5 }) },
    ];
    expect(withheldNotes(operators, limits, en)).toEqual([
      "On-time % and mean delay are not shown for A. On-time % interval ±4.2 points (wider than ±3).",
      "On-time % and mean delay are not shown for B. On-time % interval ±5.0 points (wider than ±3).",
    ]);
  });
});
