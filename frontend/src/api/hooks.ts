import i18n from "../i18n";
import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryKey,
  type UseQueryOptions,
  type UseQueryResult,
} from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { apiGet, apiPatch, apiDelete, apiPost } from "./client";
import { requestLanguage } from "./requestLanguage";
import { scopeToQueryString, type Scope, type TimeBand } from "./scope";
import { conversationsAnon } from "./conversationsAnon";
import { cancelThreadFilter, flushThreadFilter, pendingThreadFilter, saveThreadFilter, type FilterWrite } from "./threadFilterSaver";
import { scopeSummaryQuery } from "./scopeSummaryQuery";
import type { RouteTableSort } from "../routes/destinations";
import type {
  Agency,
  AgencyTotals,
  MlEvaluations,
  ScopeCoverage,
  ScopeSummary,
  AnonThread,
  AppendMessageResult,
  CardAnswer,
  ConvMessage,
  Conversation,
  DelayRecordStopsResponse,
  DelayRecordTripsResponse,
  DelayTimelineResponse,
  FilterCtx,
  ForecastHeatmap,
  ForecastOverview,
  HeadwayQualityResponse,
  LiveTripProgressResponse,
  LiveTripsResponse,
  NetworkSummary,
  OverviewSummary,
  PerformanceStandardsResponse,
  ReplayResponse,
  ReportMeta,
  ReportResponse,
  Route,
  RouteShapeResponse,
  RouteStopProfileResponse,
  RouteSummaryResponse,
  RouteTripsResponse,
  RoutesResponse,
  ServiceHoursResponse,
  StopBounds,
  StopBoundsResponse,
  RevisionDayType,
  TimetableRevisionDiff,
  TimetableRevisionNewGaps,
  TimetableRevisionRoutes,
  TimetableRevisionsResponse,
  TransferPairsResponse,
  TransferReliability,
  WeatherDelayResponse,
} from "./types";
import { useSession } from "./auth";

/** `useQuery` for an endpoint whose response holds text the server writes in
 *  the request's Accept-Language (an `api/routers` GET route that takes
 *  `Depends(get_locale)`; tests/unit/test_localized_routes.py lists them). The
 *  language joins the end of the cache key, so a language switch fetches
 *  again rather than serving text cached in the other language, and a key
 *  prefix still matches every language's entry. */
export function useLocalizedQuery<TQueryFnData, TData = TQueryFnData>(
  options: UseQueryOptions<TQueryFnData, Error, TData>,
): UseQueryResult<TData> {
  const { i18n } = useTranslation();
  const queryKey: QueryKey = [...options.queryKey, requestLanguage(i18n)];
  return useQuery({ ...options, queryKey });
}

export function useForecastHeatmap(
  agencyId: number | null,
  route: string,
): UseQueryResult<ForecastHeatmap> {
  return useLocalizedQuery({
    queryKey: ["forecast-heatmap", agencyId, route],
    queryFn: ({ signal }) =>
      apiGet<ForecastHeatmap>(`/api/${agencyId}/forecast/heatmap?route=${encodeURIComponent(route)}`, {
        signal,
      }),
    enabled: agencyId != null && !!route,
  });
}

export function useForecastOverview(
  agencyId: number | null,
): UseQueryResult<ForecastOverview> {
  return useLocalizedQuery({
    queryKey: ["forecast-overview", agencyId],
    queryFn: ({ signal }) =>
      apiGet<ForecastOverview>(`/api/${agencyId}/forecast/overview`, { signal }),
    enabled: agencyId != null,
    placeholderData: keepPreviousData,
  });
}

/** The box the Live map opens on: the agency's stops, which move only with
 *  a timetable reload. */
export function useStopBounds(agencyId: number | null): UseQueryResult<StopBounds | null> {
  return useQuery({
    queryKey: ["stop-bounds", agencyId],
    queryFn: ({ signal }) =>
      apiGet<StopBoundsResponse>(`/api/${agencyId}/stops/bounds`, { signal }).then((r) => r.bounds),
    enabled: agencyId != null,
    staleTime: 60 * 60 * 1000,
  });
}

/** Shared by `useReplayWindow` and Bus Town's own `useQueries` call for its
 *  neighbouring windows, so both build the exact same cache key and URL for
 *  the same (date, fromHour, toHour) rather than risking two sets of query
 *  options drifting apart. `date` null asks for the agency's default
 *  (newest observed) service day, and `fromHour`/`toHour` null together asks
 *  the server to pick that day's own default window — the one call this
 *  doubles as both "find the day and its first window" and "load one more
 *  window of an already-known day". A past service day's observations never
 *  change, so it never goes stale for the session (`staleTime: Infinity`);
 *  an unused window is still evicted after 10 minutes (`gcTime`). */
