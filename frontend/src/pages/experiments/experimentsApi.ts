import { keepPreviousData, useQuery, type UseQueryResult } from "@tanstack/react-query";

import { useLocalizedQuery } from "../../api/hooks";
import { apiGet } from "../../api/client";
import type { ComparabilityThresholds, DefinitionMeta } from "../../api/types";

export type PeriodKey = "pre" | "during" | "post";
export type Role = "treated" | "control";
export const PRESETS = ["standard_m1_p5", "legacy_60s"] as const;
export type Preset = (typeof PRESETS)[number];

export interface ExperimentSummary {
  id: number;
  name: string;
  start_date: string;
  end_date: string;
}

export interface ExperimentPeriod {
  key: PeriodKey;
  from: string;
  /** The last date read: the period's own, or the last closed day while it
   *  runs on (`partial`); `requested_to` is always the period's own. */
  to: string;
  requested_to: string;
  status: "ok" | "partial" | "not_started";
  days: number;
}

/** One route over one period. The on-time and delay figures and their bounds
 *  are null unless `shown`; `reason` then names the gate's first failed check,
 *  or `zero_delay_feed`. `on_time_ci_half_width` is the one exception: it
 *  stays with the figures withheld, so a ci_wide reason quotes the width the
 *  gate judged. Null is unknown, never zero. */
export interface ExperimentCell {
  samples: number;
  days_observed: number;
  shown: boolean;
  reason: string | null;
  on_time_pct: number | null;
  on_time_ci_low: number | null;
  on_time_ci_high: number | null;
  on_time_ci_half_width: number | null;
  avg_delay_min: number | null;
  avg_delay_ci_low: number | null;
  avg_delay_ci_high: number | null;
  observed_trips: number | null;
  coverage_planned_trips: number | null;
  coverage_pct: number | null;
  clamp_pct: number | null;
  planned_trips: number | null;
  plan_days: number;
  planned_trips_per_day: number | null;
  planned_reason: string | null;
  service_delivered_pct: number | null;
  service_delivered_ci_low: number | null;
  service_delivered_ci_high: number | null;
  service_delivered_reason: string | null;
}

export interface ExperimentRoute {
  route_code: string;
  /** The loaded timetable's names; null for a route it has retired. */
  route_short_name: string | null;
  route_long_name: string | null;
  role: Role;
  cells: Partial<Record<PeriodKey, ExperimentCell | null>>;
}

export interface ExperimentOperator {
  agency_id: number;
  agency_name: string;
  routes: ExperimentRoute[];
  definition: DefinitionMeta | null;
  /** The definition as printed footnote lines, in the request's language. */
  footnotes: string[];
}

export type DiffName = "on_time_pp" | "avg_delay_min" | "service_delivered_pp" | "planned_trips_per_day";

export interface Difference {
  value: number | null;
  ci_low: number | null;
  ci_high: number | null;
  reason: "cross_operator" | "period_missing" | "not_comparable" | "no_interval" | null;
}

export interface ExperimentPair {
  treated: { agency_id: number; route_code: string };
  control: { agency_id: number; route_code: string };
  same_operator: boolean;
  differences: Partial<Record<PeriodKey, Record<DiffName, Difference>>>;
}

export interface HubCell {
  /** Null when any day of the period is unknown (`unknown_days` by reason). */
  gap_hours_per_day: number | null;
  days: number;
  unknown_days: Record<string, number>;
}

export interface ExperimentResponse {
  id: number;
  name: string;
  start_date: string;
  end_date: string;
  pre_days: number;
  post_days: number | null;
  preset: Preset;
  early_tolerance_sec: number | null;
  late_tolerance_sec: number;
  from_hour: number;
  to_hour: number;
  gap_threshold_min: number;
  min_interval_days: number;
  periods: ExperimentPeriod[];
  operators: ExperimentOperator[];
  pairs: ExperimentPair[];
  hub: { place_id: string | null; name: string | null; stops: { agency_id: number; stop_id: string }[]; cells: Partial<Record<PeriodKey, HubCell | null>> } | null;
  comparability: ComparabilityThresholds;
}

export function useExperiments(): UseQueryResult<{ experiments: ExperimentSummary[] }> {
  return useQuery({
    queryKey: ["experiments"],
    queryFn: ({ signal }) => apiGet<{ experiments: ExperimentSummary[] }>("/api/experiments", { signal }),
    staleTime: 5 * 60 * 1000,
  });
}

/** The comparison under `preset` as a workbook (`format=xlsx`). */
export function experimentWorkbookPath(id: string, preset: Preset): string {
  const params = new URLSearchParams({ preset, format: "xlsx" });
  return `/api/experiments/${encodeURIComponent(id)}?${params.toString()}`;
}

export function useExperiment(id: string, preset: Preset): UseQueryResult<ExperimentResponse> {
  const params = new URLSearchParams({ preset });
  // The footnotes come in the request's language, so the cache keys on it.
  return useLocalizedQuery({
    queryKey: ["experiment", id, preset],
    queryFn: ({ signal }) =>
      apiGet<ExperimentResponse>(`/api/experiments/${encodeURIComponent(id)}?${params.toString()}`, { signal }),
    staleTime: 5 * 60 * 1000,
    placeholderData: keepPreviousData,
  });
}

export function experimentHref(id: number): string {
  return `/experiments/${id}`;
}
