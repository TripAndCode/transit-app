import { keepPreviousData, useQuery, type UseQueryResult } from "@tanstack/react-query";
import type { TFunction } from "i18next";
import { apiGet } from "../../api/client";
import type { ComparabilityThresholds, DefinitionMeta } from "../../api/types";
import type { SupplyDayType } from "../../tabs/supply/supplyApi";
import type { OperatorObserved } from "../places/placesApi";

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
   *  place screen's own figures: never pooled across operators or places. */
  observed: {
    position: number;
    place_id: string;
    operators: { agency_id: number; agency_name: string; observed: OperatorObserved }[];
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