export function replayWindowQueryOptions(
  agencyId: number | null,
  date: string | null,
  fromHour: number | null,
  toHour: number | null,
): UseQueryOptions<ReplayResponse> {
  const params = new URLSearchParams();
  if (date != null) params.set("date", date);
  if (fromHour != null && toHour != null) {
    params.set("from_hour", String(fromHour));
    params.set("to_hour", String(toHour));
  }
  const qs = params.toString();
  return {
    queryKey: ["bus-town-replay", agencyId, date, fromHour, toHour],
    queryFn: ({ signal }) => apiGet<ReplayResponse>(`/api/agencies/${agencyId}/replay${qs ? `?${qs}` : ""}`, { signal }),
    enabled: agencyId != null,
    staleTime: Infinity,
    gcTime: 10 * 60_000,
  };
}

export function useReplayWindow(
  agencyId: number | null,
  date: string | null,
  fromHour: number | null,
  toHour: number | null,
): UseQueryResult<ReplayResponse> {
  return useQuery(replayWindowQueryOptions(agencyId, date, fromHour, toHour));
}

/** The agency's timetable revisions, newest first. They change only when a
 *  timetable is loaded and kept, so a few minutes' staleness is harmless. */
export function useTimetableRevisions(agencyId: number | null): UseQueryResult<TimetableRevisionsResponse> {
  return useQuery({
    queryKey: ["timetable-revisions", agencyId],
    queryFn: ({ signal }) => apiGet<TimetableRevisionsResponse>(`/api/${agencyId}/timetable-revisions`, { signal }),
    enabled: agencyId != null,
    staleTime: 5 * 60 * 1000,
  });
}

/** What the revision starting on `on` changed at every stop, the changed
 *  stops of `dayType` alone. */
export function useTimetableRevisionDiff(
  agencyId: number | null,
  on: string,
  dayType: RevisionDayType,
): UseQueryResult<TimetableRevisionDiff> {
  const query = new URLSearchParams({ on, day_type: dayType }).toString();
  return useQuery({
    queryKey: ["timetable-revision-diff", agencyId, on, dayType],
    queryFn: ({ signal }) => apiGet<TimetableRevisionDiff>(`/api/${agencyId}/timetable-revisions/diff?${query}`, { signal }),
    enabled: agencyId != null,
    staleTime: 5 * 60 * 1000,
    // A day-type switch keeps the same revision's tabs and totals on screen
    // while its stops load; another revision's would be wrong figures.
    placeholderData: (previous, previousQuery) => (previousQuery?.queryKey[2] === on ? previous : undefined),
  });
}

/** A band of service-day hours and the gap over it, in minutes, that the
 *  new-gap list reads. */
interface NewGapBand {
  fromHour: number;
  toHour: number;
  gapMin: number;
}

/** The stops the revision starting on `on` left with a new gap over `band`,
 *  those of `dayType` alone. */
export function useTimetableRevisionNewGaps(
  agencyId: number | null,
  on: string,
  dayType: RevisionDayType,
  band: NewGapBand,
): UseQueryResult<TimetableRevisionNewGaps> {
  const query = new URLSearchParams({
    on,
    day_type: dayType,
    from_hour: String(band.fromHour),
    to_hour: String(band.toHour),
    gap_min: String(band.gapMin),
  }).toString();
  return useQuery({
    queryKey: ["timetable-revision-new-gaps", agencyId, on, dayType, band.fromHour, band.toHour, band.gapMin],
    queryFn: ({ signal }) =>
      apiGet<TimetableRevisionNewGaps>(`/api/${agencyId}/timetable-revisions/new-gaps?${query}`, { signal }),
    enabled: agencyId != null,
    staleTime: 5 * 60 * 1000,
    placeholderData: (previous, previousQuery) => (previousQuery?.queryKey[2] === on ? previous : undefined),
  });
}

/** The active transfer pairs the agency arrives or departs in. */
export function useTransferPairs(agencyId: number | null): UseQueryResult<TransferPairsResponse> {
  return useQuery({
    queryKey: ["transfer-pairs", agencyId],
    queryFn: ({ signal }) => apiGet<TransferPairsResponse>(`/api/${agencyId}/transfer-pairs`, { signal }),
    enabled: agencyId != null,
    staleTime: 5 * 60 * 1000,
  });
}

/** One pair's reliability over the last closed days of `dayType`. */
export function useTransferReliability(
  agencyId: number | null,
  pairId: number | null,
  dayType: RevisionDayType | null,
): UseQueryResult<TransferReliability> {
  const query = dayType == null ? "" : `?${new URLSearchParams({ day_type: dayType }).toString()}`;
  return useQuery({
    queryKey: ["transfer-reliability", agencyId, pairId, dayType],
    queryFn: ({ signal }) =>
      apiGet<TransferReliability>(`/api/${agencyId}/transfer-pairs/${pairId}/reliability${query}`, { signal }),
    enabled: agencyId != null && pairId != null,
    staleTime: 5 * 60 * 1000,
  });
}

