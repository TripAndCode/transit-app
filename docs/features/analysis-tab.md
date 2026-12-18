# Analysis tab

English | [日本語](analysis-tab.ja.md)

Serves the reader who digs into delay patterns: when it is late (Time), whether delay is lost at stops
or between them (Why), how weekdays differ from weekends (Compare), and which routes are worst (Routes).
This page also owns the scope every screen shares and the definition stamp on every figure.

## The screens

| Screen | Path | Question | Report types |
|---|---|---|---|
| Time | `/agencies/:agencyId/time` | When is it late, and which routes on a timetable? | `trend`, `route_delay`, `route_forecast` |
| Why | `/agencies/:agencyId/why` | Is delay lost at stops or between them? | `dwell_run`, rain and long-gap panels |
| Compare | `/agencies/:agencyId/compare` (`by=periods`) | How do weekdays and weekends differ, route by route? | `compare_ranking` |
| Routes | `/agencies/:agencyId/routes` | Which routes are worst, by the figure I pick? | `route_table` |
| Reports | `/agencies/:agencyId/reports` | See [reports-tab.md](reports-tab.md) | `council_summary`, `delay_certificate` |

- Slow segments, the agencies board ([network-tab.md](network-tab.md)) and report cards
  ([route-report-card.md](route-report-card.md)) have their own docs.
- `reportHref` (`frontend/src/routes/destinations.ts`) builds every report link.

### Time

- **`trend`** heads with its answer: the weekday and time band with the highest average delay (low-
  confidence buckets dropped), with the days and observations pooled. Below are a day × hour heatmap, a
  daily chart with the agency's [annotations](annotations.md), and an hourly heatmap. The seven bands
  are `TIME_BAND_RANGES` in `api/range.py`.
- **`route_delay`** lists routes by average delay in four bands of the delay ramp (5 min or more,
  3.5–5, 2.5–3.5, under 2.5), judged on the average as printed. Only the slowest band opens. Its own
  chips (全種別, 平日, 土日祝) set `service`, and the floor is `MIN_GROUP_SAMPLES`.
- **`route_forecast`** shows a day × time-band grid, or one route's detail. It is a seasonal baseline
  pooled over past weeks, not a prediction. With the `ml_forecast` flag on, model rows replace
  matching cells ([ml-forecast.md](ml-forecast.md)). A 10th–90th percentile range shows on a cell
  only, never on a band, since averaged bounds are not an 80% range.

### Why

