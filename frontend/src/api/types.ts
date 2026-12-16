import type { CorridorPoint, NotRead } from "../pages/corridors/corridorsApi";
import type { OperatorObserved } from "../pages/places/placesApi";
import type { SupplyDayType } from "../tabs/supply/supplyApi";
import type { RouteTableOrder, RouteTableSort } from "../routes/destinations";
import type { DowFilter, TimeBand } from "./scope";
import type { Band } from "./timeBands";

/** Which figures an agency's feed can support (pipeline.reports.capability):
 *  `basic` feeds carry on-time data only, so the timetable-matched figures
 *  are stated as outside the tier rather than given a pipeline reason. */
export type CapabilityTier = "full" | "basic";

export type Agency = {
  agency_id: number;
  agency_name: string;
  feed_url: string;
  static_url: string | null;
  latest_data_date: string | null;
  capability_tier: CapabilityTier;
};

type RouteBucket = "anomaly" | "watch" | "normal" | "no_baseline";

/** One route today, over every service id its observations carry, against
 *  its closed days of today's timetable class. */
export type RouteSummary = {
  route_code: string;
  avg_delay_sec: number;
  worst_delay_sec: number;
  trips_observed: number;
  samples: number;
  last_seen_at: string | null;
  baseline_avg_sec: number | null;
  baseline_p90_sec: number | null;
  // Observation count behind the baseline itself, independent of `samples`
  // (today's count) and of `low_confidence` (which judges only today's
  // count) — null when there is no baseline at all.
  baseline_samples: number | null;
  deviation_sec: number | null;
  bucket: RouteBucket;
  low_confidence: boolean;
  has_baseline: boolean;
  late5_pct?: number | null;
};

export type RouteSummaryResponse = {
  latest_captured_at: string | null;
  date: string | null;
  routes: RouteSummary[];
  /** Feed-health summed over the 7 calendar days ending at the latest analyzed
   * date (not a single day): raw observations and how many were implausible
   * (frozen/stale-feed delay spikes) and clamped out. */
  raw_samples: number;
  clamp_count: number;
};

export type LiveTrip = {
  trip_id: string;
  route_code: string | null;
  service_type: string | null;
  scheduled_time: string | null;
  dep_delay: number;
  captured_at: string;
  stop_id: string | null;
  stop_sequence: number;
  stop_name: string | null;
  stop_lat: number | null;
  stop_lon: number | null;
  headsign: string | null;
  direction_id?: number | null;
};

type LiveTripProgressStop = {
  stop_sequence: number;
  stop_id: string | null;
  stop_name: string | null;
  stop_lat: number | null;
  stop_lon: number | null;
  scheduled_time: string | null;
  dep_delay: number;
  reported_at: string;
};

export type LiveTripProgressResponse = {
  trip_id: string;
  route_code: string | null;
  headsign: string | null;
  direction_id: number | null;
  latest_captured_at: string | null;
  stops: LiveTripProgressStop[];
};

/** One stop's pooled delay inside one day-playback frame. `samples` counts
 *  observed trip visits to this stop in the bucket, not feed polls. */
type TimelinePoint = {
  stop_id: string;
  stop_name: string | null;
  lon: number;
  lat: number;
  avg_delay_min: number;
  samples: number;
};

/** One time bucket of the service day. Frames are dense over 05:00–24:00, so
 *  an empty `points` is a statement about that hour, not a gap in the list;
 *  `mean_delay_min` is null exactly then. */
export type TimelineFrame = {
  t: string;
  points: TimelinePoint[];
  mean_delay_min: number | null;
  samples: number;
};

export type DelayTimelineResponse = {
  date: string;
  step_minutes: number;
  frames: TimelineFrame[];
};

/** `GET /today/service-hours`: the service day in progress (YYYY-MM-DD, by
 *  the server's clock) and, as UTC instants, when its first trip leaves and
 *  its last trip arrives by the loaded timetable. `hours` is null when the
 *  timetable runs no trip that day. */
export type ServiceHoursResponse = {
  date: string;
  hours: { first_departure_at: string; last_arrival_at: string } | null;
};

export type LiveTripsResponse = {
  latest_captured_at: string | null;
  rows: LiveTrip[];
  /** More trips were reporting than `rows` holds. */
  truncated: boolean;
};

export type RouteShapeStop = {
  stop_sequence: number;
  stop_name: string;
  /** Optional GTFS identifiers — surfaced in the unified map tooltip
   *  (when present) so route mode shows the same fields as heatmap mode. */
  stop_id?: string | null;
  stop_code?: string | null;
  platform_code?: string | null;
  lon: number;
  lat: number;
  avg_min: number | null;
  samples: number;
};

/** Stop on the chosen shape with no observations in the current window —
 *  rendered as a hollow marker so the route topology stays visible. */
type UnobservedStop = {
  stop_sequence: number;
  stop_name: string;
  stop_id?: string | null;
  stop_code?: string | null;
  platform_code?: string | null;
  lon: number;
  lat: number;
};

/** One stopping pattern (系統, a GTFS shape) the window observed, with its
 *  share of the route's observations. */
export type RouteVariant = {
  shape_id: string;
  first_stop_name: string;
  last_stop_name: string;
  stop_count: number;
  samples: number;
  share_pct: number;
};

/** The mean increase in departure delay between two consecutive stops, over
 *  the trip-days observed at both. */
export type RouteSegment = {
  from_sequence: number;
  to_sequence: number;
  increase_min: number;
  pairs: number;
};

export type RouteShapeResponse = {
  scope_applied?: ScopeApplied;
  route: string;
  /** The variant the stops belong to; null when no trip has a shape. */
  shape_id?: string | null;
  /** Every variant the window observed, most observed first. */
  variants?: RouteVariant[];
  /** The shown variant's segments, in stop order. The one leaving the first
   *  stop is never measured. */
  segments?: RouteSegment[];
  /**
   * Real road geometry from GTFS shapes when loaded; null otherwise.
   * LineString when the route has one observed shape variant (系統);
   * MultiLineString when it has several (e.g. an express bus with multiple
   * stopping patterns) — every observed variant renders, not just the
   * most-frequent one. Consumers flatten the coords for bounds-fitting.
   */
  geometry: GeoJSON.LineString | GeoJSON.MultiLineString | null;
  stops: RouteShapeStop[];
  /** Stops on the chosen shape with no delay observations yet. Optional
   *  for back-compat with cached responses. */
  unobserved_stops?: UnobservedStop[];
};

type ResponseCtx = {
  from: string;
  to: string;
  dow: string;
  time_band: string;
  service?: string;
  routes?: readonly string[];
};

/** Every report `GET /api/{agency_id}/reports/{report_type}` serves --
 *  api/routers/reports.py's `_REPORT_TYPES` is the single source of truth,
 *  and the endpoint 404s on anything outside it. The Analysis tab lists
 *  `route_forecast` alongside these, but that one is served by /forecast and
 *  is deliberately not a member here. */
export type ReportType =
  | "route_table"
  | "ranking"
  | "ranking_best"
  | "on_time"
  | "worst_5min"
  | "trend"
  | "compare_ranking"
  | "route_delay"
  | "dwell_run"
  | "council_summary"
  | "delay_certificate";

/** One observed stop of one trip, as a point on a time-distance diagram. */
type RouteTripStop = {
  stop_id: string | null;
  stop_sequence: number;
  /** Seconds since the service day's 00:00, not a clock string: a GTFS
   *  post-midnight continuation (25:30) has no same-day "HH:MM" form, and a
   *  time axis needs a number anyway. Null when the row carries no usable
   *  scheduled time. */
  scheduled_sec: number | null;
  /** `scheduled_sec + delay_sec`; null whenever `scheduled_sec` is. */
  observed_sec: number | null;
  delay_sec: number;
};

export type RouteTrip = {
  trip_id: string;
  scheduled_time: string | null;
  headsign: string | null;
  avg_delay_sec: number;
  samples: number;
  /** Ordered by stop_sequence — this is the drawing order of the trip's
   *  polyline in the Marey diagram. */
  stops: RouteTripStop[];
};