/** What the revision starting on `on` did to each route on `dayType`. */
export function useTimetableRevisionRoutes(
  agencyId: number | null,
  on: string,
  dayType: RevisionDayType,
): UseQueryResult<TimetableRevisionRoutes> {
  const query = new URLSearchParams({ on, day_type: dayType }).toString();
  return useQuery({
    queryKey: ["timetable-revision-routes", agencyId, on, dayType],
    queryFn: ({ signal }) =>
      apiGet<TimetableRevisionRoutes>(`/api/${agencyId}/timetable-revisions/routes?${query}`, { signal }),
    enabled: agencyId != null,
    staleTime: 5 * 60 * 1000,
    placeholderData: (previous, previousQuery) => (previousQuery?.queryKey[2] === on ? previous : undefined),
  });
}

export function useRoutes(agencyId: number | null): UseQueryResult<Route[]> {
  return useQuery({
    queryKey: ["routes", agencyId],
    queryFn: ({ signal }) =>
      apiGet<RoutesResponse>(`/api/${agencyId}/routes`, { signal }).then((r) => r.rows),
    enabled: agencyId != null,
    // Routes are quarterly-static, but a 1-hour staleTime froze empty
    // arrays (returned during a fresh deploy's initial ingest) for an
    // hour; users opened the filter picker and saw "該当なし" until // i18n-ignore: example in comment
    // they reloaded. 5 minutes keeps caching meaningful while letting
    // the picker recover on its own once load_static finishes.
    staleTime: 5 * 60 * 1000,
  });
}

export function useAgencies(): UseQueryResult<Agency[]> {
  return useQuery({
    queryKey: ["agencies"],
    queryFn: ({ signal }) => apiGet<Agency[]>("/api/agencies", { signal }),
    staleTime: 5 * 60 * 1000,
  });
}

export function useAgencyTotals(enabled: boolean): UseQueryResult<AgencyTotals> {
  return useQuery({
    queryKey: ["agencyTotals"],
    queryFn: ({ signal }) => apiGet<AgencyTotals>("/api/network/agency-totals", { signal }),
    enabled,
    staleTime: 5 * 60 * 1000,
  });
}

export function useReports(agencyId: number | null): UseQueryResult<ReportMeta[]> {
  return useQuery({
    queryKey: ["reports", agencyId],
    queryFn: ({ signal }) => apiGet<ReportMeta[]>(`/api/${agencyId}/reports`, { signal }),
    enabled: agencyId != null,
  });
}

function scopeKey(scope: Scope) {
  // The serializer names every scope field, so the cache key can never miss
  // one and serve stale data when that filter changes.
  return [scopeToQueryString(scope)];
}

/** The aggregates behind the scope controls rebuild on the analyze
 *  schedule, not per minute, so reopening a popover reuses a recent answer. */
const SCOPE_SUMMARY_STALE_MS = 5 * 60_000;

/** The scope controls' data. `enabled` stays false until a control is on
 *  screen, so a page load never pays for visuals nobody opened. */
export function useScopeSummary(
  agencyId: number | null,
  scope: Scope,
  enabled: boolean,
): UseQueryResult<ScopeSummary> {
  return useQuery({
    queryKey: ["scope-summary", agencyId, scopeSummaryQuery(scope)],
    queryFn: ({ signal }) =>
      apiGet<ScopeSummary>(`/api/${agencyId}/scope/summary?${scopeSummaryQuery(scope)}`, { signal }),
    enabled: enabled && agencyId != null,
    staleTime: SCOPE_SUMMARY_STALE_MS,
    placeholderData: keepPreviousData,
  });
}

/** How many of a period's days the agency's feed holds data on. Keyed on the
 *  period alone, since the count ignores every other condition, and never
 *  shows the previous period's answer: a count beside the wrong dates would
 *  misstate what the figures rest on. */
export function useScopeCoverage(
  agencyId: number | null,
  from: string,
  to: string,
  enabled: boolean,
): UseQueryResult<ScopeCoverage> {
  return useQuery({
    queryKey: ["scope-coverage", agencyId, from, to],
    queryFn: ({ signal }) =>
      apiGet<ScopeCoverage>(`/api/${agencyId}/scope/coverage?from=${from}&to=${to}`, { signal }),
    enabled: enabled && agencyId != null,
    staleTime: SCOPE_SUMMARY_STALE_MS,
  });
}

/** A report's own options beyond the scope: whether a ranking's groups
 *  observed too few times to trust join it, how many rows come back, and
 *  how late a departure must be for the delay certificate to list it. */
export type ReportOptions = {
  /** The Routes table: the figure it is sorted by. */
  sort?: RouteTableSort;
  includeSparse?: boolean;
  /** Route lists: keep route codes the current timetable no longer runs. */
  includeRetired?: boolean;
  /** Route lists: keep routes whose feed always reports zero delay. */
  includeZeroDelay?: boolean;
  /** The on-time list and the Routes table: the best end first instead of
   *  the API's default, the routes that need attention. */
  order?: "best";
  limit?: number;
  thresholdSec?: number;
};

/** The most rows a report lists in one response, not counting the routes a
 *  route list leaves out by default and was asked to keep, which come on top. */
export const REPORT_ROWS_MAX = 500;