`dwell_run` splits each route's delay into time at stops (dwell) and time between them (running), as
defined in the methodology ([Main metrics](../methodology.en.md#main-metrics)).

- Each side of a stop visit is the latest plausible reading of its kind, under the delay clamp. Dwell
  needs both sides and counts only a departure reported after the arrival: the latest departure poll
  must come at or after the first arrival poll, by capture time and then file name (`dep_observed`). A
  departure whose every poll precedes the arrival is the earlier prediction and gets no dwell sample.
  Running time needs this visit's arrival and the previous visit's departure
  (`build_stop_visits_ch_sql` in `pipeline/db.py`).
- Each route is one 100% bar, dwell first. The report reads `agg_route_daily_dwell_run` with no live
  fallback and no hour, so the scope bar locks the time of day.
- `arr_delay` exists only for `static_join` feeds. When arrival data is not trusted, the response is
  `available: false` with an `unavailable_reason`. Such analyses go into one 「表示できない分析」 list
  with a cause, never an empty card or a zero. Only admins see the probe state.
- The rain panel loads only when `GET /api/config` reports `weather_enabled`. The long-gap panel
  (`/headway_quality`) names `no_high_frequency_routes` first when no route is high-frequency.

### Compare

`compare_ranking` sets each route's 平日 average beside its 土日祝 average. Days split as in `route_delay`,
a route needs more than 10 observations on both sides, and the scope bar locks the days.

- The heading says which day type runs later and by how much. Each side's mean weights a route by its observations on both day types together, so the overall gap
  is a weighted mean of the routes' gaps (`summarize_compare` in `pipeline/reports/rankings.py`).
- One dumbbell per route (circle 平日, diamond 土日祝), ranked by the printed gap. A side under
  `FEW_DATA_MIN_SAMPLES` carries the few-data mark.

## One home per question

Each question is drawn in full on one screen. Elsewhere a short form links to it with the scope it was
counted over.

| Question | Home | Short forms |
|---|---|---|
| Which routes are worst? | Routes table | Pulse's routes to check; the Reports period summary; Notebook cards |
| Weekday against weekend | Compare | Pulse's day-type figures; the Notebook card |
| At which days and hours? | Time's `trend` heatmaps | Pulse's heaviest hour |
| The trend | Time's `trend` daily chart | Pulse's sparkline; the Reports chart; the Notebook card |

## The Routes table

`RouteTableScreen.tsx` reads `GET /api/{agency_id}/reports/route_table` (`compute_route_table`,
`pipeline/reports/route_table.py`), one row per route over the scope.

- **Columns.** Average delay, on-time rate, share and count over 5 minutes late. The on-time cell carries 「誤差大」 when its 95% interval is wider than ±5 points.
- **Statistics.** Observations and the early-departure rate show only after the reader ticks
  「統計を表示」, a per-browser setting (off by default). Meanwhile a thin figure carries the few-data
  mark. CSV keeps every column.
- **Sort.** `sort` is `avg`, `on_time`, `late5_share` or `late5_count`; `order=best` reverses.
- **One population.** Routes under `RANKING_MIN_SAMPLES` observations, retired route codes and zero-delay
  routes are left out unless `sparse=1`, `retired=1` or `zero_delay=1`. A route is zero-delay when every
  observation reads 0 seconds across `ZERO_DELAY_DAYS` days and `ZERO_DELAY_MIN_SAMPLES` observations
  (`zero_delay_route_codes`). Such a feed echoes the timetable.
- **Trailing reference.** `route_table` and `on_time` carry each route's own 90-day on-time rate and
  average (`compute_route_references`). Withholding follows Pulse's rules
  ([overview-tab.md](overview-tab.md) ▸ Trailing reference), with route floor 100 observations. A time
  band is `not_aggregated`. The chip is 「改善」, 「ほぼ同じ」 or 「悪化」, and a change under one
  percentage point (`FLAT_MAX_DELTA_PP`) is the same. The CSV adds the reference as its last columns.
- **Targets.** `PerformanceStandardPanel` renders once `GET /api/{agency_id}/performance_standards`
  returns a target. An `on_time_pct` target is judged on the table's on-time figure at the 100-observation
  floor, service-delivered targets on the route's delivered rate over the dates alone
  (`pipeline/reports/performance_standard.py`). A route under a floor, or with only zero delay, is not
  judged and the panel says why.

## Scope

Every analysis screen reads and writes one scope in the URL (`frontend/src/api/scope.ts`). The backend
validates the same parameters in `clamp_range_ctx` (`api/range.py`), except `late`/`early`, which each
endpoint declares.

| Param | Values |
|---|---|
| `from`, `to` | ISO dates |
| `dow` | `all`, `weekday`, `weekend`, or a comma list of `mon`…`sun` |
| `time_band` | the seven bands, or `all` |
| `hour` | `0`–`23`, or an inclusive range `a-b` |
| `service` | `all`, `平日`, `土曜`, `日祝`, `土日祝` |
| `routes` | comma list, at most 100 |
| `stop` | a GTFS `stop_id` |
| `dir` | `0` or `1` (`direction_id`) |
| `late`, `early` | on-time tolerance in seconds, `0`–`3600`; `early` also takes `any` |

- **`dow` is canonical.** A list is de-duplicated, Monday first, and one equal to a group becomes
  that group.
- **`hour` excludes `time_band`.** The browser lets `hour` win; the API answers 422 for both.
- **`service` selects dates, not rows.** It is the timetable each date runs by the agency's calendar
  (`pipeline/day_types.py`), never the raw `service_type`. On a 平日 / 土日祝 agency, `土曜` and `日祝` each
  select the 土日祝 dates, so shared links never come back empty.
- **Invalid values** fall back to the default in the page URL; the API answers 422.
- **Each screen keeps its own scope** (`screenScope.ts`).
- **`scope_applied`.** Every endpoint returns one boolean per field (`SCOPE_FIELDS`,
  `api/scope_applied.py`) saying whether it honoured it. `hour`, `stop` and `dir` are validated but no
  endpoint honours them yet.
- **`late`/`early`.** `on_time`, the route table's on-time column and `council_summary` apply them. A
  missing one takes `DEFAULT_PRESET`, `standard_m1_p5`: at most 60 s early and 300 s late. The
  over-5-minutes figures keep their fixed threshold. `council_summary`'s service-delivered figures
  honour only `from`/`to`.

### The scope bar

`frontend/src/components/scope/ScopeBar.tsx` is the one filter component. Each screen declares which
conditions it uses.

- **Locked.** A condition a screen fixes shows greyed with the reason. Why locks the time of day;
  Compare locks the days.
- **Unused.** A condition the response's `scope_applied` did not use is hidden at its default, and
  greyed with 「この画面では使われません」 once it differs.
- **Coverage.** `GET /api/{agency_id}/scope/coverage` splits the period into observed, missing and not
  yet aggregated days, keyed on the period alone.
- **Reset.** 「リセット」 shows once a condition differs.

## The definition stamp

Every JSON report and CSV carries a `definition` block (`DefinitionMeta`,
`pipeline/reports/definition.py`). The methodology lists what it says
([Definition stamp](../methodology.en.md#definition-stamp)). It renders in the CSV preamble, the council
report footnotes and the 「集計のしかた」 block. Its rules:

- **Resolved, never hardcoded.** Tolerances come from the validated request params.
- **`source` and `built_at`.** `live` means a live scan with a null `built_at` (対象外（ライブ集計）).
  Otherwise `built_at` is when analyze last rewrote the agency's aggregates.
- **`value_basis`** is always `feed_prediction`. `prediction_validations` gives the newest validation
  ([prediction-validation.md](prediction-validation.md)).
- **`timetable_versions`.** Each timetable in force, with the days it covers, named by zip name and
  `content_hash` (eight hex digits). Two names with one hash are the same timetable.
- **`source_mix`.** Per agency, the period's days whose observations came mostly from the archive,
  from the live path, or from neither. A tie reads live. It counts days, because a live day holds far
  fewer observations than an archive day.
- **`feed_quality`.** The whole agency's coverage and clamp share over the period, by the agencies
  board's rules, so reports and the board agree. An uncomputable figure is null with a reason.
- **The credit.** Every CSV preamble ends with a one-cell credit for the open data (`credit_line`,
  `pipeline/data_sources.py`) in the UI's language, set by `lang` on CSV, xlsx and pptx exports.

## Request path

`useReport` calls `GET /api/{agency_id}/reports/{report_type}` (`get_report`, in
`api/routers/reports.py`, `pipeline/reports/`). The forecast uses `/forecast/overview`
and `/forecast/heatmap`.

- Reports read a precomputed `agg_*` table and fall back to a live ClickHouse scan under a
  `time_band`. `hourly_heatmap` also scans under a `routes` filter, and `route_table` for an on-time bound
  in the histogram's open end buckets. `dwell_run` never scans (`time_band_supported: false`), and
  `delay_certificate` always does.
- `?format=csv` streams a UTF-8-BOM CSV with Japanese headers from `_REPORT_CSV_COLUMNS`.

## Where the code lives

- `frontend/src/tabs/AnalysisTab.tsx`, `components/analysis/WhyAnalyses.tsx` and
  `tabs/RouteTableScreen.tsx`: the screens.
- `frontend/src/components/scope/ScopeBar.tsx`, `api/scope.ts`: the scope bar and URL scope.