export type RouteTripsResponse = {
  scope_applied?: ScopeApplied;
  date: string | null;
  time_band: TimeBand;
  /** True when the route ran more trips than the endpoint will return, or its
   *  kept trips together carry more stops than its per-response stop budget,
   *  and the least-delayed tail was dropped either way. */
  truncated: boolean;
  trips: RouteTrip[];
};
export type RouteStopProfileRow = {
  stop_sequence: number;
  stop_id?: string | null;
  stop_name: string | null;
  avg_delay_sec: number;
  samples: number;
  cohort_avg_delay_sec?: number | null;
  cohort_route_count?: number;
  /** Total observation count backing `cohort_avg_delay_sec` (pooled across
   *  every route in the cohort) — distinct from `cohort_route_count`, which
   *  only counts how many DISTINCT routes contributed. */
  cohort_samples?: number;
  /** True when `cohort_samples` is too thin to trust `cohort_avg_delay_sec`
   *  (a lower floor than the route-level LOW_CONFIDENCE_SAMPLES — see
   *  api.triage.COHORT_LOW_CONFIDENCE_SAMPLES). Independent of `is_outlier`,
   *  which only gates on `cohort_route_count >= 2`. */
  cohort_low_confidence?: boolean;
  is_outlier?: boolean;
};
export type RouteStopProfileResponse = {
  date: string | null;
  stops: RouteStopProfileRow[];
};

export type ReportMeta = {
  report_type: ReportType;
  rendered_at: string;
};

/** Which on-time/late tolerance (and the shared dedup/exclusion rule) a
 *  report or comparison view's numbers actually used -- always present, but
 *  `preset`/`early_tolerance_sec`/`late_tolerance_sec` are `null` for report
 *  types with no on-time/late tolerance concept (e.g. `ranking`, `trend`).
 *  `method_version` names the analysis method the figures were made with;
 *  `source` whether they came from the aggregates or a live scan;
 *  `built_at` (ISO instant) when the aggregates were last built, `null` for a
 *  live scan or when no build is recorded.
 *  See pipeline/reports/definition.py, the single source of truth these
 *  values are resolved from. */
export type DefinitionMeta = {
  preset: string | null;
  early_tolerance_sec: number | null;
  late_tolerance_sec: number | null;
  /** How many seconds early a departure must be for the early-departure rate
   *  to count it, on the reports that show that rate; null elsewhere. */
  early_departure_sec: number | null;
  exclusion_threshold_sec: number;
  measurement_point: string;
  dedup_rule: string;
  method_version: string;
  source: "aggregates" | "live";
  built_at: string | null;
  /** What the figures are made from: `"feed_prediction"`, the delays the
   *  operator's feed last predicted for each stop. A string, so a basis this
   *  build has no words for is shown as sent. */
  value_basis: string;
  /** The timetables in force over the request's days, each listed agency's
   *  adding up to the range; null when the API named none. */
  timetable_versions: TimetableVersion[] | null;
  /** Which ingest source each of the request's days' observations came from,
   *  per listed agency, adding up to the range; null when the API named none. */
  source_mix: SourceMix[] | null;
  /** Each listed agency's realtime completeness and clamp share over the
   *  period; null when the API stated none, and absent from a definition
   *  saved before the stamp carried them. */
  feed_quality?: FeedQuality[] | null;
  /** Beside aggregates, the period's dates before each listed agency's
   *  retention floor, with the method each was frozen under, whether or not
   *  it is the current one; null when the period reaches no such date, for a
   *  live scan, and absent from a definition saved before the stamp carried
   *  them. */
  pre_floor_methods?: PreFloorMethod[] | null;
  /** The newest prediction validation recorded for each listed agency,
   *  whatever the request's dates; null when none is recorded, and absent
   *  from a definition saved before the stamp carried them. */
  prediction_validations?: PredictionValidation[] | null;
};

/** An agency's feed's kept delays held against the passages its vehicles
 *  were observed making on the service dates `from_date` to `to_date`:
 *  `on_time_offset_pt` is how many points the on-time rate from the kept
 *  delays stood above the one from the observed delays, negative when below,
 *  unrounded, under the window the tolerances name (`early_tolerance_sec`
 *  null: any early departure). See pipeline/reports/definition.py's
 *  PredictionValidation. */
export type PredictionValidation = {
  agency_id: number;
  from_date: string;
  to_date: string;
  early_tolerance_sec: number | null;
  late_tolerance_sec: number;
  on_time_offset_pt: number;
};

/** Dates of the period before an agency's retention floor, whose aggregates
 *  stand as analyze last built them, and the method they were built under:
 *  the one in force when the drop that made them final was recorded. A null
 *  `method_version` means that drop recorded none, so the method is unknown.
 *  See pipeline/reports/definition.py's PreFloorMethod. */
export type PreFloorMethod = {
  agency_id: number;
  from_date: string;
  to_date: string;
  method_version: string | null;
};

/** Why a feed-quality coverage is null: no observation in the period, or why
 *  the agencies board cannot measure it (network.coverage_unknown_why). */
type CoverageMissing = "no_data" | "unreadable" | "unmatched" | "no_plan" | "no_plan_observed";

/** An agency's realtime completeness (`coverage_pct`, `observed_trips` of
 *  `coverage_planned_trips`, the agencies board's observation coverage) and
 *  the share of readings dropped as implausible (`clamp_pct`) over the
 *  period, for the whole agency, by the comparability gate's own rules. A
 *  null figure comes with its reason, never as 0. `coverage_low` and
 *  `clamp_high` are whether the gate flags the figure, against the
 *  thresholds in force when the stamp was made. See
 *  pipeline/reports/definition.py's FeedQuality. */
export type FeedQuality = {
  agency_id: number;
  coverage_pct: number | null;
  observed_trips: number | null;
  coverage_planned_trips: number | null;
  coverage_missing: CoverageMissing | null;
  coverage_low: boolean;
  clamp_pct: number | null;
  clamp_missing: "no_data" | null;
  clamp_high: boolean;
  min_coverage_pct: number;
  max_clamp_pct: number;
};

/** How many of the request's days an agency's observations came mostly from
 *  the collector's archive (every poll it made) or from the live path (only
 *  what the app received in real time), and on how many none was recorded. */
export type SourceMix = {
  agency_id: number;
  archive_days: number;
  live_days: number;
  none_days: number;
};

/** A timetable an agency's observations were ingested against, and on how
 *  many of the request's days it was the one most of them carried. `name` is
 *  the loaded zip's version name and `fetched_on` (ISO date) the day it says
 *  the zip was fetched; `name` is null for the days with none recorded.
 *  `content_hash` is the first digits of the hash of the content the
 *  timetable archive maps the name to: null for a name it does not map, and
 *  absent from a definition saved before the stamp carried it. */
export type TimetableVersion = {
  agency_id: number;
  name: string | null;
  fetched_on: string | null;
  days: number;
  content_hash?: string | null;
};

/** A report cell the backend computes as a Python `Decimal` (chosen so its
 *  rounding matches Postgres `ROUND`'s half-up behaviour). `ReportResponse.
 *  rows` is an untyped `list` on the Python side, so a bare `Decimal` is
 *  serialised as a JSON *string* while the plain `int` columns beside it stay
 *  JSON numbers. Coerce with `Number()` before arithmetic or formatting. */
type DecimalCell = number | string;

/** The service slot of a per-route report row: the service filter every row
 *  was computed under, or null without one. A row is one route over all of
 *  its observations, never a slice of them under one timetable. */
type RowService = string | null;

/** `ranking` and `ranking_best` -- same columns, opposite sort order.
 *  `route_delay` shares them, sorted like `ranking`.
 *  `p50_min`/`p90_min` are null when the merged histogram can't resolve a
 *  percentile; `avg_min` always resolves (the >20-sample gate). */
export type RankingRow = [
  route_code: string,
  service: RowService,
  avg_min: DecimalCell,
  p50_min: DecimalCell | null,
  p90_min: DecimalCell | null,
  samples: number,
];

/** `on_time`. The trailing pair is a display-layer caveat from
 *  pipeline/stats.py: `margin_pp` is the half-width of `on_time_pct`'s 95%
 *  Wilson interval in percentage points, and `low_confidence` says it is too
 *  wide to trust the percentage. */
type OnTimeRow = [
  route_code: string,
  service: RowService,
  on_time_pct: DecimalCell,
  avg_min: DecimalCell,
  samples: number,
  low_confidence: boolean,
  margin_pp: number,
];

/** `route_table` -- the Routes screen's table, one row per route sorted by
 *  the request's `sort`. `late5_pct` and `late5_count` are the departures
 *  over five minutes late; `early_pct` the departures more than the
 *  definition's `early_departure_sec` early; the trailing pair is the
 *  on-time rate's caveat, as on `on_time` rows. */