export function reportQueryString(ctx: Scope, options: ReportOptions = {}): string {
  const parts = [scopeToQueryString(ctx)];
  if (options.sort) parts.push(`sort=${options.sort}`);
  if (options.includeSparse) parts.push("include_sparse=1");
  if (options.includeRetired) parts.push("include_retired=1");
  if (options.includeZeroDelay) parts.push("include_zero_delay=1");
  if (options.order) parts.push(`order=${options.order}`);
  if (options.limit != null) parts.push(`limit=${options.limit}`);
  if (options.thresholdSec != null) parts.push(`threshold_sec=${options.thresholdSec}`);
  return parts.filter(Boolean).join("&");
}

export function useReport(
  agencyId: number | null,
  reportType: string | null,
  ctx: Scope,
  options: ReportOptions = {},
): UseQueryResult<ReportResponse> {
  return useLocalizedQuery({
    queryKey: [
      "reports",
      agencyId,
      reportType,
      ...scopeKey(ctx),
      options.sort ?? null,
      !!options.includeSparse,
      !!options.includeRetired,
      !!options.includeZeroDelay,
      options.order ?? null,
      options.limit ?? null,
      options.thresholdSec ?? null,
    ],
    queryFn: ({ signal }) =>
      apiGet<ReportResponse>(`/api/${agencyId}/reports/${reportType}?${reportQueryString(ctx, options)}`, { signal }),
    enabled: agencyId != null && !!reportType,
    // Keep the prior report mounted while a new report type or filter change
    // loads, so callers can gate their skeleton on `isPending` (first load
    // only) instead of `isFetching` (every refetch), matching AnalysisTab's
    // report-switch UX to useNetworkSummary/useForecastOverview's.
    placeholderData: keepPreviousData,
  });
}

/** Step 3 of the passenger delay record: every trip `route` ran on `date`
 *  with a departure reading. Fetched once a route is chosen. */
export function useDelayRecordTrips(
  agencyId: number,
  date: string,
  route: string | null,
): UseQueryResult<DelayRecordTripsResponse> {
  return useQuery({
    queryKey: ["delay_record_trips", agencyId, date, route],
    queryFn: ({ signal }) => {
      const qs = new URLSearchParams({ date, route: route! });
      return apiGet<DelayRecordTripsResponse>(`/api/${agencyId}/delay_record/trips?${qs.toString()}`, { signal });
    },
    enabled: route != null,
    staleTime: 60 * 1000,
  });
}

/** Step 4 of the passenger delay record: the chosen trip's stops, each with
 *  the departure delay it recorded. Fetched once a trip is chosen. */
export function useDelayRecordStops(
  agencyId: number,
  date: string,
  route: string | null,
  trip: string | null,
): UseQueryResult<DelayRecordStopsResponse> {
  return useQuery({
    queryKey: ["delay_record_stops", agencyId, date, route, trip],
    queryFn: ({ signal }) => {
      const qs = new URLSearchParams({ date, route: route!, trip: trip! });
      return apiGet<DelayRecordStopsResponse>(`/api/${agencyId}/delay_record/stops?${qs.toString()}`, { signal });
    },
    enabled: route != null && trip != null,
    staleTime: 60 * 1000,
  });
}

/** High-frequency-only Excess Waiting Time / CoV / long-gap-rate panel data,
 *  rendered beside the `dwell_run` and `on_time` reports; callers gate
 *  `enabled` on one of those being the report in view rather than fetching
 *  this on every report. */
export function useHeadwayQuality(
  agencyId: number | null,
  ctx: Scope,
  enabled: boolean,
): UseQueryResult<HeadwayQualityResponse> {
  return useQuery({
    queryKey: ["headway-quality", agencyId, ...scopeKey(ctx)],
    queryFn: ({ signal }) =>
      apiGet<HeadwayQualityResponse>(`/api/${agencyId}/headway_quality?${scopeToQueryString(ctx)}`, { signal }),
    enabled: agencyId != null && enabled,
  });
}

/** Per-route minimum-performance-standard achievement rate / estimated
 *  bonus-or-deduction panel data -- an internal simulation only (see
 *  `PerformanceStandardsResponse.disclaimer`), rendered beside the route
 *  table and on a route's own page. `route` is that page's route: the API
 *  then judges that route alone instead of every route the agency has. */
export function usePerformanceStandards(
  agencyId: number | null,
  ctx: Scope,
  enabled: boolean,
  route?: string,
): UseQueryResult<PerformanceStandardsResponse> {
  const routeParam = route == null ? "" : `&route=${encodeURIComponent(route)}`;
  return useLocalizedQuery({
    queryKey: ["performance-standards", agencyId, ...scopeKey(ctx), route ?? null],
    queryFn: ({ signal }) =>
      apiGet<PerformanceStandardsResponse>(
        `/api/${agencyId}/performance_standards?${scopeToQueryString(ctx)}${routeParam}`,
        { signal },
      ),
    enabled: agencyId != null && enabled,
  });
}

