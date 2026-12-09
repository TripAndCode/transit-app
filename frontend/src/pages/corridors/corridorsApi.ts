import { keepPreviousData, useQuery, type UseQueryResult } from "@tanstack/react-query";
import type { TFunction } from "i18next";
import { apiGet } from "../../api/client";
import type { Band } from "../../api/timeBands";
import type { ComparabilityThresholds, CoverageGapReason, DefinitionMeta } from "../../api/types";
import type { SlowZoneDayType, SlowZonesResponse } from "../../tabs/segments/slowZonesApi";
import type { SupplyDayType } from "../../tabs/supply/supplyApi";
import type { OperatorObserved } from "../places/placesApi";

/** The departures at a place of the routes an operator's serving trips
 *  calling there run on, by route code. Their trips that turn short of the
 *  corridor or leave it on a branch are in it too, so it is no part of the
 *  place's own figures and can count more departures. `observed` is null
 *  when no serving trip there names a route; `uncounted_days` are days with
 *  no on-time counts kept for those routes, left out of both sides. */
export interface ServingObserved {
  routes: string[];
  observed: OperatorObserved | null;
  uncounted_days: number;
}

/** A corridor point as read now. `merged` is a point whose place its
 *  neighbour before it has merged into; `repeated` one whose place an
 *  earlier point already has; `unresolved` one none of whose stops is in a
 *  place now. Only `unresolved` points lack a place. */
export interface CorridorPoint {
  position: number;
  place_id: string | null;
  state: "ok" | "merged" | "repeated" | "unresolved";
  name: string | null;
  lat: number | null;
  lon: number | null;
}

export interface CorridorSummary {
  id: number;
  name: string;
  points: CorridorPoint[];
}

/** The supply map's statuses, `calendar_missing` for a version that keeps no
 *  calendar and `read_failed` for a timetable whose reading failed; only
 *  "ok" has trips. */
export type PlannedStatus = "ok" | "no_timetable" | "not_built" | "unknown_day" | "calendar_missing" | "read_failed";

/** An operator with stops here whose plan is not read, so whether it runs
 *  along the corridor is unknown. */
export interface NotRead {
  agency_id: number;
  agency_name: string;
  status: PlannedStatus;
}

interface CorridorOperator {
  agency_id: number;
  agency_name: string;
  planned: {
    status: PlannedStatus;
    static_version_id: string | null;
    typical_day: string | null;
    /** Null when the timetable cannot be read; 0 for a read one with no
     *  trip along the corridor. */
    trips: number | null;
    untimed: number | null;
    hours: { hour: number; trips: number }[] | null;
    routes: string[] | null;
  };
  definition: DefinitionMeta | null;
}

export interface PairDirection {
  /** Null when no operator with stops at both places can be read: unknown, not zero. */
  departures: number | null;
  not_read: NotRead[];
  hours: { hour: number; departures: number; interval_min: number; longest_gap_min: number | null }[];
  run_min_median: number | null;
  operators: { agency_id: number; departures: number; hours: { hour: number; departures: number }[]; run_min_median: number | null }[];
}

export type Direction = "forward" | "reverse";

interface CorridorPair {
  from_position: number;
  to_position: number;
  directions: Record<Direction, PairDirection>;
}

export interface CorridorResponse {
  id: number;
  name: string;
  min_consecutive_places: number;
  date: string;
  day_type: SupplyDayType;
  from: string;
  to: string;
  points: CorridorPoint[];
  /** By operator name, never by a figure. */
  operators: CorridorOperator[];
  /** Every readable operator's serving trips; `excluded` are those whose
   *  timetable cannot be read, never counted as zero. */
  combined: { hours: { hour: number; trips: number }[]; trips: number | null; excluded: number[] };
  pairs: CorridorPair[];
  /** Per place, each operator a serving trip of which calls there, with the
   *  place screen's own figures and those of its serving routes alone there:
   *  never pooled across operators or places. */
  observed: {
    position: number;
    place_id: string;
    operators: { agency_id: number; agency_name: string; observed: OperatorObserved; serving: ServingObserved }[];
    not_read: NotRead[];
  }[];
  comparability: ComparabilityThresholds;
}

export interface CorridorQuery {
  /** The date whose timetables are read; empty for the server's today. */
  date: string;
  dayType: SupplyDayType;
  from: string;
  to: string;
}

function corridorPath(id: string, { date, dayType, from, to }: CorridorQuery): string {
  const params = new URLSearchParams({ day_type: dayType, from, to });
  if (date) params.set("date", date);
  return `/api/corridors/${encodeURIComponent(id)}?${params.toString()}`;
}

export function useCorridor(id: string, query: CorridorQuery): UseQueryResult<CorridorResponse> {
  return useQuery({
    queryKey: ["corridor", id, query.date, query.dayType, query.from, query.to],
    queryFn: ({ signal }) => apiGet<CorridorResponse>(corridorPath(id, query), { signal }),
    staleTime: 5 * 60 * 1000,
    placeholderData: keepPreviousData,
  });
}