type RouteTableRow = [
  route_code: string,
  avg_min: DecimalCell,
  on_time_pct: DecimalCell,
  late5_pct: DecimalCell,
  late5_count: number,
  samples: number,
  early_pct: DecimalCell,
  low_confidence: boolean,
  margin_pp: number,
];

/** `worst_5min` -- routes ranked by count of severely-late observations. */
type Worst5MinRow = [
  route_code: string,
  service: RowService,
  late5_count: number,
  avg_min: DecimalCell,
  samples: number,
];

/** `compare_ranking` -- per-route delay on the agency's 平日 days vs its
 *  土日祝 days (public holidays included), sorted by the absolute difference.
 *  Carries no service_type: the two day types replace the service filter. */ // i18n-ignore: JSDoc names the day types
type CompareRankingRow = [
  route_code: string,
  weekday_avg_min: DecimalCell,
  weekend_avg_min: DecimalCell,
  abs_delta_min: DecimalCell,
  signed_delta_min: DecimalCell,
  weekday_samples: number,
  weekend_samples: number,
];

/** `council_summary` -- exactly one row. `on_time_pct`/`avg_delay_min`/
 *  `samples`/`early_departure_pct` follow the whole scope (`scope_applied`);
 *  `planned_trips` through `service_delivered_pct` cover the whole agency for
 *  the dates (`delivered_scope_applied`). `on_time_pct`/`avg_delay_min`/
 *  `early_departure_pct` are null together when nothing matched the range;
 *  `executed_trips`/`service_delivered_pct` are null together when the
 *  delivered ratio isn't computable, which is never the same as zero.
 *  `early_departure_pct` counts the departures more than the definition's
 *  `early_departure_sec` early. */
export type CouncilSummaryRow = [
  on_time_pct: number | null,
  avg_delay_min: number | null,
  samples: number,
  planned_trips: number,
  executed_trips: number | null,
  service_delivered_pct: number | null,
  early_departure_pct: number | null,
];

/** `delay_certificate` -- one row per physical trip-run exceeding the
 *  threshold. `actual_time` is `scheduled_time` shifted by `dep_delay_sec`,
 *  and may carry a day-boundary suffix rather than being a bare clock time.
 *  The times are at the earliest stop the feed recorded for the trip:
 *  `stop_name` names it and `stop_is_first` says whether the timetable starts
 *  the trip there, both null when the loaded timetable does not name it. */
export type DelayCertificateRow = [
  agency_name: string,
  route_code: string,
  service_type: string | null,
  date: string,
  scheduled_time: string,
  actual_time: string,
  dep_delay_sec: number,
  stop_name: string | null,
  stop_is_first: boolean | null,
];

/** One trip a route ran on the passenger delay record's day
 *  (`GET /delay_record/trips`). `departure_sec` counts from the service day's
 *  00:00 and passes 24h after midnight. When the loaded timetable runs the
 *  trip that day (`matched`), it is the trip's origin departure, `terminal`
 *  is its last stop and `headsign` the feed's own note on it (a via point or
 *  line name as often as a destination) when that says more. Otherwise it is
 *  the schedule of its earliest recorded stop, which need not be where it
 *  began, and both are null. */
export type DelayRecordTrip = {
  trip_id: string;
  departure_sec: number | null;
  terminal: string | null;
  headsign: string | null;
  matched: boolean;
  observed_stops: number;
};

export type DelayRecordTripsResponse = {
  date: string;
  route: string;
  trips: DelayRecordTrip[];
  scope_applied: Record<string, boolean>;
};

/** One stop of the chosen trip, in stop order. `dep_delay` is its latest
 *  plausible departure reading, or null when it has none; `scheduled_sec` is
 *  the schedule that reading was measured against, else the timetable's.
 *  `stop_name` is null when the loaded timetable does not name it that day. */
export type DelayRecordStop = {
  stop_sequence: number;
  stop_name: string | null;
  scheduled_sec: number | null;
  dep_delay: number | null;
};

/** `GET /delay_record/stops`: `trip` is null and `stops` empty when the trip
 *  has no reading that day. */
export type DelayRecordStopsResponse = {
  date: string;
  route: string;
  agency_name: string;
  trip: DelayRecordTrip | null;
  stops: DelayRecordStop[];
  scope_applied: Record<string, boolean>;
};

/** One hour-of-day × date cell of the trend heatmap. `sum_delay_sec` is the
 *  cell's exact raw-seconds total, null until the aggregate row has been
 *  rebuilt since the column was introduced -- only a caller pooling several
 *  cells needs it. */
type TrendHourlyCell = {
  date: string;
  hour: number;
  avg_min: number | null;
  samples: number;
  sum_delay_sec?: number | null;
};

/** The dow × band grid the trend report reuses from the forecast summariser,
 *  minus the forecast-specific route ranking and disclaimer. */
type TrendDowBand = {
  grid: ForecastOverviewGridCell[];
  worst: ForecastOverviewWorst | null;
};

/** The `trend` report's single structured row -- unlike every other report,
 *  `rows` here is one object, not a list of tuples. */
export type TrendPayload = {
  days: TrendDay[];
  hourly: TrendHourlyCell[];
  dow_band: TrendDowBand;
};

/** Which scope fields the endpoint honoured, keyed by URL param name
 *  (api/scope_applied.py): a condition set in the scope but false here was
 *  not applied by this screen. */
type ScopeApplied = Partial<Record<string, boolean>>;

/** Why an agency's service-delivered rate is missing
 *  (pipeline.reports.service_delivered.DeliveredMissing). */
type DeliveredMissing =
  | "no_plan"
  | "feed_cannot_report"
  | "feed_unverified"
  | "feed_reports_no_cancellations"
  | "unreadable";

type ReportEnvelope<T extends ReportType, Row> = {
  scope_applied?: ScopeApplied;
  /** council_summary only: the scope its planned/executed/delivered figures
   *  honoured, narrower than `scope_applied`. Null for every other report. */
  delivered_scope_applied?: ScopeApplied | null;
  /** council_summary only: of the period's `window_days`, the `covered_days`
   *  a timetable plans, the only days its planned and executed trips count,
   *  and why a missing service-delivered rate is missing. */
  covered_days?: number | null;
  window_days?: number | null;
  delivered_missing?: DeliveredMissing | null;
  /** council_summary only: whether the agencies board ranks this agency over
   *  the same dates. Null for every other report, while the board's cached
   *  result does not list the agency yet, and when the board cannot be built. */
  comparability?: CouncilComparability | null;
  /** council_summary only: the corridors the agency runs along. Absent from
   *  a snapshot taken before the report had the section, which therefore
   *  says nothing of corridors. */
  corridors?: CouncilCorridors | null;
  report_type: T;
  rendered_at: string;
  text: string;
  rows: Row[];
  ctx?: ResponseCtx;
  definition: DefinitionMeta;
  /** How many groups (delay_certificate: trips) qualified before `limit` cut
   *  the list (route_table, ranking, ranking_best, on_time, compare_ranking,
   *  route_delay and delay_certificate), and, for route_table, ranking and
   *  ranking_best only, the observation count below which a group's figures
   *  are too thin to trust. */
  rows_total?: number | null;
  reliable_min_samples?: number | null;
  /** delay_certificate: whether the scope holds any observed departure, so an
   *  empty list can tell "no data" from "nothing left late". */
  observed?: boolean | null;
  /** Route lists: how many of the list's own rows are retired route codes,
   *  left out by default and kept on request; the same in every mode.
   *  route_table counts them over every route it ranks, whatever its sort
   *  or limit. */
  retired_rows?: number | null;
  /** Route lists: how many of the list's own rows are routes whose feed
   *  always reports zero delay, left out by default and kept on request;
   *  the same in every mode. */
  zero_delay_rows?: number | null;
  /** route_table only: the sort and order its rows are in, which a screen
   *  still showing this response while another sort loads labels them by. */
  sort?: RouteTableSort | null;
  order?: RouteTableOrder | null;
  /** route_table and on_time only (null elsewhere): each listed route's own
   *  figures over the 90 days before the period, under the same scope and
   *  on-time window. */
  reference?: RouteReferences | null;
  /** compare_ranking only (null elsewhere, and when the list keeps no route
   *  observed enough on both day types): the answer over every route the
   *  list keeps, whatever `limit` shows. */
  compare_summary?: CompareSummary | null;
};