/** Observed rain-vs-dry delay comparison, rendered beside the `dwell_run`
 *  report. `routes`/`dow` filters already apply
 *  server-side via `scopeToQueryString`, so no params beyond `ctx` are
 *  needed. */
export function useWeatherDelay(
  agencyId: number | null,
  ctx: Scope,
  enabled: boolean,
): UseQueryResult<WeatherDelayResponse> {
  return useLocalizedQuery({
    queryKey: ["weather-delay", agencyId, ...scopeKey(ctx)],
    queryFn: ({ signal }) =>
      apiGet<WeatherDelayResponse>(`/api/${agencyId}/weather_delay?${scopeToQueryString(ctx)}`, { signal }),
    enabled: agencyId != null && enabled,
  });
}

export function useOverviewSummary(
  agencyId: number | null,
  ctx: Scope,
): UseQueryResult<OverviewSummary> {
  return useQuery({
    queryKey: ["overview-summary", agencyId, ...scopeKey(ctx)],
    queryFn: ({ signal }) =>
      apiGet<OverviewSummary>(`/api/${agencyId}/overview/summary?${scopeToQueryString(ctx)}`, { signal }),
    enabled: agencyId != null,
  });
}

export function useNetworkSummary(ctx: Scope): UseQueryResult<NetworkSummary> {
  return useQuery({
    // The endpoint itself only reads from/to, but the key still spreads the
    // full scopeKey(ctx) rather than hand-picking [ctx.from, ctx.to], so it
    // stays in step if the endpoint starts honouring another scope field.
    queryKey: ["network-summary", ...scopeKey(ctx)],
    queryFn: ({ signal }) =>
      apiGet<NetworkSummary>(`/api/network/summary?from=${ctx.from}&to=${ctx.to}`, { signal }),
    staleTime: 60 * 1000,
    // Keep the prior range's table mounted while the new range loads, so stepping
    // the date pickers doesn't flicker the whole board through a Skeleton each change.
    placeholderData: keepPreviousData,
  });
}

/** `shape` picks the variant (系統) to show; the server shows the most
 *  observed one without it, or for a shape that is not the route's. */
export function useRouteShape(
  agencyId: number | null,
  route: string | null,
  ctx: Scope,
  shape: string | null = null,
): UseQueryResult<RouteShapeResponse> {
  return useLocalizedQuery({
    queryKey: ["route_shape", agencyId, route, shape, ...scopeKey(ctx)],
    queryFn: ({ signal }) => {
      const qs = new URLSearchParams(scopeToQueryString(ctx));
      qs.set("route", route!);
      if (shape) qs.set("shape", shape);
      return apiGet<RouteShapeResponse>(`/api/${agencyId}/route-shape?${qs.toString()}`, { signal });
    },
    enabled: agencyId != null && !!route,
    staleTime: 60 * 1000,
  });
}

/** Per-trip, per-stop delay for one route on one day.
 *
 *  `date` defaults to the route's own latest observed day, which is what the
 *  Marey diagram anchors on: the range filter's end date is often a day the
 *  route did not run, and an empty diagram teaches nothing.
 */
export function useRouteTrips(
  agencyId: number | null,
  routeCode: string | null,
  options: { date?: string | null; timeBand?: TimeBand } = {},
): UseQueryResult<RouteTripsResponse> {
  const { date = null, timeBand = "all" } = options;
  return useQuery({
    queryKey: ["route_trips", agencyId, routeCode, date, timeBand],
    queryFn: ({ signal }) => {
      const qs = new URLSearchParams();
      if (date) qs.set("date", date);
      if (timeBand !== "all") qs.set("time_band", timeBand);
      const query = qs.toString();
      return apiGet<RouteTripsResponse>(
        `/api/${agencyId}/today/route/${encodeURIComponent(routeCode!)}/trips${query ? `?${query}` : ""}`,
        { signal },
      );
    },
    enabled: agencyId != null && !!routeCode,
    staleTime: 60 * 1000,
  });
}
export function useRouteStopProfile(
  agencyId: number | null,
  routeCode: string | null,
): UseQueryResult<RouteStopProfileResponse> {
  return useQuery({
    queryKey: ["route_stop_profile", agencyId, routeCode],
    queryFn: ({ signal }) =>
      apiGet<RouteStopProfileResponse>(
        `/api/${agencyId}/today/route/${encodeURIComponent(routeCode!)}/stop-profile`,
        { signal },
      ),
    enabled: agencyId != null && !!routeCode,
    staleTime: 60 * 1000,
    // Feeds the operations map's delay gradient beside live trip positions.
    // staleTime alone never refetches on its own, so without an interval the
    // gradient would freeze at selection time while the trips beside it keep
    // moving. Slower than those trip layers on purpose: this is an average
    // over the whole service day so far, which moves far less per minute
    // than a position does, and recomputing it rescans the day.
    refetchInterval: 60_000,
  });
}

