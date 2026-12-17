import type { TFunction } from "i18next";
import type { ComparabilityThresholds } from "../../api/types";
import { unrankedReason } from "../../components/comparabilityReason";
import { EM_DASH, fixedTenth, formatMinutes, formatNumber } from "../../utils/format";
import type { OperatorObserved } from "./placesApi";

/** A gated figure's fields; one with no mean delay prints none. */
type GatedObserved = Omit<OperatorObserved, "on_time" | "avg_delay_min"> & { avg_delay_min?: number | null };

/** Why the gate withheld the figures, in the gate's words; null when it
 *  names no cause. */
export function withheldWhy(seen: GatedObserved, comparability: ComparabilityThresholds, t: TFunction): string | null {
  // The bounds are withheld with the figure; the width the gate judged is not.
  if (seen.reason === "ci_wide") {
    return t("network.unranked_reason.ci_wide", {
      half: seen.ci_half_width == null ? EM_DASH : fixedTenth(seen.ci_half_width),
      max: formatNumber(comparability.max_ci_half_width_pp),
    });
  }
  return unrankedReason(
    {
      comparable_reason: seen.reason,
      coverage_pct: seen.coverage_pct,
      coverage_planned_trips: seen.coverage_planned_trips,
      planned_trips: seen.planned_trips,
      ci_low: seen.ci_low,
      ci_high: seen.ci_high,
      clamp_pct: seen.clamp_pct,
      delivered_missing: seen.delivered_missing,
    },
    comparability,
    t,
  );
}

/** The printed cells, shared by the place row, the corridor's per-trip row
 *  and frozen-report comparison. */
export function observedFigures(seen: GatedObserved, comparability: ComparabilityThresholds, t: TFunction) {
  const samples = formatNumber(seen.samples);
  const coverage = seen.coverage_pct == null ? EM_DASH : `${fixedTenth(seen.coverage_pct)}%`;
  if (!seen.shown) {
    const why = withheldWhy(seen, comparability, t);
    return { samples, coverage, withheld: t("places.observed.withheld", { why: why ?? EM_DASH }), onTime: "", interval: "", delay: "" };
  }
  const interval =
    seen.ci_low == null || seen.ci_high == null
      ? ""
      : ` ${t("places.observed.interval", { low: fixedTenth(seen.ci_low), high: fixedTenth(seen.ci_high) })}`;
  return {
    samples,
    coverage,
    withheld: null,
    onTime: seen.on_time_pct == null ? EM_DASH : `${fixedTenth(seen.on_time_pct)}%`,
    interval,
    delay: formatMinutes(seen.avg_delay_min),
  };
}