/** The weekday and weekend means over every route a compare list keeps, and
 *  how many of those routes run later on each day type or print no gap. */
export type CompareSummary = {
  weekday_avg_min: number;
  weekend_avg_min: number;
  weekday_samples: number;
  weekend_samples: number;
  weekday_days: number;
  weekend_days: number;
  routes: number;
  weekday_later: number;
  weekend_later: number;
  even: number;
};

/** One route's figures over the reference window: null whenever `reason`
 *  names why the window cannot stand as the route's usual level. */
export type RouteReference = {
  on_time_pct: number | null;
  avg_min: number | null;
  /** The share of the route's observations more than five minutes late. */
  late5_pct: number | null;
  samples: number;
  reason: OverviewReferenceReason | null;
};

/** The reference window of a route list, and each listed route's figures over
 *  it. `reason` is set when no route can be compared: the window as a whole
 *  falls short, or it is `not_aggregated`, under a time band or an on-time
 *  window the aggregates cannot split, either of which would need a live scan
 *  of the whole window. That is decided before anything is read, so its
 *  counts are 0. */
export type RouteReferences = Omit<OverviewHeadlineReference, "avg_min" | "delta_min" | "delta_pct"> & {
  routes: Record<string, RouteReference>;
};

/** Discriminated on `report_type`: each report's `rows` element type is
 *  derived from what api/routers/reports.py actually returns for it, so a
 *  consumer narrows on `report_type` instead of casting `rows` blind. */
/** A report's figures without its prose, as a route page snapshot stores the
 *  agency's route lists: written in no language, so kept once. */
export type ReportFigures = WithoutProse<ReportResponse>;
type WithoutProse<R> = R extends unknown ? Omit<R, "text"> : never;

export type ReportResponse =
  | ReportEnvelope<"route_table", RouteTableRow>
  | ReportEnvelope<"ranking" | "ranking_best" | "route_delay", RankingRow>
  | ReportEnvelope<"on_time", OnTimeRow>
  | ReportEnvelope<"worst_5min", Worst5MinRow>
  | ReportEnvelope<"compare_ranking", CompareRankingRow>
  | ReportEnvelope<"trend", TrendPayload>
  | ReportEnvelope<"dwell_run", DwellRunPayload>
  | ReportEnvelope<"council_summary", CouncilSummaryRow>
  | ReportEnvelope<"delay_certificate", DelayCertificateRow>;

/** One route's pooled Excess Waiting Time / coefficient of variation /
 *  long-gap rate over the days in the request's range that it is
 *  high-frequency on, each by the timetable in force that day -- see
 *  pipeline/reports/headway_quality.py's compute_headway_quality. A route
 *  high-frequency on no such day never appears in this list at all. */
type HeadwayQualityRow = {
  route_code: string;
  ewt_sec: number | null;
  cov: number | null;
  long_gap_rate: number | null;
  samples: number;
  /** The class of day pooled, its main timetable's; null when every day is. */
  day_type?: OverviewDayType | null;
  /** Gaps under a quarter of the scheduled headway, of those judged; null when not measured. */
  bunched?: number | null;
  bunching_judged?: number | null;
  bunching_rate?: number | null;
};

export type HeadwayQualityResponse = {
  scope_applied?: ScopeApplied;
  rows: HeadwayQualityRow[];
  /** Routes with data in range but none of it on a day of their main timetable. */
  routes_off_timetable?: number;
  /** Days in range left out because the timetable in force on them has no kept scheduled headways. */
  days_timetable_not_kept?: number;
  /** Days pooled whose timetable keeps its median but not its scheduled wait, so the routes pooling them show no EWT. */
  days_scheduled_wait_not_kept?: number;
  /** Why `rows` is bound to be empty: the timetable has no high-frequency
   *  route, or the feed's fields aren't trusted. Null when the rows are worth reading. */
  unavailable_reason?: "no_high_frequency_routes" | CoverageGapReason | null;
  /** The ISO day of the feed check behind a coverage reason. */
  last_checked?: string | null;
  ctx: ResponseCtx;
};

/** One configured per-route "minimum performance standard",
 *  joined against the current actual value of its `metric_type` -- see
 *  pipeline/reports/performance_standard.py's compute_performance_standards
 *  for the achievement-rate / bonus-or-deduction formula. This is an
 *  INTERNAL SIMULATION ONLY -- see PerformanceStandardsResponse.disclaimer,
 *  which must always be rendered alongside these figures.
 *
 *  `actual_value`/`achievement_rate`/`estimated_bonus_deduction` are always
 *  null together (insufficient data, or a zero threshold_value making the
 *  ratio undefined). Every figure is the route's own: a service-delivered or
 *  vehicle-km row reads the route's service-delivered rate over the dates.
 *  `meets` says whether the actual value is at least as good as the
 *  threshold, null exactly when `actual_value` is. `not_judged` says why an
 *  on-time, service-delivered or vehicle-km row has no figure: too few
 *  observations or planned trips in the scope (the count and the floor a
 *  verdict needs), a feed that records zero delay only, a period with a day
 *  whose plan by route was never saved, a timetable without route shapes, or
 *  the agency's own reason for having no service-delivered rate. Null on a
 *  judged row and on every excess-wait row. */
export type PerformanceStandardRow = {
  route_code: string;
  metric_type: "ewt_sec" | "vehicle_km_delivered_pct" | "on_time_pct" | "service_delivered_pct";
  threshold_value: number;
  bonus_malus_rate: number;
  actual_value: number | null;
  achievement_rate: number | null;
  estimated_bonus_deduction: number | null;
  meets: boolean | null;
  not_judged: {
    reason:
      | "too_few_observations"
      | "zero_delay_feed"
      | "too_few_planned_trips"
      | "route_plan_unknown"
      | "no_shapes"
      | Exclude<DeliveredMissing, "unreadable">;
    observations: number | null;
    floor: number | null;
    planned_trips?: number | null;
  } | null;
};

/** `on_time_definition` is the on-time definition the `on_time_pct` rows were
 *  judged on, null when there are none. */
export type PerformanceStandardsResponse = {
  scope_applied?: ScopeApplied;
  rows: PerformanceStandardRow[];
  ctx: ResponseCtx;
  disclaimer: string;
  on_time_definition: DefinitionMeta | null;
};

/** The one documented representative observation station an agency's rain-
 *  vs-dry delay comparison is keyed to -- see
 *  pipeline/reports/weather.py for why this is one station rather than an
 *  area average. `note` is the operator's own record of why this station
 *  represents the service area. */
type WeatherStation = {
  station_id: string;
  station_name: string;
  note: string | null;
};

/** One side (rainy or non-rainy) of the comparison. `avg_delay_sec` is
 *  pooled over every delay measurement on that side's days and is `null`
 *  exactly when the side has no days/samples; `avg_precip_mm` counts each
 *  matched day once, however many routes ran on it. */
type WeatherDelayGroup = {
  days: number;
  samples: number;
  avg_delay_sec: number | null;
  avg_precip_mm: number | null;
};

/** One precipitation bucket -- a finer, additive breakdown of the same
 *  matched service days as `wet`/`dry`, independent of the wet-day
 *  threshold. `avg_delay_sec` is `null` exactly when the bucket has no
 *  matched days/samples, same convention as `WeatherDelayGroup`. */
export type WeatherDelayBucket = {
  label: string;
  days: number;
  samples: number;
  avg_delay_sec: number | null;
};

/** Observed rainfall matched to service days -- see
 *  pipeline/reports/weather.py's compute_rain_delay. This is a historical
 *  observation, NOT a weather forecast and NOT a causal claim; `disclaimer`
 *  must be surfaced verbatim wherever these figures are rendered, and
 *  `attribution` must travel with them per the observation source's terms.
 *
 *  `available` is false when the agency has no representative station
 *  configured, or no in-range service day could be matched to an
 *  observation -- render nothing in that case. `delta_sec` (rainy minus
 *  non-rainy, seconds) is `null` when either side has no days, which is a
 *  real answer rather than missing data; `low_confidence` is set whenever
 *  either side is thin enough that the difference should not be read as a
 *  stable effect. `buckets` is absent from responses cached before the
 *  backend started populating it, and may also be an empty array; treat
 *  both the same as "nothing to show". */