export function useTodayRouteSummary(
  agencyId: number | null,
  options: { autoRefresh: boolean; everyMs?: number } = { autoRefresh: true },
): UseQueryResult<RouteSummaryResponse> {
  return useQuery({
    queryKey: ["today_route_summary", agencyId],
    queryFn: ({ signal }) => apiGet<RouteSummaryResponse>(`/api/${agencyId}/today/route-summary`, { signal }),
    enabled: agencyId != null,
    refetchInterval: options.autoRefresh ? (options.everyMs ?? 30_000) : false,
  });
}

export function useLiveTrips(
  agencyId: number | null,
  options: { autoRefresh: boolean } = { autoRefresh: true },
): UseQueryResult<LiveTripsResponse> {
  return useQuery({
    queryKey: ["live_trips", agencyId],
    queryFn: ({ signal }) => apiGet<LiveTripsResponse>(`/api/${agencyId}/delays/live`, { signal }),
    enabled: agencyId != null,
    refetchInterval: options.autoRefresh ? 30_000 : false,
  });
}

/** Today's hours by the loaded timetable, which the empty live map is judged
 *  by. Keyed by the service date the caller's clock is in, so the hours are
 *  read afresh when the day turns over at the cutover; the server answers for
 *  its own service day, which the response names. Polled at the pace the
 *  server caches them, so a timetable load shows within one cache lifetime. */
export function useServiceHours(
  agencyId: number | null,
  serviceDate: string,
): UseQueryResult<ServiceHoursResponse> {
  return useQuery({
    queryKey: ["service_hours", agencyId, serviceDate],
    queryFn: ({ signal }) => apiGet<ServiceHoursResponse>(`/api/${agencyId}/today/service-hours`, { signal }),
    enabled: agencyId != null,
    staleTime: 5 * 60_000,
    refetchInterval: 5 * 60_000,
  });
}

/** One service day of playback frames. The server resolves the day (its
 *  latest observed JST date) so the client never has to guess which day has
 *  coverage; `staleTime` is generous because a finished day never changes. */
export function useTimeline(
  agencyId: number | null,
  enabled: boolean,
  routes: readonly string[] = [],
): UseQueryResult<DelayTimelineResponse> {
  // The same comma list every scope endpoint takes. It is part of the key, so a
  // different selection fetches its own frames instead of reusing another's.
  const routeList = routes.map(encodeURIComponent).join(",");
  return useQuery({
    queryKey: ["delay_timeline", agencyId, routeList],
    queryFn: ({ signal }) =>
      apiGet<DelayTimelineResponse>(
        `/api/${agencyId}/delays/timeline${routeList ? `?routes=${routeList}` : ""}`,
        { signal },
      ),
    enabled: agencyId != null && enabled,
    staleTime: 10 * 60 * 1000,
  });
}

export function useLiveTripProgress(
  agencyId: number | null,
  tripId: string | null,
): UseQueryResult<LiveTripProgressResponse> {
  return useQuery({
    queryKey: ["live_trip_progress", agencyId, tripId],
    queryFn: ({ signal }) => {
      const qs = new URLSearchParams({ trip_id: tripId! });
      return apiGet<LiveTripProgressResponse>(`/api/${agencyId}/delays/live-progress?${qs.toString()}`, { signal });
    },
    enabled: agencyId != null && !!tripId,
    refetchInterval: 30_000,
  });
}

// ─── Conversation + chip hooks ───────────────────────────────────────────────

/**
 * True when the current session is authenticated.
 * Reuses the `useSession` hook from auth.ts (returns null on 401).
 */
export function useIsAuthenticated(): boolean {
  const { data } = useSession();
  return Boolean(data?.user_id);
}

/**
 * True when an admin has approved this caller for LLM-backed features.
 *
 * Every LLM endpoint rejects an unapproved caller server-side, so this is a
 * UI-affordance check, not a security boundary: use it to avoid offering (or
 * auto-firing) a request that is guaranteed to come back 403. The flag
 * defaults to false for every new account, so an unguarded LLM affordance is
 * broken for the majority of callers rather than an edge case.
 */
export function useIsLlmApproved(): boolean {
  const { data } = useSession();
  return data?.llm_approved === true;
}

function toServerLikeConversation(t: AnonThread): Conversation {
  return {
    conversation_id: t.client_id,
    user_id: null,
    agency_id: t.agency_id,
    title: t.title,
    filter_ctx: t.filter_ctx,
    pinned: t.pinned,
    created_at: t.created_at,
    updated_at: t.updated_at,
  };
}

export function useConversations(agencyId: number): UseQueryResult<Conversation[]> {
  const authed = useIsAuthenticated();
  return useQuery({
    queryKey: ["conversations", agencyId, authed ? "server" : "anon"],
    queryFn: async ({ signal }) => {
      if (authed) {
        return apiGet<Conversation[]>(`/api/${agencyId}/conversations`, { signal });
      }
      // Anonymous: read from localStorage; shape-convert to Conversation
      return conversationsAnon.list(agencyId).map(toServerLikeConversation);
    },
    enabled: agencyId > 0,
    staleTime: 5_000,
  });
}

/** A conversation as its filter saves will leave it: a refetch while one is
 *  in flight or queued must not show the filter it is replacing. */
