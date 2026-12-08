import type { TFunction } from "i18next";
import type { ComparabilityThresholds } from "../../api/types";
import { unrankedReason } from "../../components/comparabilityReason";
import { EM_DASH, fixedTenth, formatNumber } from "../../utils/format";
import { routeDisplayName } from "../../api/routeDisplayName";
import type { DiffName, Difference, ExperimentCell, ExperimentRoute } from "./experimentsApi";

/** The figures a route's row shows per period, in order. */
export const METRICS = ["on_time", "avg_delay", "service_delivered", "planned"] as const;
export type Metric = (typeof METRICS)[number];

export const DIFFERENCES: readonly DiffName[] = ["on_time_pp", "avg_delay_min", "service_delivered_pp", "planned_trips_per_day"];

/** A figure as printed: its value and interval, or null when the cell
 *  withholds it, so the caller states why instead of printing a number. */
export interface Shown {
  value: string;
  interval: { low: string; high: string } | null;
}

function interval(low: number | null, high: number | null): Shown["interval"] {
  return low == null || high == null ? null : { low: fixedTenth(low), high: fixedTenth(high) };
}

export function shownFigure(cell: ExperimentCell, metric: Metric): Shown | null {
  switch (metric) {
    case "on_time":
      return cell.on_time_pct == null
        ? null
        : { value: `${fixedTenth(cell.on_time_pct)}%`, interval: interval(cell.on_time_ci_low, cell.on_time_ci_high) };
    case "avg_delay":
      return cell.avg_delay_min == null
        ? null
        : { value: fixedTenth(cell.avg_delay_min), interval: interval(cell.avg_delay_ci_low, cell.avg_delay_ci_high) };
    case "service_delivered":
      return cell.service_delivered_pct == null
        ? null
        : {
            value: `${fixedTenth(cell.service_delivered_pct)}%`,
            interval: interval(cell.service_delivered_ci_low, cell.service_delivered_ci_high),
          };
    case "planned":
      return cell.planned_trips_per_day == null ? null : { value: fixedTenth(cell.planned_trips_per_day), interval: null };
  }
}

/** Why a cell withholds *metric*, in words: the gate's first failed check
 *  with the figure and threshold it missed for the delay figures, or the
 *  figure's own reason for the others. */
export function withheldReason(cell: ExperimentCell, metric: Metric, limits: ComparabilityThresholds, t: TFunction): string {
  if (metric === "service_delivered") {
    return t(`experiments.reason.${cell.service_delivered_reason ?? "unknown"}`);
  }
  if (metric === "planned") return t(`experiments.reason.${cell.planned_reason ?? "unknown"}`);
  if (cell.reason === "zero_delay_feed") return t("experiments.reason.zero_delay_feed");
  // The route's plan not split by route on every day leaves its coverage
  // unmeasurable; that, not the feed's trip ids, is the cause to name.
  if (cell.reason === "coverage_unknown" && cell.planned_reason === "route_plan_unknown") {
    return t("experiments.reason.route_plan_unknown");
  }
  if (cell.reason === "ci_wide") {
    return t("network.unranked_reason.ci_wide", {
      half: cell.on_time_ci_half_width == null ? EM_DASH : fixedTenth(cell.on_time_ci_half_width),
      max: formatNumber(limits.max_ci_half_width_pp),
    });
  }
  return (
    unrankedReason(
      {
        comparable_reason: cell.reason as Parameters<typeof unrankedReason>[0]["comparable_reason"],
        coverage_pct: cell.coverage_pct,
        coverage_planned_trips: cell.coverage_planned_trips,
        planned_trips: cell.planned_trips,
        ci_low: cell.on_time_ci_low,
        ci_high: cell.on_time_ci_high,
        clamp_pct: cell.clamp_pct,
        delivered_missing: cell.service_delivered_reason === "unreadable" ? "unreadable" : null,
      },
      limits,
      t,
    ) ?? t("experiments.reason.unknown")
  );
}

/** A difference as printed, signed, or null when it is not drawn. */
export function differenceText(diff: Difference): Shown | null {
  if (diff.value == null) return null;
  const signed = (v: number) => `${v > 0 ? "+" : ""}${fixedTenth(v)}`;
  return {
    value: signed(diff.value),
    interval: diff.ci_low == null || diff.ci_high == null ? null : { low: signed(diff.ci_low), high: signed(diff.ci_high) },
  };
}

/** A member route's label, by the rule every screen labels a route with. */
export function experimentRouteName(route: Pick<ExperimentRoute, "route_short_name" | "route_long_name" | "route_code">): string {
  return routeDisplayName({ route_short_name: route.route_short_name, route_long_name: route.route_long_name, route_id: route.route_code });
}

/** A gap-time period's unknown days by reason, in order, for the copy that
 *  names each cause. */
export function unknownGapParts(unknown: Record<string, number>): { reason: string; count: number }[] {
  return Object.entries(unknown).map(([reason, count]) => ({ reason, count }));
}