export type WeatherDelayResponse = {
  scope_applied?: ScopeApplied;
  available: boolean;
  station: WeatherStation | null;
  wet_day_threshold_mm: number;
  wet: WeatherDelayGroup;
  dry: WeatherDelayGroup;
  delta_sec: number | null;
  low_confidence: boolean;
  ctx: ResponseCtx;
  disclaimer: string;
  attribution: string;
  buckets?: WeatherDelayBucket[];
};

export type TrendDay = {
  date: string;
  avg_min: number;
  /** Trailing sample-weighted mean over the last (up to 7) OBSERVED days
   *  ending at this one — sits alongside `avg_min` (not a replacement) to
   *  make a low-traffic route's noisy day-to-day figure easier to read.
   *  `null` for week/month-bucketed series (already smoothed by width) and
   *  for cached responses from before this field existed. */
  avg_min_smoothed?: number | null;
  samples: number;
  /** The bucket's worst routes, each pooled across its service ids. */
  top_offenders: { route_code: string; avg_min: number; samples: number }[];
};

/** What an annotation marks (pipeline.reports.annotations): an admin's note,
 *  or a kind read from its own source when asked for. */
export type AnnotationKind =
  | "note"
  | "service_alert"
  | "holiday"
  | "timetable_version"
  | "weather_extreme"
  | "feed_outage"
  | "live_sampled_day";

/** One dated mark on an agency's charts, both dates inclusive service dates. */
export type Annotation = {
  kind: AnnotationKind;
  start_date: string;
  end_date: string;
  scope: "agency" | "route";
  /** The route's code for a route-scoped note or service alert; null for the agency. */
  scope_id: string | null;
  /** A note's title, a service alert's header, a holiday's name or the
   *  timetable version's name. Plain text from an admin or an operator:
   *  rendered as text, never as markup. */
  title: string | null;
  body: string | null;
  /** Rainfall in mm for weather_extreme; the day's observations as a percent
   *  of a usual day for feed_outage. */
  value: number | null;
  /** A note's id; null for an automatic kind. */
  id: number | null;
  /** A service alert's GTFS-RT Cause and Effect enum names (UNKNOWN_CAUSE,
   *  DETOUR, …); null for every other kind. */
  cause: string | null;
  effect: string | null;
};

export type AnnotationsResponse = {
  annotations: Annotation[];
  from_date: string;
  to_date: string;
  thresholds: { heavy_rain_mm: number; feed_gap_share: number };
  weather_attribution: string | null;
  /** Kinds whose read failed on the server and are missing from `annotations`. */
  failed_kinds: AnnotationKind[];
};

/** An annotation at a place or along a corridor: the mark, and who it belongs to. */
export type ScopedAnnotation = Annotation & {
  /** The operators it belongs to; empty for a holiday, which belongs to none. */
  agency_ids: number[];
  /** The serving routes a route-scoped note or alert names, sorted. */
  routes: string[];
};

export type ScopedAnnotationsResponse = {
  annotations: ScopedAnnotation[];
  /** Every operator read. */
  agencies: { agency_id: number; name: string }[];
  from_date: string;
  to_date: string;
  thresholds: { heavy_rain_mm: number; feed_gap_share: number };
  weather_attribution: string | null;
  /** Reads that failed on the server and are missing from `annotations`. */
  failed: { agency_id: number; kind: AnnotationKind }[];
};

/** One route over all of its observations. */
type DwellRunRoute = {
  route_code: string;
  /** The service filter the report was computed under, null without one. */
  service_type: RowService;
  dwell_samples: number;
  dwell_avg_sec: number | null;
  dwell_p50_sec: number | null;
  dwell_p90_sec: number | null;
  run_samples: number;
  run_avg_sec: number | null;
  run_p50_sec: number | null;
  run_p90_sec: number | null;
};

/** Why an analysis built on the feed's arrival times and related fields is
 *  not shown -- see pipeline/strategies/static_join.py's CoverageGap: the
 *  feed can't carry them, the last check found them missing, that check has
 *  lapsed, or none has run. */
export type CoverageGapReason = "feed_unsupported" | "probe_refuted" | "probe_expired" | "never_probed";

/** Payload for the ``dwell_run`` report -- see
 *  pipeline/reports/dwell_run.py's compute_dwell_run_decomposition, the
 *  single source of truth for this shape. `available=false` means the
 *  agency's arrival data isn't trusted, for the reason `unavailable_reason`
 *  names, an explicit state the UI must render, never a silently empty/zero
 *  table. `time_band_supported=false` answers a request that names a time
 *  band, which this decomposition can't split by; the Why screen always asks
 *  for the whole day, so it never sees that state. */
export type DwellRunPayload = {
  available: boolean;
  time_band_supported: boolean;
  routes: DwellRunRoute[];
  /** A coverage reason when `available` is false. With `available` true,
   *  `no_paired_samples` says routes matched but none holds a dwell or
   *  running sample, unlike an empty scope, which carries no reason. */
  unavailable_reason?: CoverageGapReason | "no_paired_samples" | null;
  /** The ISO day of the feed check behind a coverage reason. */
  last_checked?: string | null;
};

export type ToolResult = {
  kind: "table" | "series" | "kv" | "empty" | "text";
  /** Backend-rendered summary string, already in the locale the
   *  current request asked for via Accept-Language. */
  summary: string;
  rows?: unknown[][];
  columns?: string[];
  series?: TrendDay[];
  pairs?: [string, unknown][];
};

export type FilterCtx = {
  dow?: DowFilter;
  time_band?: string;
  service?: string;
  from_date?: string;
  to_date?: string;
  routes?: string[];
  _client_id?: string;            // server adds this for migrated anon threads; client never sets it
};

export type Conversation = {
  conversation_id: string;        // UUID
  user_id: number | null;
  agency_id: number;
  title: string;
  filter_ctx: FilterCtx;
  pinned: boolean;
  created_at: string;
  updated_at: string;
};

export type ConvMessage = {
  message_id: number;
  conversation_id: string;
  role: "user" | "assistant";
  chip_id: string | null;
  tool: string | null;
  args: Record<string, unknown> | null;
  signature_hash: string | null;
  result: {
    kind: string;
    summary: string | null;
    rows: unknown[] | null;
    columns: string[] | null;
    series: unknown | null;
    pairs: unknown | null;
  } | null;
  rendered_summary: string | null;
  /** The scope the message's dispatch actually ran under — distinct from
   *  `args` (the tool's own arguments) and from the live, editable
   *  conversation `filter_ctx`, which can change after this message was
   *  sent. `null` for user messages and for a dispatch-free assistant reply
   *  (e.g. an LLM-grounded follow-up). */
  conditions?: CardConditions | null;
  /** The method stamp the report computing this card's figures carries, as
   *  the card was answered. `null` when no report computes them, and absent
   *  from a card saved before cards carried one: neither shows a stamp. */
  definition?: DefinitionMeta | null;
  created_at: string;
};

/** A card's recorded scope. The period and routes are recorded only for a card
 *  answered since they were, so a reader must allow for their absence. */
export type CardConditions = {
  dow?: string;
  time_band?: string;
  service?: string;
  from_date?: string;
  to_date?: string;
  routes?: string[];
};

export type AppendMessageResult = { user: ConvMessage; assistant: ConvMessage };

/** POST /ask/card: a signed-out card's answer, the assistant fields a
 *  signed-in thread stores, for the browser to keep in its own thread. */
export type CardAnswer = Pick<
  ConvMessage,
  "tool" | "args" | "signature_hash" | "result" | "rendered_summary" | "conditions" | "definition"
>;

// Anonymous (localStorage) shape — mirrors a Conversation + inline messages
export type AnonThread = {
  client_id: string;
  agency_id: number;
  title: string;
  filter_ctx: FilterCtx;
  pinned: boolean;
  created_at: string;
  updated_at: string;
  messages: ConvMessage[];        // capped at 20 per thread
};

export type Route = {
  route_id: string;
  route_short_name: string | null;
  route_long_name: string | null;
  route_code: string | null;
  trip_headsigns: string[];
  /** The route's terminals and main via point, from the feed's routes_jp.txt
   *  or its most common first and last stop. The server always sends these,
   *  null where a feed does not name them, so a label must read well without
   *  them. They are optional only so partial test fixtures type-check. */
  origin_name?: string | null;
  via_name?: string | null;
  destination_name?: string | null;
  /** The route returns to its origin, so it has no destination to name. */
  is_loop?: boolean | null;
  /** The route runs both ways between its terminals. */
  bidirectional?: boolean | null;
};