function withPendingFilter(conversation: Conversation): Conversation {
  const pending = pendingThreadFilter(conversation.conversation_id);
  return pending ? { ...conversation, filter_ctx: pending } : conversation;
}

/** An open thread's filter, saved as it is edited (`api/threadFilterSaver.ts`)
 *  and shown at once through the conversation's cached copy. `flush` resolves
 *  once the thread's saves have landed, and rejects if the last one failed. */
export function useThreadFilter(agencyId: number) {
  const authed = useIsAuthenticated();
  const qc = useQueryClient();
  function save(threadId: string, filter: FilterCtx) {
    qc.setQueryData<{ conversation: Conversation; messages: ConvMessage[] } | null>(
      ["conversation", agencyId, threadId, authed ? "server" : "anon"],
      (old) => (old ? { ...old, conversation: { ...old.conversation, filter_ctx: filter } } : old),
    );
    const write: FilterWrite = authed
      ? (next) => apiPatch<Conversation>(`/api/${agencyId}/conversations/${threadId}`, { filter_ctx: next })
      : async (next) => {
          if (!conversationsAnon.update(threadId, { filter_ctx: next })) throw new Error("thread not found");
        };
    saveThreadFilter(threadId, filter, write, () => {
      void qc.invalidateQueries({ queryKey: ["conversations", agencyId] });
      void qc.invalidateQueries({ queryKey: ["conversation", agencyId, threadId] });
    });
  }
  return { save, flush: flushThreadFilter };
}

export function useConversation(
  agencyId: number,
  conversationId: string | null,
): UseQueryResult<{ conversation: Conversation; messages: ConvMessage[] } | null> {
  const authed = useIsAuthenticated();
  return useQuery({
    queryKey: ["conversation", agencyId, conversationId, authed ? "server" : "anon"],
    queryFn: async ({ signal }) => {
      if (!conversationId) return null;
      if (authed) {
        const [conv, msgs] = await Promise.all([
          apiGet<Conversation>(`/api/${agencyId}/conversations/${conversationId}`, { signal }),
          apiGet<ConvMessage[]>(`/api/${agencyId}/conversations/${conversationId}/messages`, { signal }),
        ]);
        return { conversation: withPendingFilter(conv), messages: msgs };
      }
      const anon = conversationsAnon.get(conversationId, agencyId);
      if (!anon) return null;
      return { conversation: withPendingFilter(toServerLikeConversation(anon)), messages: anon.messages };
    },
    enabled: agencyId > 0 && Boolean(conversationId),
  });
}

export function useCreateConversation(agencyId: number) {
  const authed = useIsAuthenticated();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (vars: { title: string; filter_ctx: FilterCtx }) => {
      if (authed) {
        return apiPost<Conversation>(`/api/${agencyId}/conversations`, vars);
      }
      const anon = conversationsAnon.create(agencyId, vars.title, vars.filter_ctx);
      return toServerLikeConversation(anon);
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["conversations", agencyId] }),
  });
}

export function useUpdateConversation(agencyId: number) {
  const authed = useIsAuthenticated();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (vars: {
      id: string;
      patch: Partial<Pick<Conversation, "title" | "pinned" | "filter_ctx">>;
    }) => {
      if (authed) {
        return apiPatch<Conversation>(`/api/${agencyId}/conversations/${vars.id}`, vars.patch);
      }
      const updated = conversationsAnon.update(vars.id, vars.patch);
      if (!updated) throw new Error("thread not found");
      return toServerLikeConversation(updated);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["conversations", agencyId] });
      qc.invalidateQueries({ queryKey: ["conversation", agencyId] });
    },
  });
}

export function useDeleteConversation(agencyId: number) {
  const authed = useIsAuthenticated();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => {
      cancelThreadFilter(id);
      if (authed) {
        return apiDelete<{ ok: true }>(`/api/${agencyId}/conversations/${id}`);
      }
      conversationsAnon.delete(id);
      return { ok: true as const };
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["conversations", agencyId] }),
  });
}

/** Build a user-bubble label for a structured (builder) submission that's
 *  fully translated — no raw ``metric=avg_delay`` machine strings.
 *  Reads from ``ask.build_labels`` in the active locale.
 */
function builderSummary(tool: string, args: Record<string, unknown>): string {
  const t = i18n.t.bind(i18n);
  const toolLabel = t(`ask.build_labels.tools.${tool}`, { defaultValue: tool });
  const pairs: string[] = [];
  for (const [k, v] of Object.entries(args).slice(0, 4)) {
    const keyLabel = t(`ask.build_labels.${k}`, { defaultValue: k });
    let valLabel: string;
    if (typeof v === "string") {
      valLabel = t(`ask.build_labels.values.${v}`, { defaultValue: v });
    } else if (typeof v === "boolean") {
      valLabel = v ? t("common.yes") : t("common.no");
    } else {
      valLabel = String(v);
    }
    pairs.push(`${keyLabel}: ${valLabel}`);
  }
  return pairs.length
    ? t("ask.build_labels.summary_with_args", { tool: toolLabel, args: pairs.join(", ") })
    : t("ask.build_labels.summary", { tool: toolLabel });
}