/** The active corridors; only those through *placeId* when given. */
export function useCorridors(placeId?: string): UseQueryResult<{ corridors: CorridorSummary[] }> {
  const search = placeId ? `?${new URLSearchParams({ place_id: placeId }).toString()}` : "";
  return useQuery({
    queryKey: ["corridors", placeId ?? null],
    queryFn: ({ signal }) => apiGet<{ corridors: CorridorSummary[] }>(`/api/corridors${search}`, { signal }),
    staleTime: 5 * 60 * 1000,
  });
}

/** `read` alone has figures: `too_few_runs` has fewer runs in the newest
 *  week than the floor, `no_runs_newest_week` runs in an earlier week but
 *  none in the newest, `no_observed_runs` no observed run of a direct stop
 *  pair in the window while the timetables in force run one or cannot be
 *  read, `no_direct_pair` none of those timetables running a stop pair
 *  directly between the two places, and `unavailable` an untrusted feed. */
type StretchStatus = "read" | "too_few_runs" | "no_runs_newest_week" | "no_observed_runs" | "no_direct_pair" | "unavailable";

/** One operator's running time on a stretch in one direction, in seconds,
 *  over the newest complete week; never pooled with another operator's. */
export interface StretchOperator {
  agency_id: number;
  agency_name: string;
  status: StretchStatus;
  unavailable_reason: CoverageGapReason | null;
  last_checked: string | null;
  value_basis: "feed_prediction";
  /** The newest week's runs; null without one. */
  samples: number | null;
  run_p50_sec: number | null;
  scheduled_run_sec: number | null;
  excess_sec: number | null;
  /** The newest weeks slow in a row, by the slow-zone rule. */
  slow_weeks: number;
  routes: string[];
}

interface CorridorStretch {
  from_position: number;
  to_position: number;
  /** Each operator with stops at both places, by name. */
  directions: Record<Direction, { operators: StretchOperator[] }>;
}

export interface CorridorSegmentsResponse {
  id: number;
  name: string;
  day_type: SlowZoneDayType;
  time_band: Band;
  /** The Mondays of the complete weeks read, oldest first. */
  weeks: string[];
  thresholds: SlowZonesResponse["thresholds"];
  points: CorridorPoint[];
  stretches: CorridorStretch[];
}

export function useCorridorSegments(
  id: string,
  band: Band,
  dayType: SlowZoneDayType,
): UseQueryResult<CorridorSegmentsResponse> {
  const params = new URLSearchParams({ time_band: band, day_type: dayType });
  return useQuery({
    queryKey: ["corridor-segments", id, band, dayType],
    queryFn: ({ signal }) =>
      apiGet<CorridorSegmentsResponse>(`/api/corridors/${encodeURIComponent(id)}/slow-segments?${params.toString()}`, {
        signal,
      }),
    staleTime: 5 * 60 * 1000,
    placeholderData: keepPreviousData,
  });
}

/** `unmatched`: the operator's feed names trips the timetable does not, so
 *  none can be followed along the corridor; `no_timetable`: none in force
 *  over the period; `read_failed`: its timetable or departures could not be
 *  read. Only `ok` has figures. */
type TripStatus = "ok" | "unmatched" | "no_timetable" | "read_failed";

/** For each of an operator's trips along the corridor on each day, the share
 *  of its departures at the corridor's places that were on time, averaged
 *  over those trip-days, through the comparability gate. `samples` counts
 *  trip-days and `calls` the departures they rest on. */
export type TripShareObserved = Omit<OperatorObserved, "on_time" | "avg_delay_min"> & { calls: number };

export interface CorridorTripOperator {
  agency_id: number;
  agency_name: string;
  status: TripStatus;
  observed: TripShareObserved | null;
  definition: DefinitionMeta | null;
}

export interface CorridorTripsResponse {
  id: number;
  name: string;
  min_consecutive_places: number;
  from: string;
  to: string;
  /** Each operator with a trip that can run along the corridor, by name. */
  operators: CorridorTripOperator[];
  comparability: ComparabilityThresholds;
}

export function useCorridorTrips(id: string, from: string, to: string): UseQueryResult<CorridorTripsResponse> {
  const params = new URLSearchParams({ from, to });
  return useQuery({
    queryKey: ["corridor-trips", id, from, to],
    queryFn: ({ signal }) =>
      apiGet<CorridorTripsResponse>(`/api/corridors/${encodeURIComponent(id)}/trips?${params.toString()}`, { signal }),
    staleTime: 5 * 60 * 1000,
    placeholderData: keepPreviousData,
  });
}

/** The conditions a link to a corridor carries from the screen it leaves. */
export type CorridorContext = Partial<Record<"from" | "to" | "date" | "day_type", string>>;

export function corridorHref(id: number, context: CorridorContext = {}): string {
  const params = new URLSearchParams(Object.entries(context).filter((entry): entry is [string, string] => !!entry[1]));
  const search = params.toString();
  return `/corridors/${id}${search ? `?${search}` : ""}`;
}

/** Why an operator's plan is not read, naming it. */
export function statusText(status: PlannedStatus, name: string, t: TFunction): string {
  const key = status === "read_failed" || status === "calendar_missing" ? `corridors.status.${status}` : `supply.status.${status}`;
  return t(key, { name });
}