/** GET /:agency/routes. Collection endpoints answer with an object, not a bare
 *  array, so the server can add paging or a total without breaking clients. */
export type RoutesResponse = {
  rows: Route[];
};

export interface ForecastHeatmapCell {
  dow: number; // 1=Mon .. 7=Sun (ISODOW)
  hour: number; // 0..23, then 24 and on past midnight on the service day's clock
  expected_avg_min: number | null;
  samples: number;
  low_confidence: boolean;
  source: "ml" | "baseline";
  /** The forecast's 10th-90th percentile range; null on a past-average cell. */
  q10?: number | null;
  q90?: number | null;
}

/** A weekday row whose cells come from the forecast model, and the service
 *  date that model run forecasts for it (ISO `YYYY-MM-DD`). */
export interface ForecastDay {
  dow: number; // 1=Mon .. 7=Sun (ISODOW)
  service_date: string;
}

export interface ForecastHeatmap {
  scope_applied?: ScopeApplied;
  route: string;
  cells: ForecastHeatmapCell[]; // 7 × the route's hours: 168, more when it runs past midnight
  /** The dates this route's ML cells forecast, oldest first. */
  forecast_days: ForecastDay[];
  /** First and last analyzed day this route's past averages pool; null when it has none. */
  history_from: string | null;
  history_to: string | null;
  disclaimer: string;
}

// Mirrors api/triage.py::LOW_CONFIDENCE_SAMPLES — a bucket with fewer measurements
// is flagged low-confidence. Kept here so client-side banding (collapseToBands)
// uses the same threshold as the server, not a bare literal.
export const LOW_CONFIDENCE_SAMPLES = 30;

export interface ForecastOverviewGridCell {
  dow: number; // 1=Mon .. 7=Sun (ISODOW)
  band: Band;
  expected_avg_min: number | null;
  samples: number;
  low_confidence: boolean;
  source: "ml" | "baseline";
}

export interface ForecastOverviewWorst {
  dow: number;
  band: Band;
  expected_avg_min: number;
  samples: number;
  /** "ml": a forecast model's point forecast, not an average of measurements. */
  source: "ml" | "baseline";
}

export interface ForecastOverviewRoute {
  route_code: string;
  route_name: string;
  expected_avg_min: number;
  samples: number;
  low_confidence: boolean;
  /** Last 7 analyzed calendar days' avg delay, oldest first. Optional —
   *  absent in older cached responses or test fixtures; empty array when
   *  the route has no recent agg_route_daily rows. */
  recent_daily?: number[];
}

export interface ForecastOverview {
  scope_applied?: ScopeApplied;
  grid: ForecastOverviewGridCell[]; // always 7 days × every band in BAND_ORDER
  worst: ForecastOverviewWorst | null;
  routes: ForecastOverviewRoute[];
  /** The dates the grid's ML cells forecast, oldest first. */
  forecast_days: ForecastDay[];
  /** First and last analyzed day the past averages pool (baseline cells and
   *  every route's figure); null when the agency has none. */
  history_from: string | null;
  history_to: string | null;
  /** First and last day of the window `recent_daily` draws from. */
  recent_from: string | null;
  recent_to: string | null;
  disclaimer: string;
}

export type OverviewHeadline = {
  avg_min: number | null;
  baseline_avg_min: number | null;
  delta_min: number | null;
  delta_pct: number | null;
  samples: number;
  /** ISO date of the start of the window the headline covers: the period's
   *  first day. The baseline is the same number of days just before it. */
  window_from: string;
  /** ISO date of the end of the headline's window: the latest date that has
   *  data inside the period, not necessarily its last day. */
  window_to: string;
  reference?: OverviewHeadlineReference;
};

/** Why a reference has no figure. `not_aggregated`: a time of day together
 *  with a routes filter, which no aggregate holds by date. */
type OverviewReferenceReason = "no_data" | "insufficient_days" | "insufficient_samples" | "not_aggregated";

/** The headline's figure over the `days` days before the period, under the
 *  same scope: the agency's own usual level. */
export type OverviewHeadlineReference = {
  /** Null whenever `reason` is set: the figure is withheld, not zero. */
  avg_min: number | null;
  /** The headline's change from it, as the baseline's `delta_min` / `delta_pct`. */
  delta_min: number | null;
  delta_pct: number | null;
  samples: number;
  window_from: string;
  window_to: string;
  days: number;
  /** The window's days the scope's day-of-week and service filters keep. */
  days_selected: number;
  /** Of those, the days the agency's feed holds data on. */
  days_collected: number;
  /** The fewest collected days, and observations, the figure needs. */
  min_days: number;
  min_samples: number;
  reason: OverviewReferenceReason | null;
};

type OverviewMover = {
  route_code: string;
  route_short_name: string | null;
  delta_min: number;
  /** Null when the previous-window average is too close to zero for a
   *  percentage change to be a meaningful figure (see backend). */
  delta_pct: number | null;
  /** Avg delay (min) in the headline's window. */
  current_avg_min: number;
  /** Avg delay (min) in the same number of days just before it. */
  previous_avg_min: number;
  streak_weeks: number;
  sparkline_points: number[];
};

export type OverviewMovers = {
  worse: OverviewMover[];
  better: OverviewMover[];
};

type OverviewConcentrationTopRoute = {
  route_code: string;
  route_short_name: string | null;
  share_pct: number;
};

export type OverviewConcentration = {
  top_routes: OverviewConcentrationTopRoute[];
  rest_share_pct: number;
  rest_route_count?: number;
};

type OverviewBandCount = {
  count: number;
  /** The bound, in minutes, the count is of routes averaging at least. */
  threshold_min: number;
};

/** The Pulse hero's late-route count over the headline's window. */
type OverviewTopDelayed = {
  band_counts: { severe: OverviewBandCount };
  /** The routes the count is out of, those observed at least `min_samples`
   *  times: counted over the same window, scope, floor and left-out routes as
   *  the Routes table. */
  route_count: number;
  min_samples: number;
};

export type OverviewPeakHour = {
  /** Hours 0..23, and on through the latest hour past midnight (24, 25, …)
   *  the profile has. */
  by_hour: (number | null)[];
  peak_hour: number;
  peak_avg_min: number;
};

/** The timetable class a service date ran, from the agency's own calendar
 *  (the weekday and public holidays where the calendar is silent).
 *  `weekend_holiday` (土日祝) is the bucket of a feed with one timetable for
 *  Saturday and Sunday alike, which is split 平日 / 土日祝 instead of
 *  平日 / 土曜 / 日祝. */ // i18n-ignore: JSDoc examples
export type OverviewDayType = "weekday" | "saturday" | "sunday_holiday" | "weekend_holiday";

export type OverviewServiceSplitEntry = {
  day_type: OverviewDayType;
  /** Sample-weighted mean delay (minutes); null when the bucket has no data in the range. */
  avg_min: number | null;
  /** Dates with data, over the same rows as the mean. */
  days: number;
  samples: number;
  /** Too few days or samples for the mean to be compared with the others. */
  insufficient: boolean;
};

export type OverviewServiceSplitDay = {
  date: string;
  day_type: OverviewDayType;
  avg_min: number;
  /** Observations behind the day's mean. */
  samples: number;
};

export type OverviewSummary = {
  scope_applied?: ScopeApplied;
  headline: OverviewHeadline;
  /** Null, like the headline's baseline, when the window before the period could not be read. */
  movers: OverviewMovers | null;
  concentration: OverviewConcentration;
  top_delayed: OverviewTopDelayed;
  peak_hour: OverviewPeakHour | null;
  /** Every bucket the agency is split into, in display order. */
  service_split: OverviewServiceSplitEntry[];
  /** One row per date with data, tagged with its day type: where the headline's last day stands. */
  service_split_daily?: OverviewServiceSplitDay[];
  sparkline_points: number[];
  /** The window's sample-weighted mean delay; null without observations. */
  period_avg_min?: number | null;
  /** The period the period-wide figures counted, after the API's clamp. */
  period_from: string;
  period_to: string;
};

/** An agency's stops as [west, south, east, north] degrees. */
export type StopBounds = [number, number, number, number];

/** `GET /api/{agency_id}/stops/bounds`: null for an agency with no located stop. */
export type StopBoundsResponse = { bounds: StopBounds | null };

/** Every stop any returned trip visits, columnar: `lat[i]`/`lon[i]` go with
 *  `id[i]`. A stop with no current static match keeps null coordinates. */
