# Analysis tab

English | [日本語](analysis-tab.ja.md)

This doc covers the report screens behind Time, Why and Compare, the Routes table, and
the scope all of them share. Read it before changing one of those reports, the scope bar
or the definition stamp.

## The screens

| Screen | Path | Question it answers | Report types |
|---|---|---|---|
| Time | `/agencies/:agencyId/time` | When is it late, and which routes are late on a timetable? | `trend`, `route_delay`, `route_forecast` |
| Why | `/agencies/:agencyId/why` | Is the delay lost at stops or between them? | `dwell_run`, with the rain and long-gap panels |
| Compare | `/agencies/:agencyId/compare` (`by=periods`, the default) | How do weekdays and weekends differ, route by route? | `compare_ranking` |
| Routes | `/agencies/:agencyId/routes` | Which routes are worst, by the figure I pick? | `route_table` |
| Reports | `/agencies/:agencyId/reports?doc=council` or `?doc=certificate` | See [reports-tab.md](reports-tab.md) | `council_summary`, `delay_certificate` |

- Time and the Reports documents have a report row: a switch that sets `report` and keeps
  the scope. Why and Compare show their one report full width, whatever `report` a link
  carries.
- The other views of these screens belong to other docs: Why's slow segments
  (`by=segments`), Compare's agencies board ([network-tab.md](network-tab.md)), its
  planned-departures map and Transfers board, and the Routes screen's admin-only report
  cards ([route-report-card.md](route-report-card.md)).
- Every report link goes through `reportHref` in `frontend/src/routes/destinations.ts`,
  which opens the screen hosting the type. An unknown type opens Pulse.
- Old URLs redirect, keeping the query string, until a removal date. The list lives in
  `frontend/src/routes/legacyRedirects.tsx` and `retiredReports.ts`. The scheduled
  `nightly-extended` workflow fails once `LEGACY_REDIRECTS_REMOVE_AFTER` has passed.

Every report body shares a few behaviours:

- An empty result names the active filters and offers only the recoveries that apply
  (`frontend/src/components/emptyStateRecoveries.ts`).
