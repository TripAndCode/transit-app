import { keepPreviousData, useQuery, type UseQueryResult } from "@tanstack/react-query";
import { ApiError, apiGet } from "../../api/client";
import type { ComparabilityThresholds, DefinitionMeta, NetworkAgencyRow } from "../../api/types";
import type { SupplyDayType } from "../../tabs/supply/supplyApi";

export interface PlaceHit {
  place_id: string;
  name: string | null;
  agencies: string[];
  /** Operators serving the place; two may share one name in `agencies`. */
  operators: number;
  stops: number;
}

export interface PlaceMember {
  agency_id: number;
  agency_name: string;
  stop_id: string;
  /** False for a stop a timetable load has removed since the places were
   *  built, which then has no name or position. */
  in_timetable: boolean;
  stop_name: string | null;
  lat: number | null;
  lon: number | null;
  /** stops.txt's platform_code; null where the feed leaves it empty. */
  platform_code: string | null;
}

/** pipeline.reports.stop_supply.AgencyStatus: only "ok" has hours. */
type PlannedStatus = "ok" | "no_timetable" | "not_built" | "unknown_day";

interface OperatorPlanned {
  status: PlannedStatus;
  static_version_id: string | null;
  typical_day: string | null;
  departures: number | null;
  hours: { hour: number; departures: number }[] | null;
}

/** One operator's own figures over the period. When `shown` is false the
 *  gate's first failed check is `reason` and the on-time and delay figures
 *  are null. */
export interface OperatorObserved {
  samples: number;
  days: number;
  shown: boolean;
  reason: NetworkAgencyRow["comparable_reason"];
  on_time: number | null;
  on_time_pct: number | null;
  ci_low: number | null;
  ci_high: number | null;
  /** The interval's half-width as printed, kept when the figures are withheld. */
  ci_half_width: number | null;
  avg_delay_min: number | null;
  observed_trips: number | null;
  /** The plan coverage divides by, and the whole period's; both null when no
   *  day's plan can be read, which `delivered_missing` then says. */
  coverage_planned_trips: number | null;
  planned_trips: number | null;
  delivered_missing: "unreadable" | null;
  coverage_pct: number | null;
  clamp_pct: number | null;
}

export interface PlaceOperator {
  agency_id: number;
  agency_name: string;
  stop_ids: string[];
  planned: OperatorPlanned;
  observed: OperatorObserved;
  definition: DefinitionMeta | null;
}

export interface PlaceResponse {
  place_id: string;
  name: string | null;
  name_en: string | null;
  lat: number;
  lon: number;
  date: string;
  day_type: SupplyDayType;
  from: string;
  to: string;
  observed_through: string | null;
  members: PlaceMember[];
  /** By operator name, never by a figure. */
  operators: PlaceOperator[];
  /** Every readable operator's planned departures together; `excluded` are
   *  the operators whose timetable cannot be read, never counted as zero.
   *  `longest_gap_min` is between two consecutive departures of the hour,
   *  every operator's times merged: null with one departure, and in every
   *  hour while `gaps_unread` names an operator whose times were not read. */
  combined: {
    hours: { hour: number; departures: number; interval_min: number; longest_gap_min: number | null }[];
    excluded: number[];
    gaps_unread: { agency_id: number; reason: "read_failed" | "calendar_missing" }[];
  };
  comparability: ComparabilityThresholds;
}

export interface PlaceQuery {
  /** The date whose timetables are read; empty for the server's today. */
  date: string;
  dayType: SupplyDayType;
  from: string;
  to: string;
}

export function placePath(placeId: string, { date, dayType, from, to }: PlaceQuery): string {
  const params = new URLSearchParams({ day_type: dayType, from, to });
  if (date) params.set("date", date);
  return `/api/places/${encodeURIComponent(placeId)}?${params.toString()}`;
}

export function usePlace(placeId: string, query: PlaceQuery, { enabled = true }: { enabled?: boolean } = {}): UseQueryResult<PlaceResponse> {
  return useQuery({
    enabled,
    queryKey: ["place", placeId, query.date, query.dayType, query.from, query.to],
    queryFn: ({ signal }) => apiGet<PlaceResponse>(placePath(placeId, query), { signal }),
    staleTime: 5 * 60 * 1000,
    placeholderData: keepPreviousData,
  });
}

/** The API's limit on the text searched for, in characters (code points). */
export const SEARCH_MAX_LENGTH = 64;

/** The places a search found, and whether more matched than it returns. */
export interface PlaceSearch {
  places: PlaceHit[];
  truncated: boolean;
}

/** As much of `text` as the API accepts, so a longer text that arrives
 *  through the URL finds what its start finds instead of failing. */
export function searchedText(text: string): string {
  return [...text.trim()].slice(0, SEARCH_MAX_LENGTH).join("");
}

export function usePlaceSearch(text: string): UseQueryResult<PlaceSearch> {
  const q = searchedText(text);
  return useQuery({
    queryKey: ["place-search", q],
    queryFn: ({ signal }) => apiGet<PlaceSearch>(`/api/places?${new URLSearchParams({ q }).toString()}`, { signal }),
    staleTime: 5 * 60 * 1000,
    placeholderData: keepPreviousData,
    enabled: q.length > 0,
  });
}

/** The place an operator's stop belongs to; null when it has none. */
export function usePlaceOfStop(agencyId: number, stopId: string): UseQueryResult<{ place_id: string } | null> {
  const params = new URLSearchParams({ agency_id: String(agencyId), stop_id: stopId });
  return useQuery({
    queryKey: ["place-of-stop", agencyId, stopId],
    queryFn: async ({ signal }) => {
      try {
        return await apiGet<{ place_id: string }>(`/api/places/of-stop?${params.toString()}`, { signal });
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
    staleTime: 5 * 60 * 1000,
  });
}

/** The conditions a link to a place carries from the screen it leaves: the
 *  period of a route page, the date and day type of the supply map. */
export type PlaceContext = Partial<Record<"from" | "to" | "date" | "day_type", string>>;

export function placeHref(placeId: string, context: PlaceContext = {}): string {
  const params = new URLSearchParams(Object.entries(context).filter((entry): entry is [string, string] => !!entry[1]));
  const search = params.toString();
  return `/places/${encodeURIComponent(placeId)}${search ? `?${search}` : ""}`;
}