type ReplayStops = {
  id: string[];
  lat: (number | null)[];
  lon: (number | null)[];
};

type ReplayRoute = {
  code: string;
  name: string;
  /** Always null: no route carries a color in this schema yet. */
  color: string | null;
};

/** One trip's observed stops over the requested window, in schedule order.
 *  `stop_idx`, `t` and `delay` are parallel arrays indexing into that same
 *  response's own `stops` — an index is only meaningful against the `stops`
 *  it was returned with, never across two different windows. */
export type ReplayTrip = {
  trip_id: string;
  route_code: string | null;
  stop_idx: number[];
  /** Seconds since the service day's 00:00: scheduled second plus delay. */
  t: number[];
  delay: number[];
};

export type ReplayHour = { hour: number; departures: number };

/** `GET /api/agencies/{agency_id}/replay`: one agency's buses over a bounded
 *  window of one past service day. */
export type ReplayResponse = {
  /** The service day replayed, or null when the agency has no observations at all. */
  date: string | null;
  /** The window replayed, [from_hour, to_hour) in service-day hours; null
   *  when there is no day to replay. */
  from_hour: number | null;
  to_hour: number | null;
  /** Up to the agency's last 14 service days with observations, newest first. */
  available_dates: string[];
  /** Observations (one per trip and stop) per service-day hour across the
   *  whole day, not just this window; hours past midnight run on as 24, 25, …
   *  Ascending by hour, only hours with observations; empty when the day has
   *  no hourly aggregate yet. */
  departures_by_hour: ReplayHour[];
  stops: ReplayStops;
  routes: ReplayRoute[];
  trips: ReplayTrip[];
};

/** Why the agencies board leaves an agency unranked: the first check of
 *  pipeline.reports.comparability it fails, in that module's order. */
type ComparableReason = "no_data" | "coverage_unknown" | "coverage_low" | "ci_wide" | "clamp_high" | "predicted_basis";

export type NetworkAgencyRow = {
  agency_id: number;
  agency_name: string;
  avg_delay_min: number | null;
  on_time_pct: number | null;
  /** on_time_pct's 95% interval in percent, counting trips rather than
   *  stop events; null without a trip count. */
  ci_low: number | null;
  ci_high: number | null;
  samples: number;
  raw_samples: number;
  clamp_count: number;
  clamp_pct: number | null;
  is_stale: boolean;
  data_from: string | null;
  data_to: string | null;
  planned_trips: number;
  executed_trips: number | null;
  service_delivered_pct: number | null;
  /** How many of the window's `window_days` days a timetable plans, by a
   *  saved count or the loaded timetable. planned_trips and the delivered
   *  rates count only those days. */
  covered_days: number;
  window_days: number;
  /** Why service_delivered_pct is null, or null beside a rate:
   *  `unreadable` means planned_trips' 0 is a failed read, not a plan. */
  delivered_missing: DeliveredMissing | null;
  capability_tier: CapabilityTier;
  /** Observation coverage and its two counts; docs/features/network-tab.md
   *  ("Comparability gate") defines them and when each is null. */
  observed_trips: number | null;
  coverage_planned_trips: number | null;
  coverage_pct: number | null;
  /** Whether the board ranks this agency; otherwise the first check it fails. */
  comparable: boolean;
  comparable_reason: ComparableReason | null;
  /** False whenever this agency has no manually-configured ridership weights
   * at all -- the weighted-view toggle must key off this, not off
   * weighted_on_time_pct being null (a configured agency with zero samples
   * in range is also null there, but is still configured). */
  has_ridership_weights: boolean;
  weighted_on_time_pct: number | null;
  /** The currently-loaded static-feed version this agency's headline supply
   *  figures below describe -- null when no static_version_id has been
   *  recorded for this agency yet (see pipeline.reports.supply). */
  static_version_id: string | null;
  /** Trips defined by the CURRENT static schedule (one full run of it), not
   *  a date-range total -- always present once any static schedule has ever
   *  been analyzed for this agency, independent of planned_vehicle_km. */
  planned_trip_count: number | null;
  /** Vehicle-km one full run of the current static schedule represents;
   *  null when this agency has no shapes.txt loaded (never 0). */
  planned_vehicle_km: number | null;
  /** "Vehicle-km delivered" rate -- null whenever planned_vehicle_km or
   *  service_delivered_pct isn't available. */
  vehicle_km_delivered_pct: number | null;
};

/** The comparability gate's thresholds, each inclusive. */
export type ComparabilityThresholds = {
  min_coverage_pct: number;
  max_ci_half_width_pp: number;
  max_clamp_pct: number;
};

/** The council report's verdict: whether the agencies board would rank this
 *  agency over the report's dates, with the figures the gate judged. It
 *  reads the board's figures (the whole agency, on the board's on-time
 *  definition), so no filter or tolerance on the report changes it. */
type CouncilComparability = {
  comparable: boolean;
  /** The first check the gate fails; null beside `comparable`. */
  reason: ComparableReason | null;
  coverage_pct: number | null;
  observed_trips: number | null;
  coverage_planned_trips: number | null;
  ci_low: number | null;
  ci_high: number | null;
  clamp_pct: number | null;
  /** The board's own plan figures for the agency, which say why coverage
   *  could not be measured, so a verdict's reason comes from one read. */
  planned_trips: number;
  delivered_missing: DeliveredMissing | null;
  thresholds: ComparabilityThresholds;
};

export type NetworkSummary = {
  scope_applied?: ScopeApplied;
  from: string;
  to: string;
  /** Comparable agencies first, worst delay first; then the rest in
   *  agency_id order, which the board re-sorts by name. */
  agencies: NetworkAgencyRow[];
  comparability: ComparabilityThresholds;
  /** The newest day any agency has observations for: where every row's
   *  observation coverage stops. Null when none has any. */
  coverage_through: string | null;
  definition: DefinitionMeta;
};

/** One agency's whole history in the aggregates: first and last filed day
 *  and its deduped observation count. */
export type AgencyTotalsRow = {
  agency_id: number;
  data_from: string;
  data_to: string;
  samples: number;
};

/** GET /api/network/agency-totals. Only agencies with observations appear. */
export type AgencyTotals = {
  definition: DefinitionMeta;
  agencies: AgencyTotalsRow[];
};

/** GET /:agency/scope/summary: the data the scope controls draw. `days`
 *  spans the last 90 days of data whatever the period; `weekdays` and
 *  `routes` cover the period but ignore their own filter. `day_types` are
 *  the buckets the agency's calendar splits the period and the `days` strip
 *  into, the timetable control's choices. */
export type ScopeSummary = {
  earliest: string | null;
  latest: string | null;
  /** The first day `days` covers. */
  window_from: string | null;
  days: { date: string; avg_min: number; samples: number }[];
  weekdays: { dow: string; avg_min: number; samples: number }[];
  routes: { route_code: string; avg_min: number; samples: number }[];
  tolerance: { late_sec: number; on_time_pct: number }[];
  day_types: OverviewDayType[];
  /** The dates from `window_from` to `latest` the agency's feed holds no
   *  data on, by the rule `ScopeCoverage` counts by. */
  feed_missing: string[];
  ctx: ResponseCtx;
  scope_applied?: ScopeApplied;
};

/** GET /:agency/scope/coverage: the period's calendar days split into those
 *  the agency's whole feed holds data on, those it holds none on, and those
 *  after the last closed day, whose data cannot have arrived yet. */
export type ScopeCoverage = {
  days: number;
  observed_days: number;
  first_observed: string | null;
  last_observed: string | null;
  missing: string[];
  pending: string[];
  ctx: ResponseCtx;
  scope_applied?: ScopeApplied;
};

/** GET /api/ml/evaluations — api/routers/ml.py is the source of truth. */
export interface MlFailure {
  code: string;
  value: number | null;
  agencies: number[];
}

export interface MlAgencyEvaluation {
  agency_id: number;
  agency_name: string | null;
  model_status: "model" | "partial" | "b0";
  skill: number | null;
  lgbm_mae: number | null;
  b0_mae: number | null;
  days_of_data: number | null;
  forecast_live: boolean;
}

export interface MlEvaluationLatest {
  run_date: string;
  adopted: boolean;
  failures: MlFailure[];
  skill: number | null;
  coverage: number | null;
  interval_coverage: number | null;
  thresholds: { min_skill: number | null; coverage_low: number | null; coverage_high: number | null; min_model_days: number | null };
  point_metric: string;
  serving_model_version: string | null;
  origin_skill: { count: number | null; min: number | null; median: number | null; max: number | null };
  agencies: MlAgencyEvaluation[];
}