type AppendMessageVars = {
  conversationId: string;
  tool: string;
  args: Record<string, unknown>;
  /** Human-readable label for the user bubble (e.g. from card buildSummary).
   *  When present, sent as `user_summary` to the server and used as the
   *  rendered_summary for the anonymous path instead of the machine-generated
   *  builderSummary() fallback. */
  user_summary?: string;
  /** Current filter context (date range + routes). Sent with a signed-out
   *  card so the backend scopes it as a stored thread's filters scope one. */
  filter_ctx?: FilterCtx;
};

export function useAppendMessage(agencyId: number) {
  const authed = useIsAuthenticated();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (vars: AppendMessageVars): Promise<AppendMessageResult> => {
      // Use caller-supplied user_summary (card's buildSummary) when
      // available; fall back to the machine-generated builderSummary() only if
      // absent.  This ensures the user bubble shows a human-readable label
      // instead of raw key=value machine strings.
      const humanLabel = vars.user_summary ?? builderSummary(vars.tool, vars.args);

      if (authed) {
        return apiPost<AppendMessageResult>(
          `/api/${agencyId}/conversations/${vars.conversationId}/messages`,
          { tool: vars.tool, args: vars.args, user_summary: humanLabel },
        );
      }
      // Signed out, the thread lives only in this browser: the card is
      // answered without being stored, scoped by the thread's filters as a
      // stored thread's are, and kept here with its method stamp.
      const card = await apiPost<CardAnswer>(`/api/${agencyId}/ask/card`, {
        tool: vars.tool,
        args: vars.args,
        filter_ctx: vars.filter_ctx ?? {},
      });

      const now = new Date().toISOString();
      const baseId = -(Date.now());
      const userMsg: ConvMessage = {
        message_id: baseId,
        conversation_id: vars.conversationId,
        role: "user",
        chip_id: null,
        tool: vars.tool,
        args: vars.args,
        signature_hash: null,
        result: null,
        rendered_summary: humanLabel,
        conditions: null,
        definition: null,
        created_at: now,
      };
      const asstMsg: ConvMessage = {
        message_id: baseId - 1,
        conversation_id: vars.conversationId,
        role: "assistant",
        chip_id: null,
        ...card,
        created_at: now,
      };
      conversationsAnon.appendMessage(vars.conversationId, userMsg);
      conversationsAnon.appendMessage(vars.conversationId, asstMsg);
      return { user: userMsg, assistant: asstMsg };
    },
    onSuccess: (_result: AppendMessageResult, vars: AppendMessageVars) => {
      qc.invalidateQueries({ queryKey: ["conversation", agencyId, vars.conversationId] });
      qc.invalidateQueries({ queryKey: ["conversations", agencyId] });
    },
  });
}

export function useFollowupEnabled(agencyId: number | null) {
  return useQuery({
    queryKey: ["ask-followup-enabled", agencyId],
    queryFn: ({ signal }) =>
      apiGet<{ enabled: boolean; max_question_chars: number }>(
        `/api/${agencyId}/ask/followup-enabled`,
        { signal },
      ),
    enabled: agencyId != null,
    staleTime: 60 * 60 * 1000,
  });
}

/**
 * Ask a follow-up question grounded on a stored assistant message.
 *
 * Signed-in and admin-approved only: the endpoint rejects anyone else with a
 * 403 before it looks at the request body, so there is no anonymous
 * inline-context variant to send. Callers gate the affordance itself on
 * {@link useIsLlmApproved} rather than letting a doomed request fire.
 */
export function useFollowup(agencyId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (vars: {
      conversationId: string;
      contextMessageId: number;
      contextRowIndex?: number;
      question: string;
    }) =>
      apiPost<AppendMessageResult>(
        `/api/${agencyId}/conversations/${vars.conversationId}/followup`,
        { question: vars.question, context_message_id: vars.contextMessageId, context_row_index: vars.contextRowIndex },
      ),
    onSuccess: (_result, vars) => {
      qc.invalidateQueries({ queryKey: ["conversation", agencyId, vars.conversationId] });
      qc.invalidateQueries({ queryKey: ["conversations", agencyId] });
    },
  });
}

export function useMigrateAnon(agencyId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const threads = conversationsAnon.exportAll();
      if (threads.length === 0) return { inserted: 0 };
      const r = await apiPost<{ inserted: number }>(
        `/api/${agencyId}/conversations/migrate-anon`,
        { threads },
      );
      if (r.inserted > 0) conversationsAnon.clearAll();
      return r;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["conversations", agencyId] }),
  });
}

export function useMlEvaluations(): UseQueryResult<MlEvaluations> {
  return useLocalizedQuery({
    queryKey: ["ml-evaluations"],
    queryFn: ({ signal }) => apiGet<MlEvaluations>("/api/ml/evaluations", { signal }),
  });
}