- A scope condition the open report did not use shows greyed in the scope bar (see
  [The scope bar](#the-scope-bar)).
- Admins get a folded raw-rows block under every report with rows, except `trend` and
  `route_forecast`.

### Time

- **`trend`** opens with its answer instead of the report name. The heading names the
  weekday and time band with the highest average delay (`dow_band.worst`, which already
  drops low-confidence buckets), that average, and the days and observations it pools.
  With no `worst`, or over a single day, the heading stays the report name. Below it come
  a day × hour heatmap with "By hour" and "By band" profiles, a daily chart carrying the
  agency's [annotations](annotations.md), and an hourly heatmap. Its bands are the
  `time_band` filter's seven, from `TIME_BAND_RANGES` in `api/range.py`.
- **`route_delay`** is one list of routes by average delay, with its own timetable chips:
  全種別, 平日 and 土日祝, bound to `service`. The chips exist because the scope bar offers
  土日祝 only to an agency whose calendar has that bucket. 土曜 or 日祝 set on the bar checks
  no chip.
  - The list folds into four bands of the delay ramp: 5 min or more, 3.5–5, 2.5–3.5 and
    under 2.5. Each route is judged on its average as printed, to one decimal. An empty
    band is left out, and only the slowest band opens.
  - The bands are slices of one sorted list, so ranks run on from band to band. A closed
    band mounts its rows only once opened, because a band skips the table's row cap. Any
    scope change folds the list back.
  - The floor is `MIN_GROUP_SAMPLES`, not `RANKING_MIN_SAMPLES`, because splitting by
    timetable thins each route's sample. 土日祝 takes the agency's weekend and holiday
    dates, so a public holiday on a weekday counts as 土日祝.
- **`route_forecast`** (`frontend/src/components/RouteForecastSection.tsx`) shows the
  agency's day × time-band grid, or one route's detail when exactly one route is selected.
  It has no scope bar. Its own route picker sets the shared `routes`, and no other
  condition reaches it.
  - The grid pools every past week by weekday and hour (`agg_route_hour_dow`). It is a
    seasonal baseline, not a prediction, and both responses carry a `disclaimer` saying
    so.
  - With the `ml_forecast` flag on, fresh model rows replace matching cells, marked
    `source: "ml"` ([ml-forecast.md](ml-forecast.md)). A cell's 10th–90th percentile
    range is shown on that cell only, never on a band: bounds averaged over hours are not
    an 80% range.
  - The section states the dates it rests on: `forecast_days`, `history_from`/
    `history_to`, and the sparklines' `recent_from`/`recent_to`.

### Why

`dwell_run` splits each route's delay into time spent at stops (dwell) and time between
them (running). The methodology defines both figures
([Main metrics](../methodology.en.md#main-metrics)). The pairing behind them:

- The feed reports a stop's arrival and its departure in separate polls, and a trip's last
  stop only as an arrival. analyze pairs them per stop visit (trip, service day, stop) in
  `build_stop_visits_ch_sql` in `pipeline/db.py`. Each side is the latest plausible
  reading of its own kind, under the same delay clamp.
- Dwell needs both sides of a visit, and counts only a departure the feed reported after
  the arrival. The visit's latest plausible departure poll must come at or after its first
  plausible arrival poll, ordered by capture time and then file name (`dep_observed`).
- A departure whose every poll comes before the arrival is the prediction still standing
  when the bus arrived. That visit gets no dwell sample.
- Running time needs this visit's arrival and the previous visit's departure, however that
  departure was reported. That is how the terminus gets one.

What the screen shows:

- Each route is one 100% bar, dwell's share first, sorted by that share. The table sits
  behind a Chart/Table switch.
- The report reads `agg_route_daily_dwell_run` and has no live fallback. The split keeps
  no hour, so Why fixes the time of day at the whole day. The scope bar shows it locked,
  with the reason under the row.
- `arr_delay` exists only for `static_join` feeds. When the agency's arrival data is not
  trusted, the response is `available: false` with an `unavailable_reason` from
  `pipeline.strategies.static_join.coverage_gap`: `feed_unsupported`, `probe_refuted`,
  `probe_expired` or `never_probed`. `last_checked` is the JST day of the last probe.
- A route with neither a dwell nor a running sample is left out. When routes are in scope
  but every one is left out, the response stays available and names `no_paired_samples`.
- An analysis that can't be shown goes into one closing 「表示できない分析」 list with its
  cause (`components/analysis/notShown.ts`). It is never drawn as an empty card or a zero.
  Only an admin sees the probe state and its date. A reader gets one neutral line.
- The rain panel mounts and fetches only while `GET /api/config` reports
  `weather_enabled`.
- The long-gap panel (`/headway_quality`) carries the same `unavailable_reason` and
  `last_checked`. It names `no_high_frequency_routes` ahead of any coverage reason when no
  timetable in force over the period classes a route as high-frequency. It judges each day
  by the timetable in force on it. It counts the days it could not judge
  (`days_timetable_not_kept`) and those with no scheduled wait
  (`days_scheduled_wait_not_kept`), and the panel states both counts.

### Compare

`compare_ranking` sets each route's 平日 average beside its 土日祝 average.

- Days split the way `route_delay` splits them, so each side matches `route_delay` on that
  timetable. A route needs more than 10 observations on both sides. The scope bar locks
  the days at all days, because the report sets the two day types side by side itself.
- The heading is the answer: which day type runs later over the listed routes, by how
  much, both means, and the days and observations behind each. The figures are the
  response's `compare_summary` (`summarize_compare` in `pipeline/reports/rankings.py`).
  Each side's mean weights every route by its observations on both day types together.
  A route therefore weighs the same on each side, and the overall gap is a weighted mean
  of the routes' own gaps.
- Above the list, plain text counts the routes later on each day type and those with no
  gap.
- The list is one dumbbell per route on one minutes axis: a circle for 平日 and a diamond
  for 土日祝, so the two differ by shape as well as colour. Routes rank by the printed gap.
  The top 10 show and the rest fold. A row under `FEW_DATA_MIN_SAMPLES` on either side
  carries the few-data mark.
- The screen asks for the API's maximum (`REPORT_ROWS_MAX`), so the whole compared list
  is ranked.

## One home per question

Four questions are each drawn in full on one screen. Everywhere else they appear as a
short form with a link to that screen. The link is built with `reportHref` from the scope
the short form was counted over, so the destination opens on the same figures.

| Question | Home | Short forms that link to it |
|---|---|---|
| Which routes are worst? | Routes table (`route_table`) | Pulse's routes to check (the table's own first rows); the Reports period summary's list; the Notebook's ranking and on-time cards |
| Weekday against weekend | Compare (`compare_ranking`) | Pulse's day-type figures; the Notebook's weekday/weekend card |
| At which days and hours? | Time's `trend` (its day × hour heatmap and hourly heatmap) | Pulse's heaviest-hour card and fact row |
| The trend | Time's `trend` (its daily chart) | Pulse's sparkline; the Reports period summary's chart; the Notebook's trend card |

These stay on purpose, because each answers a different question:

- Time's `route_delay` ranks routes on one timetable at a time. `compare_ranking` keeps
  only routes observed enough on both sides, so it is not a copy.
- The route forecast pools every past week into the coming days, not the scope's period.
- Live's mean delay by hour is one vehicle's trip today.
- Pulse's delay concentration ranks routes by their share of the period's total delay,
  which no Routes sort offers.
- The Reports period summary keeps its chart and ten-row list, because it is the
  printable period document.
- The Notebook's cards stay answers in a saved thread, each linking to its home.

The short forms leave out each route's change from the window before, the moderate and
mild band counts, and the routes of a single hour. The Routes table has no single-hour
scope; a time band narrows it to the band around that hour.

## The Routes table

`frontend/src/tabs/RouteTableScreen.tsx` asks `GET /api/{agency_id}/reports/route_table`
for one row per route over the scope (`compute_route_table` in
`pipeline/reports/route_table.py`).

- **Columns.** Average delay, on-time rate, the share and count of departures over five
  minutes late, and observations. The on-time cell carries the 「誤差大」 badge when its
  95% interval is wider than ±5 points. The early-departure rate counts departures
  earlier than the definition's `early_departure_sec`; it is not a sort.
- **Statistics, on request.** Observations and the early-departure rate show only while
  the reader ticks 「統計を表示」 ("Show statistics"). One per-browser setting
  (`frontend/src/api/statisticsPref.ts`, off by default) drives the statistic columns on
  this table, the route delay list, the Why and long-gap panels, and the period summary.
  A shared snapshot leaves them out. While a count is hidden, a figure resting on too few
  observations carries the few-data mark, so a thin figure never reads as solid. CSV
  exports keep every column.
- **Sort.** `sort` picks the figure: `avg`, `on_time`, `late5_share` or `late5_count`.
  Routes needing attention come first, and `order=best` reverses that. A `report` naming
  one of the old route lists opens the table sorted as that list was (`routeTableView` in
  `destinations.ts`).
- **One population for every sort.** Routes observed fewer than `RANKING_MIN_SAMPLES`
  times are left out unless `sparse=1`. Retired route codes and routes that only ever
  report zero delay are left out unless `retired=1` or `zero_delay=1`. Those are the
  page's parameters; the `reports/route_table` API takes `include_sparse`,
  `include_retired` and `include_zero_delay`. The counts of each (`retired_rows`,
  `zero_delay_rows`) cover every route the table ranks, so they don't change with the
  sort or the page.
  - A route counts as zero-delay when every observation reads exactly 0 seconds, judged
    over at least `ZERO_DELAY_DAYS` days through the agency's last day in the window and
    at least `ZERO_DELAY_MIN_SAMPLES` observations (`zero_delay_route_codes` in
    `pipeline/route_catalog.py`). Such a feed echoes the timetable rather than reporting
    delay.
- **Paging.** The screen asks for `REPORT_ROWS_MAX` rows and pages them twenty at a time,
  ranks running on across pages. The export carries every route, and a bar's length is
  measured against the whole table.
- **Context.** A line under the heading names the window and the observation floor, so the
  figures aren't mistaken for Pulse's shorter window. Under the table sit the on-time
  definition and what 「5分超」 counts.
- **Trailing reference.** The `route_table` and `on_time` responses carry `reference`:
  each listed route's own on-time rate and average delay over the 90 days ending the day
  before the period, under the same scope and on-time window (`compute_route_references`).
  - The withholding rules are Pulse's, in `pipeline/reports/reference.py`
    ([overview-tab.md](overview-tab.md) ▸ Trailing reference). The feed must hold data on
    at least four fifths of the selected days (`insufficient_days`), and the route needs
    100 observations (`insufficient_samples`). A route never observed is `no_data`. A time
    band, or an on-time bound in the histogram's open end buckets, is `not_aggregated`.
  - The on-time cell carries a neutral chip: 「改善」, 「ほぼ同じ」 or 「悪化」. A change under
    one percentage point (`FLAT_MAX_DELTA_PP`) is about the same. Points are used, not
    Pulse's share-of-the-figure bound, because a rate is already a share.
  - The CSV adds the reference's rate, or why it has none, as its last two columns.
- **Targets.** `PerformanceStandardPanel` follows the table, and the route page shows it
  for that route alone. It renders nothing until `GET /api/{agency_id}/performance_standards`
  returns a target.
  - An `on_time_pct` target is judged on the table's own on-time figure at the
    100-observation floor, over the page's scope without its route filter.
  - A `service_delivered_pct` or `vehicle_km_delivered_pct` target is judged on the route's
    service-delivered rate over the page's dates alone (`pipeline/reports/performance_standard.py`).
  - A route under a floor, or one whose feed reports only zero delay, is not judged. Its
    `not_judged` says why, and the panel writes that instead of a verdict.
- **Colour.** A bar's colour and length come from the printed figure, rounded to a tenth,
  so two rows printing the same figure share a colour.

## Scope

Every analysis screen reads and writes one shared scope in the URL through
`frontend/src/api/scope.ts`. The backend validates the same parameters in `api/range.py`'s
`clamp_range_ctx`. The exception is `late`/`early`, which each endpoint declares itself.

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
| `late`, `early` | on-time tolerance in seconds, `0`–`3600`; `early` also takes `any`, every early departure on time |

Rules both sides share:

- **`dow` is canonical.** A list is de-duplicated and put in Monday-first order. A list
  that is exactly a group becomes that group: `mon,…,fri` is `weekday`, `sat,sun` is
  `weekend`, and all seven are `all`.
- **`hour` excludes `time_band`.** In the browser `hour` wins. The API answers 422 when a
  request carries both.
- **`service` selects dates, not rows.** A value is the timetable a date runs by the
  agency's own calendar (`pipeline/day_types.py`), never the observations' raw
  `service_type`. `resolve_service_dates` turns it into the window's dates once per
  request. On an agency split 平日 / 土日祝, `土曜` and `日祝` each select its 土日祝 dates,
  so a link shared across agencies never comes back empty.
- **Invalid values.** An invalid value in the page URL falls back to that condition's
  default. The API answers 422.
- **Other params survive.** `scope.ts` writes only its own params, so `report`, `sort`,
  `by`, `doc`, `sub_tab` and `compare` survive a scope change. An agency switch keeps the
  destination plus `by` and `doc` (`agencySwitchHref`).
- **Each screen keeps its own scope.** The rail, tab bar and palette open a screen with
  the scope that screen last showed for the agency (`frontend/src/api/screenScope.ts`).
  The record lives in sessionStorage and holds only params a URL states outright, so the
  default period keeps rolling.

Every endpoint behind these screens returns `scope_applied`: one boolean per field in
`api/scope_applied.py`'s `SCOPE_FIELDS`, saying whether the response honoured it.

- **Where it is declared.** Per-report sets are `_REPORT_HONOURS` in
  `api/routers/reports.py`. Overview, network and map declare theirs in their own routers.
- **`late`/`early`.** `on_time`, `route_table`'s on-time column and `council_summary`
  apply them, and `early` also moves the early-departure threshold. A missing one takes
  the default preset's value (`DEFAULT_PRESET`, `standard_m1_p5`: at most 60 s early and
  300 s late, mirrored by `frontend/src/api/onTimeDefault.json`). `early=any&late=60` is
  the `legacy_60s` window. The over-5-minutes figures keep their own fixed threshold.
- **Split figures.** `council_summary` also answers `delivered_scope_applied`. Its
  service-delivered figures come from per-agency aggregates and honour only `from`/`to`,
  so under a narrower filter it labels them as the whole agency's.
- **Not yet honoured.** `hour`, `stop` and `dir` are accepted and validated, but no
  endpoint honours them: no aggregate keeps a route's departures by date and hour, and
  none carries `direction_id`.

### The scope bar

`frontend/src/components/scope/ScopeBar.tsx` is the app's one filter component. Pulse,
Routes, Time, Why, Compare and the Reports summary show the scope as a row of labelled
conditions, for example `期間 [9/1〜9/28 28日] 曜日 [すべて] 時間帯 [全日] 系統 [すべて]`. The order
is the period, days, timetable, time, routes, stop, direction, on-time tolerance and early
tolerance. Other screens with filters use the same bar:

| Screen | Scope | Conditions used | Saved views / pin |
|---|---|---|---|
| A route's page | The URL's; the page's route is its baseline, never marked changed or reset | What any of its sections used (`mergeScopeApplied`) | Yes; the menu ends with "Pin to My routes" |
| Live | The URL's; a routes change also drops the map selection | `LIVE_SCOPE_APPLIED`: routes and the on-time window | No |
| Compare ▸ Agencies | The URL's | The endpoint's `scope_applied`, and the period alone until it answers | No |
| Places | The URL's, outside any agency; its Days control writes `day_type` and leaves `dow` alone | The period, and the days as the timetable day type | No |
| Corridors | The URL's, outside any agency | The period alone | No |
| Notebook | The open thread's `filter_ctx`, seeded from the URL's for a new thread | `THREAD_SCOPE_APPLIED`: the conditions a thread stores | No |
| Why ▸ slow segments | Its own (`slowZoneScope`): a day type, a departure band, every route, the latest complete weeks | `SLOW_ZONE_APPLIED`: the days and time band | No |

The route forecast, the delay record, the planned-departures map and Transfers have no
bar.

How the bar behaves:

- **Locked conditions.** A screen that fixes a condition passes it as `locked`. It shows
  greyed, opens nothing, Reset leaves it alone, and one line under the row says why. Why
  locks the time of day, and Compare's weekday-against-weekend view locks the days.
- **Unused conditions.** Each screen passes its main response's `scope_applied`. A
  condition the screen didn't use is left out while it is at its default, and shows greyed
  with 「この画面では使われません」 once it differs. A screen that passes nothing uses every
  condition. While the screen reloads, the bar keeps its last answer so it doesn't jump.
  AnalysisTab passes a report's map only once that report's response is on screen.
- **Coverage.** `GET /api/{agency_id}/scope/coverage` (`pipeline/reports/feed_coverage.py`)
  splits the period's days into observed, missing and not yet aggregated. It is keyed on
  the period alone, and days or timetable filters never change it, so a weekday filter
  never reads as missing data. The period then reads as 「30日・観測28日」.
- **The controls' data.** Once a control opens, `GET /api/{agency_id}/scope/summary`
  (`pipeline/reports/scope_summary.py`) feeds its figures from `agg_route_daily_dist`
  alone: daily bars on the period control, a mean per weekday and per route, and the
  on-time share at each late tolerance. Each figure ignores the condition it helps choose.
  The aggregate has no hour, stop or direction, so with one set the controls say their
  figures cover the whole day.
- **Applying.** A single choice writes at once. The days and routes controls stage their
  picks behind their own Apply, so a half-built selection never reaches the screen.
- **Saved views and reset.** Any visitor can save named views in this browser
  (`PresetMenu`). 「リセット」 appears once a shown condition differs from its default, and
  resets every condition the bar shows.
- **Props.** `source` swaps in another scope and its writer (the Notebook). `actions={false}`
  drops the saved views and pin. `figures={false}` skips the summary and coverage reads,
  for screens that don't count over one agency's period. `screen` fits the bar to a screen
  that answers for less than the URL's scope.

## The definition stamp

Every JSON report response and CSV export carries a `definition` block
(`pipeline/reports/definition.py`, `DefinitionMeta`). The methodology lists what it says
to a reader ([Definition stamp](../methodology.en.md#definition-stamp)). It renders in the
CSV preamble, the council report's footnotes, the delay record's summary and the screens'
「集計のしかた」 block (`DefinitionMetaBlock`). The rules that keep it honest:

- **Resolved, never hardcoded.** The tolerances come from the same params `get_report`
  validates, so a custom-tolerance export can't read back as the default. `preset` names
  the window, `standard_m1_p5` when the request names none.
- **`source` and `built_at`.** `source` is `live` when rows come from a live scan
  (`report_reads_aggregates` in `pipeline/reports/rankings.py`). Then `built_at` is null
  and the stamp says 対象外（ライブ集計）. Otherwise `built_at` is the newest time analyze
  rewrote any of the agency's aggregates (`agg_table_state`). `stamp_build` reads it before
  the rows, and clears the compute caches when analyze has recorded a newer build.
- **`pre_floor_methods`.** Dates before an agency's retention floor keep the method that
  built them. The stamp names that method only when it differs from the current one or
  was not recorded.
- **`value_basis`** is always `feed_prediction`: figures come from the delays the feed last
  predicted, never from an observed passage. `prediction_validations` gives each agency's
  newest recorded validation, whatever the request's dates
  ([prediction-validation.md](prediction-validation.md)).
- **`timetable_versions`.** Each timetable in force, with how many of the request's days
  it covers. A version is named by its zip name and by `content_hash`, the first eight hex
  digits of the content the archive maps that name to. Two names with one hash carried
  the same timetable.
  - The hash is read from the Postgres mirror `static_version_contents`, never from
    ClickHouse.
  - Beside aggregates, a name carries its hash only when those aggregates were rebuilt
    after the name was mapped to that content.
  - A live scan files every observation under the timetable in force on its service date,
    as analyze does (`pipeline/live_filing.py`), so its figures and the aggregates agree.
- **`source_mix`.** Per agency, how many days most observations came from the archive,
  from the live path, or from neither. A tie reads live. It counts days rather than
  observations, because a live day holds far fewer observations than an archive day.
- **`feed_quality`.** The whole agency's observation coverage and clamp share over the
  period, whatever filter narrows the figures, by the agencies board's comparability rules
  (`compute_agency_feed_quality`). So a report, the agencies board and the feed-quality
  scorecard's month agree over the same days: all three end coverage at the newest day
  any listed agency observed, and count the clamp share over the whole period. A figure
  that can't be computed is null beside its reason, never 0. The council report reuses the board's cached row instead of reading its
  own.
- **The credit.** Every report CSV's preamble ends with a one-cell credit for the open
  data behind it (`credit_line` in `pipeline/data_sources.py`), read from the frontend's
  `dataSources.json` and `credits.*` keys. It is the one row in the UI's language: the CSV
  links add `lang`, because a plain download sends the browser's `Accept-Language`. `lang`
  applies only to `format=csv`, `xlsx` or `pptx`, and is a 400 elsewhere. The annotations
  of the period sit just above the credit ([annotations.md](annotations.md)).

## Request path

| Hook (`frontend/src/api/hooks.ts`) | Endpoint | Source |
|---|---|---|
| `useReport` | `GET /api/{agency_id}/reports/{report_type}` (`get_report`) | `pipeline/reports/rankings.py`, `route_table.py`, `dwell_run.py`, `council.py` |
| `useForecastOverview`, `useForecastHeatmap` | `GET /api/{agency_id}/forecast/overview`, `/forecast/heatmap` | `agg_route_hour_dow`, re-pooled on read, plus `agg_route_forecast_ml` under the flag |
| `useScopeSummary` | `GET /api/{agency_id}/scope/summary` | `pipeline/reports/scope_summary.py`, Postgres only |
| `useScopeCoverage` | `GET /api/{agency_id}/scope/coverage` | `pipeline/reports/feed_coverage.py`, Postgres only |
| `useDelayRecordTrips`, `useDelayRecordStops` | `GET /api/{agency_id}/delay_record/trips`, `/stops` | `pipeline/reports/delay_record.py`, a live ClickHouse scan ([reports-tab.md](reports-tab.md)) |

How `get_report` reads:

- Each report reads a precomputed `agg_*` table by default and falls back to a live
  ClickHouse scan under a `time_band`. `hourly_heatmap` also scans under a `routes` filter,
  because `agg_hour_daily` pools every route. `route_table` also scans for an on-time
  bound in the histogram's open end buckets.
- `dwell_run` never scans live: a time-band request gets `time_band_supported: false`.
  `delay_certificate` always scans live, because no aggregate keeps single departures.
- Every per-route report is one row per route over all its observations, never split by
  the raw `service_type`.
- The route lists leave out retired route codes and zero-delay routes unless asked
  (`route_list` in `pipeline/route_catalog.py`). A code that is both counts as retired.
- `on_time` rows carry `margin_pp`, the 95% Wilson half-width in points, which drives the
  「誤差大」 badge.
- `?format=csv` streams the same rows as a UTF-8-BOM CSV. Its column headers are the
  Japanese `_REPORT_CSV_COLUMNS` in `api/routers/reports.py`.

## Where the code lives

- `frontend/src/tabs/AnalysisTab.tsx`: the Time shell, the report row and each report's
  body.
- `frontend/src/components/analysis/WhyAnalyses.tsx`: Why's three analyses and the
  not-shown list.
- `frontend/src/tabs/RouteTableScreen.tsx`: the Routes table.
- `frontend/src/components/scope/ScopeBar.tsx` and `frontend/src/api/scope.ts`: the scope
  bar and the URL scope.
- `frontend/src/routes/destinations.ts`: which screen hosts each report, `reportHref`, and
  the Routes table's sorts.
- `api/routers/reports.py` and `pipeline/reports/`: the endpoints and their computations.

## Tests

- Backend: `tests/api/test_reports.py`, `tests/api/test_forecast_heatmap.py`,
  `tests/api/test_forecast_overview_endpoint.py`, `tests/unit/test_dwell_run.py`,
  `tests/unit/test_definition_meta.py`, `tests/unit/test_council_report.py`, and the
  `agg_route_daily_dwell_run` cases in `tests/pipeline/test_analyze.py`.
- Frontend: `frontend/src/routes/destinations.test.ts` (every report type has exactly one
  home), `frontend/src/tabs/destinationTabs.test.tsx` and `RoutesIndex.test.tsx` (which
  screen hosts which types), and the tests beside `CompareBars`, `HeatSurface`,
  `RouteForecastSection` and `ReportTable`.
- To check by hand, load and analyze an agency (`make fetch-ingest`, then `make analyze`),
  run `make serve` and `make frontend-dev`, and open Time, Why, Compare and Routes.

## i18n

- Frontend strings live under `reports.*` in `frontend/src/i18n/locales/{ja,en}.json`,
  plus `forecast.*` and `time_bands.*`. The rail labels are `nav.routes`, `nav.time`,
  `nav.why` and `nav.compare`.
- CSV column headers are Japanese in `_REPORT_CSV_COLUMNS`, not in `_LOCALES`. Update that
  table when a report's columns change.
- The CSV credit follows the UI's language (see [The definition stamp](#the-definition-stamp)).