export interface MlEvaluationWeek {
  run_date: string;
  adopted: boolean;
  overall_skill: number | null;
  point_metric: string;
}

export interface MlLiveLead {
  lead: number;
  skill_live: number | null;
  skill_counterfactual: number | null;
}

/** How the published forecasts did against what ran, beside the same model
 *  given the trips that ran (the counterfactual). */
export interface MlLiveScorecard {
  first_origin: string | null;
  last_origin: string | null;
  origins: number;
  target_days: number;
  skill_live: number | null;
  skill_counterfactual: number | null;
  live_slot_coverage: number | null;
  published_share: number | null;
  by_lead: MlLiveLead[];
}

export interface MlEvaluations {
  latest: MlEvaluationLatest | null;
  history: MlEvaluationWeek[];
  forecast_in_use: boolean;
  live: MlLiveScorecard | null;
}

/** The day types a timetable revision is compared on (api/routers/timetable_revisions.py). */
export type RevisionDayType = "weekday" | "saturday" | "sunday_holiday";

/** One side of a timetable revision: the version first in force over its run
 *  of service dates, its short content hash, and that run. */
interface RevisionVersion {
  version: string;
  content: string;
  first_day: string;
  last_day: string;
}

export interface TimetableRevision {
  first_day: string;
  before: RevisionVersion;
  after: RevisionVersion;
}

export interface TimetableRevisionsResponse {
  revisions: TimetableRevision[];
}

interface RevisionHourChange {
  hour: number;
  before: number;
  after: number;
}

/** A stop's departures on one day type's typical day before and after a
 *  revision. Times are seconds after the service day's midnight. */
export interface RevisionStopChange {
  stop_id: string;
  stop_name: string | null;
  day_type: RevisionDayType;
  before: number;
  after: number;
  lost: number;
  gained: number;
  first_before: number | null;
  first_after: number | null;
  last_before: number | null;
  last_after: number | null;
  last_shift_min: number | null;
  ended: boolean;
  hours: RevisionHourChange[];
}

/** A day type's totals; a side with no typical day leaves its figures null. */
export interface RevisionDayTypeSummary {
  day_type: RevisionDayType;
  before_date: string | null;
  after_date: string | null;
  departures_before: number | null;
  departures_after: number | null;
  stops_ended: number | null;
  last_earlier: number | null;
}

export interface TimetableRevisionDiff {
  available: boolean;
  reason: "no_revision" | "no_calendar" | null;
  revision: TimetableRevision | null;
  day_types: RevisionDayTypeSummary[];
  stops: RevisionStopChange[];
}

/** A stop whose longest gap over the band exceeds the threshold on the
 *  typical day after a revision and did not before. Departures are those
 *  within the band; gaps are seconds. */
export interface RevisionNewGap {
  stop_id: string;
  stop_name: string | null;
  day_type: RevisionDayType;
  departures_before: number;
  departures_after: number;
  longest_gap_before: number;
  longest_gap_after: number;
}

/** How many stops a day type has new gaps at; null when either timetable
 *  has no typical day of it. */
interface RevisionNewGapDayType {
  day_type: RevisionDayType;
  stops: number | null;
}

export interface TimetableRevisionNewGaps {
  available: boolean;
  reason: "no_revision" | "no_calendar" | null;
  revision: TimetableRevision | null;
  from_hour: number;
  to_hour: number;
  gap_min: number;
  day_types: RevisionNewGapDayType[];
  stops: RevisionNewGap[];
}

/** One side of a transfer pair: the arriving route's stops, or the
 *  departing one's. Each side is its own operator's stop ids. */
export interface TransferPairSide {
  agency_id: number;
  agency_name: string;
  route_code: string;
  route_name: string | null;
  direction: number | null;
  stop_ids: string[];
  stop_names: (string | null)[];
}

export interface TransferPairSummary {
  id: number;
  name: string;
  arriving: TransferPairSide;
  departing: TransferPairSide;
  walk_sec: number;
  day_types: RevisionDayType[];
}

export interface TransferPairsResponse {
  pairs: TransferPairSummary[];
}

/** Connections planned and how each turned out. `held_share` is held over
 *  held plus missed; unobserved connections are in neither. */
export interface TransferTally {
  planned: number;
  held: number;
  missed: number;
  unobserved: number;
  stranded: number;
  held_share: number | null;
  small_sample: boolean;
}

export interface TransferReliability {
  pair: TransferPairSummary;
  from_date: string;
  to_date: string;
  day_type: RevisionDayType;
  min_samples: number;
  buffer_share: number;
  total: TransferTally;
  /** Null below `min_samples` observed connections. */
  held_share: number | null;
  no_onward: number;
  waits: number;
  wait_p50_sec: number | null;
  wait_p90_sec: number | null;
  wait_bands: { max_sec: number; share: number }[] | null;
  buffer_min: number | null;
  by_hour: (TransferTally & { hour: number })[];
  by_day: (TransferTally & { day: string })[];
  worst_days: (TransferTally & { day: string })[];
  no_plan_days: string[];
  /** Why the arriving agency's arrival delays were not read, null when
   *  they were; its arrivals then come from departure delays alone. */
  arrivals_unread_reason: "feed_unsupported" | "probe_refuted" | "probe_expired" | "never_probed" | null;
  arrivals_last_checked: string | null;
  definition: DefinitionMeta;
}

/** Departures observed on one side of a revision, pooled; the rate and mean
 *  are null under the ranking floor of observations, and `uncertain` marks a
 *  shown rate whose interval is too wide to read. */
export interface RevisionTally {
  observations: number;
  on_time_pct: number | null;
  mean_delay_sec: number | null;
  uncertain: boolean;
}

type RevisionRouteClass = "cut" | "added" | "unchanged" | "new" | "removed";

/** One route on a day type's typical days before and after a revision.
 *  Times and gaps are seconds. */
export interface RevisionRouteRow {
  route_code: string;
  route_class: RevisionRouteClass;
  trips_before: number;
  trips_after: number;
  last_before: number | null;
  last_after: number | null;
  main_stop_id: string | null;
  main_stop_name: string | null;
  longest_gap_before: number | null;
  longest_gap_after: number | null;
  observed_before: RevisionTally | null;
  observed_after: RevisionTally | null;
}

interface RevisionClassRow {
  route_class: RevisionRouteClass;
  routes: number;
  before: RevisionTally;
  after: RevisionTally;
}

interface RevisionWindow {
  weeks: number;
  before_first: string;
  before_last: string;
  after_first: string;
  after_last: string;
}

export interface TimetableRevisionRoutes {
  available: boolean;
  reason: "no_revision" | "no_calendar" | null;
  day_type: RevisionDayType;
  day_type_known: boolean;
  /** Whole weeks each side can ever pool, up to four, and what holds it
   *  under four for good. */
  weeks_cap: number;
  capped_by: "timetable" | "history" | null;
  full_through: string | null;
  complete: boolean;
  window: RevisionWindow | null;
  routes: RevisionRouteRow[];
  classes: RevisionClassRow[];
  definition: DefinitionMeta | null;
}

/** One day type of a corridor in the council report: every readable
 *  operator's trips along it and the agency's own on that day type's typical
 *  day, null where unknown, never zero. */
type CouncilCorridorDay = {
  day_type: SupplyDayType;
  trips: number | null;
  own_trips: number | null;
  /** Null while the agency's plan or that of any operator in `not_read` is
   *  unread, or when no operator has a trip along it that day. */
  own_share_pct: number | null;
  not_read: NotRead[];
};

/** A corridor the agency runs along: its own figures at each place its
 *  trips along it call at, and the other operators by name alone. */
export type CouncilCorridor = {
  id: number;
  name: string;
  points: CorridorPoint[];
  broken: boolean;
  planned: CouncilCorridorDay[];
  observed: { position: number; place_id: string; observed: OperatorObserved }[];
  others: { agency_id: number; agency_name: string }[];
};

/** The council report's corridor section: `corridors` by name, null when
 *  they could not be read, read on each operator's timetable in force on
 *  `date`. */
export type CouncilCorridors = {
  date: string;
  min_consecutive_places: number;
  corridors: CouncilCorridor[] | null;
  definition: DefinitionMeta | null;
  comparability: ComparabilityThresholds;
};
