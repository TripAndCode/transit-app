# Analysis tab

English | [日本語](analysis-tab.ja.md)

Dense, desktop-oriented report screens: the live-queried report types
(trend, the route delay list, the weekday/weekend comparison, the
dwell and running split, the council summary, the delay record) plus a
route-forecast section. Each is scoped to the shared
date/dow/time-band/service/route filter, except the forecast, which reads the
route alone. The Routes table, the screen for ranking routes, shares the same
scope and the same scope bar.

## How a user reaches it

- Hosted by three of the rail's destinations. Time passes AnalysisTab the
  report types it hosts (`TIME_REPORT_TYPES` in
  `frontend/src/routes/destinations.ts`); Why and Compare each have one
  report and render it through `SingleReportScreen`, full width with no
  report row, whatever `report` a link carries (`WHY_REPORT`,
  `COMPARE_REPORT`):
  - Time (`/agencies/:agencyId/time`, `frontend/src/tabs/TimeTab.tsx`) —
    `trend`, `route_delay`, `route_forecast`. `route_delay` carries its own
    timetable chips (すべて, 平日, 土日祝) bound to `service`, because the
    scope bar's timetable select offers 土日祝 only to an agency whose
    calendar has that bucket; 土曜 or 日祝 set on the bar checks no chip. A
    link to a retired `dow_weekday`/`dow_weekend` list opens `route_delay`
    on its timetable, its `dow` dropped
    (`frontend/src/routes/retiredReports.ts`);
  - Why (`/agencies/:agencyId/why`, `frontend/src/tabs/WhyTab.tsx`) —
    `dwell_run` for any `by` other than `segments`, with the rain (`WeatherDelayPanel`) and long-gap
    (`HeadwayQualityPanel`) panels beside it. `WhyAnalyses`
    (`frontend/src/components/analysis/WhyAnalyses.tsx`) draws the three:
    the ones with something to show first, in full, and each one that can't
    be shown once in a closing 「表示できない分析」 list, with a status chip and
    the sentence giving its cause (`components/analysis/notShown.ts`), not
    as an empty card;
  - Compare (比較) in the
    rail (`/agencies/:agencyId/compare`, `frontend/src/tabs/CompareTab.tsx`)
    for any `by` other than `agencies`, `supply` and `transfers` (default
    `periods`) — `compare_ranking`.

  The other views of these screens (Why's slow segments with `by=segments`;
  Compare's agencies board, planned-departures map and Transfers board;
  the Routes screen's admin-only report cards) are not AnalysisTab screens.
  The agencies board is `docs/features/network-tab.md`, the report cards
  `docs/features/route-report-card.md`.

  Reports hosts it too, for the export-style types `council_summary` and
  `delay_certificate` (`/agencies/:agencyId/reports?doc=council` or
  `?doc=certificate`, see `docs/features/reports-tab.md`).
- Routes (`/agencies/:agencyId/routes`, `frontend/src/tabs/RoutesIndex.tsx`)
  is not an AnalysisTab screen: `frontend/src/tabs/RouteTableScreen.tsx`
  lists every route in one table, the `route_table` report, sorted by the
  figure the reader picks. See "The Routes table" below.
- Redirects keep the query string: `/agencies/:agencyId/analysis/:reportType`
  and `/agencies/:agencyId/reports/:reportType` send a report-type segment to
  the screen hosting it (with `report=<type>` on Time, `by=dwell_run` on Why, `by=periods` on Compare, the
  Routes table sorted as that list was ordered for `ranking`, `ranking_best`,
  `on_time` and `worst_5min`, and `doc=council` / `doc=certificate` on
  Reports). The named `analysis/`
  segments go to their screens: `when` to Time, `why` to Why, `rider` to
  `routes?sort=on_time`, `compare` to `compare?by=periods` (`by=agencies`
  when `mode=agencies`), `overview` and `predict` to Pulse, and `where` as
  described in `docs/features/route-analysis-tab.md`. Any other
  `analysis/` or `reports/` segment goes to Pulse.
  `/agencies/:agencyId/forecast` goes to `time?report=route_forecast`
  (`frontend/src/routes/legacyRedirects.tsx`, through `reportHref` in
  `destinations.ts`).
  Their removal date is `LEGACY_REDIRECTS_REMOVE_AFTER` in that file; the
  scheduled `nightly-extended` workflow fails once it has passed.
- Reach it from the Time, Why and Compare rail entries, the command
  palette's report items (through `reportHref`, which opens the screen
  hosting the type), or the links on Pulse, the Reports period summary and
  the Notebook's cards, each carrying its scope (see ▸ One home per question).
- Top-level component: `frontend/src/tabs/AnalysisTab.tsx`, which takes
  `reportTypes` and an optional `defaultReport`, and reads the selected one
  from the `report` search param: the param when the screen hosts that type,
  else `defaultReport` when the screen hosts it, else the screen's first
  type. It composes the report row and the selected report's body;
  `SingleReportScreen` (same file) renders one report's body with no row.

What the user sees/does:

- **Scope bar** — `frontend/src/components/scope/ScopeBar.tsx` (see Scope
  below); a condition the open report's `scope_applied` did not use shows
  greyed once it differs from its default.
- **Report row** (above the report; only on screens with several reports,
  Time and the Reports documents — Why and Compare have none) — one
  segmented control (`frontend/src/components/ui/Segmented.tsx`) with an
  option per report type the hosting screen owns; choosing one sets
  `report={reportType}` on the current URL, keeping the filter query string.
  The open report's one-line description is the row's subtitle. A `?` hint
  icon (`frontend/src/components/InsightHint.tsx`) explains what each report
  type means. The rail lists screens only, so this row is the one place Time
  switches reports.
- **Report body** (below the report row, full width) — for most report types,
  `frontend/src/components/ReportTable.tsx` renders the rows, and the report
  heading carries a CSV download link. An empty result shows `EmptyState`
  naming the active filters, with recovery actions from
  `frontend/src/components/emptyStateRecoveries.ts`, each shown only when it
  applies: clear the route filter, reset the service type to all, and jump
  to the latest data. `route_delay` folds its rows with `RouteDelayGroups`
  (`frontend/src/components/analysis/RouteDelayGroups.tsx`, grouping in
  `routeDelayGrouping.ts`) into the delay ramp's steps, its two lightest
  merged: 5 min or more, 3.5–5, 2.5–3.5 and under 2.5, each route judged on
  its average as shown (one decimal). Each fold is a `<details>` whose
  heading names the band, how many routes it holds, and its slowest route
  with that route's average. An empty band is left out, and only the slowest
  band opens. A closed fold mounts its rows only once opened, because a fold
  draws its slice without `ReportTable`'s row cap. The folds are slices of one
  sorted `ReportTable` list, so ranks run on from fold to fold. The list is
  keyed by the report and the scope, so a timetable chip or any other scope
  change folds it back. Same-name
  routes are told apart by `useRouteNames`, which adds where each runs and
  its route ID. Admins also get a collapsed raw-rows `<details>` under
  any report other than `trend` or `route_forecast` that has rows; it shows
  the response's text summary. `trend` opens with its answer in place of the
  report name: `TrendAnswerHeading`
  (`frontend/src/components/analysis/TrendAnswerHeading.tsx`) names the
  weekday and time band with the highest average delay (`dow_band.worst`,
  which already leaves out low-confidence buckets), that average, and the
  days and observations it pools (`frontend/src/components/charts/trendAnswer.ts`,
  counting the same hourly cells the server pools). With no `worst`, or over
  a single day, the heading stays the report name. The period line and the
  definitions move from under the heading to under the heat surface, beside
  the days and observations the charts rest on. `trend` then renders
  `TrendBlock` (defined inline in
  `AnalysisTab.tsx`): a day-of-week x hour heat surface with "By hour" and
  "By band" profiles
  (`frontend/src/components/charts/HeatSurface.tsx`; its bands, like the
  forecast grid's columns, are the `time_band` filter's own seven:
  `pipeline/reports/forecast.py`'s `BANDS` is built from `api/range.py`'s
  `TIME_BAND_RANGES`, and `frontend/src/api/timeBands.ts` mirrors the hours),
  a daily line chart
  (`frontend/src/components/charts/DailyChart.tsx`) carrying the agency's
  annotations ([annotations.md](annotations.md)), and an hourly heatmap
  (`frontend/src/components/charts/HourlyHeatmap.tsx`). `dwell_run`
  instead renders `WhyAnalyses`, whose `DwellRunBlock` decomposes
  `arr_delay` (populated only for `ingest_strategy == 'static_join'` feeds)
  and `dep_delay` separately from the existing delay histogram. It draws each
  route as one 100% bar, dwell's share of dwell plus running average first,
  sorted by that share (ties on route code, routes without a share last, in
  the frontend), with the seconds and counts in a hover tooltip and the table
  behind a Chart/Table switch. The feed reports a stop's arrival and its
  departure in separate polls, and a trip's last stop only as an arrival, so
  analyze pairs them per stop visit (trip, service day, stop) with
  `pipeline/db.py`'s `build_stop_visits_ch_sql`, each side the latest
  plausible reading of its own kind under the same delay clamp. Dwell needs
  both sides of a visit, and counts only a departure the feed reported after
  the arrival: the visit's latest plausible departure poll must come at or
  after its first plausible arrival poll, polls ordered by capture time and
  then file name (the builder's `dep_observed`).
  A departure whose every poll precedes the arrival is the prediction still
  standing when the bus arrived, and leaves the visit without a dwell sample.
  Running time needs this visit's arrival and the previous visit's departure,
  however that departure was reported, which is how the terminus gets one. A route
  with neither a dwell nor a running
  sample in range is left out; when routes are in scope but every one is,
  the payload stays `available` and names `no_paired_samples`, which the
  not-shown list states without suggesting another filter (an empty scope
  carries no reason and gets the filters' own empty state). When the
  agency's arrival data isn't trusted
  (`available: false`), the split joins the not-shown list under the reason
  the payload names (`unavailable_reason`, from
  `pipeline.strategies.static_join.coverage_gap`): `feed_unsupported` (the
  ingest strategy cannot carry the fields), `probe_refuted` (the live
  verdict found one missing), `probe_expired` (the verdict lapsed or is
  partial and awaits the daily re-probe) or `never_probed`, with the JST day
  of the last probe in `last_checked`; it is never drawn as a misleading
  zero. The split keeps no hour, so the Why screen asks for the whole day
  (`wholeDay` in `components/analysis/wholeDay.ts`), and its scope bar
  shows the time of day fixed there with the reason under the row, whatever
  the scope holds for other screens. Only an admin is shown the
  probe state itself (its status chip and check date); a reader gets
  "Not available" and one neutral line, and `feed_unsupported` /
  `probe_refuted` read as the feed fact without the date.
- Why's rain panel mounts only while `GET /api/config` reports
  `weather_enabled`; until it answers, or while the flag is off, it neither
  mounts nor fetches.
- `/headway_quality` carries the same `unavailable_reason` / `last_checked`
  fields, and names `no_high_frequency_routes` ahead of
  any coverage reason when no timetable in force over the period classes a
  route high-frequency: the class each keeps at the current version
  (`route_headway_by_content.is_high_frequency`, `pipeline.headways.is_high_frequency`),
  the loaded one standing in where those are unknown, a timetable recorded
  before classes were kept included.
  It judges each day by the timetable in force on it, from every service
  that timetable's calendar runs that day, and
  counts the days it could not: `days_timetable_not_kept` (left out, their
  timetable's calendar or schedule not kept) and `days_scheduled_wait_not_kept`
  (pooled, but their timetable kept no scheduled wait, so the routes pooling
  them show no excess wait). The panel states each count above its table.
  `route_forecast` instead renders `frontend/src/components/RouteForecastSection.tsx`
  (agency-wide landing view, or a per-route detail view when exactly one
  route is selected in the shared filter - see its own file-header comment).
  `compare_ranking` opens with its answer in place of the report name:
  `CompareAnswerHeading` (`frontend/src/components/analysis/CompareAnswer.tsx`)
  names the day type with the higher average delay over the listed routes and
  by how much (「平均遅延に差はありません」 when the two print the same), both
  means, and the days and observations each side rests on. Those figures are the
  response's `compare_summary`. Each side's mean averages the means of the
  routes the list keeps, every route weighted by its observations on both day
  types together, so a route weighs the same on each side and the overall gap
  is a weighted mean of the routes' own gaps
  (`pipeline.reports.rankings.summarize_compare`); a CSV carries none, and with none the heading stays the report name. Above the
  list, `CompareBreakdown` counts, as plain text, the routes running later on
  each day type and those with no gap, as their printed figures read, and adds
  a line leading into the list when some route's printed gap is wider than the
  overall one. The list is
  `frontend/src/components/charts/CompareBars.tsx`, under its own title
  (「平日と土日祝の差が大きい系統」, 「差の大きい順」): one dumbbell per route on
  a single minutes axis, a circle (series 1) for the 平日 mean and a diamond
  (series 2) for the 土日祝 mean, joined by a thin line, so the two read
  apart by shape as well as colour. The legend (body size, both marks) and
  the axis sit above the rows. Routes are ranked by the printed gap, largest
  first, and the gap is one compact figure at the row end (「+3.0分 平日」, the
  later side named, in a neutral ink; 「差なし」 when the two print the same).
  The top 10 are listed and the rest fold behind 「ほか○系統」. Hovering or
  focusing a row shows both means and the observations each rests on
  (`compare_ranking` rows carry `weekday_samples` and `weekend_samples` after
  the five figures; the CSV keeps its five columns), and a row resting on fewer
  than `FEW_DATA_MIN_SAMPLES` observations on either side carries the few-data
  mark. The axis starts at 0 and reaches below it only for a route running
  early.
  The two series colours are `--series-1` and `--series-2` in `global.css`, a
  fixed-order categorical pair kept apart from the delay ramp and the accent.
  The tab asks for the API's maximum length, so the whole compared list is
  ranked.
- At or below `MOBILE_BREAKPOINT_PX` (640 px,
  `frontend/src/hooks/useMediaQuery.ts`) the report row folds into two
  columns; the tab otherwise stays desktop-oriented by design. The report row
  is left out of a print.

## One home per question

Four questions are each drawn in full on one screen. Everywhere else they
appear, they are a short form with a link to that screen, built with
`reportHref` from the scope the short form was counted over, so the
destination opens on the same figures.

| Question | Home | Short forms that link to it |
|---|---|---|
| Which routes are worst? | Routes table (`route_table`) | Pulse's routes to check (the table's own first rows, `RoutesPreview`); the Reports period summary's list; the Notebook's ranking and on-time cards |
| Weekday against weekend | Compare (`compare_ranking`) | Pulse's day-type figures; the Notebook's weekday/weekend card (`compare_segments` with `dimension=dow`) |
| At which days and hours? | Time's `trend` (its day × hour surface and hourly heatmap) | Pulse's heaviest-hour card and fact row |
| The trend | Time's `trend` (its daily chart) | Pulse's sparkline; the Reports period summary's chart; the Notebook's trend card |

Kept on purpose, because each answers a different question:

- Time's `route_delay` ranks routes on one timetable at a time ("which
  routes are worst on weekdays"); `compare_ranking` keeps only routes
  observed enough on both sides, so the list is not a copy of it.
- The route forecast's day × time-of-day grid pools every past week into a
  forecast for the coming days, not the scope's period.
- Live's mean delay by hour is one vehicle's trip today.
- Pulse's delay concentration ranks routes by their share of the period's
  total delay, which no Routes sort offers.
- The Reports period summary keeps its chart and ten-row list, because it is
  the printable period document; each links to its home.
- The Notebook's cards stay answers in a saved thread, each linking to its
  home; a one-route card links to its route's page instead (`ask-tab.md` ▸
  Link to the question's home). The per-day-type split of one route
  (`compare_segments` with `dimension=service_type`) has no home and no link.

What the short forms deliberately leave out:

- Each listed route's change from the window before, on Pulse's preview.
  The movers still show the routes that changed most.
- The moderate and mild band counts beside the preview. The hero keeps the
  count of routes averaging 5 minutes or more late.
- The routes of one hour of the day, which Pulse's hour chart opened. The
  Routes table has no single-hour scope; a time band narrows it to the band
  around an hour.

## The Routes table

`RouteTableScreen` asks `GET /api/{agency_id}/reports/route_table` for one row
per route over the scope:

- **Columns.** Average delay, on-time rate, the share and the count of
  departures over five minutes late, and observations; the early-departure rate
  joins them under 「統計を表示」. The
  on-time cell carries the 「誤差大」 badge when its 95% interval is wider than
  ±5 points. The early-departure rate counts the departures more than the
  definition's `early_departure_sec` early: the window's early tolerance, one
  minute by default, or one minute while every early departure counts as on
  time. Its header and the note under the table name that threshold; it is
  not a sort.
- **Statistics, on request.** The observation count is a statistic about a
  row's figures, so it shows only while the reader ticks 「統計を表示」 /
  "Show statistics" (`frontend/src/components/analysis/StatisticsToggle.tsx`).
  One per-browser setting (`frontend/src/api/statisticsPref.ts`, localStorage
  `transit.showStatistics`, off by default) drives these tables and no others:
  - a `ReportTable` column marked `stat`: the Routes table's observations
    and early share, and the route delay list's median and 90th percentile
    (`hasStatisticsColumns` decides where the toggle shows). The route delay
    list keeps its observations in view, because each average there is read
    against how much data it rests on;
  - Why's dwell and running medians, 90th percentiles and counts, and rain
    against dry's counts;
  - headway quality's spacing CoV and gap count, on Routes and Why;
  - the period summary's counts.

  A shared snapshot leaves them out whatever the setting. The route page's stop bars, the agencies board's interval and observations, the
  notebook and the council report keep their counts: the board's are its
  fairness gate's evidence and the council report is the deliverable.

  A count may be hidden only while the figures it qualifies carry the
  few-data mark when it is thin (`frontend/src/components/FewDataMark.tsx`).
  The Routes table uses the floor its response echoes
  (`reliable_min_samples`). The route delay list, dwell and running, and
  headway quality name none, so they use `FEW_DATA_MIN_SAMPLES`, the frontend
  twin of `RANKING_MIN_SAMPLES` that a test ties to the server. While the count
  is hidden, each count marks one figure: the sorted figure (else the first)
  in a `ReportTable`, each dwell or running average by its own count, and
  headway quality's excess wait. A missing figure ("—") carries no mark. The 「誤差大」 badge stays on the on-time
  cell, and rain against dry keeps its low-confidence badge. CSV exports are
  built from the rows, not the screen, and keep every column. A browser print
  shows what the screen shows, without the toggle.
- **Sort.** `sort` picks the figure: `avg`, `on_time`, `late5_share` or
  `late5_count`. The routes that need attention come first; `order=best`
  turns the order around. The sorted column alone carries the bar and the
  weight, its header carries `aria-sort`, and on a phone it heads each card.
- **Former list links.** A `report` (or a `sort`) naming one of the route
  lists the table replaced opens it sorted the way that list was:
  - `ranking` → `avg`;
  - `ranking_best` → `avg` with `order=best`;
  - `on_time` → `on_time`;
  - `worst_5min` → `late5_count`.

  `routeTableView` in `frontend/src/routes/destinations.ts` resolves this;
  `report` wins over `sort`. `order` turns the view around only beside a
  table sort or the on-time list, the one former list with an order to
  choose; beside the others it is a leftover from that list and is
  ignored.
  Changing the sort, the order or a toggle writes `sort`/`order` and drops
  `report`. `reportHref` sends those four report types (the command palette's
  report items) to the table the same way.
- **Labels follow the rows.** The response names its own `sort` and
  `order`. While another sort loads, the table keeps showing the previous
  rows, and its sort marks and bar stay on the column those rows are sorted
  by.
- **One population for every sort.** Routes observed fewer than
  `RANKING_MIN_SAMPLES` times are left out unless `sparse=1`
  (`include_sparse`), whatever the sort. Retired route codes and
  zero-delay routes are left out unless `retired=1`/`zero_delay=1`.
- **The counts.** `retired_rows`/`zero_delay_rows` are counted over every
  route the table ranks, not the shown prefix, so they stay the same across
  sorts and lengths. The line above the table says how many each reason
  leaves out. `rows_total` is the count the table ranks under the current
  toggles. The screen asks for the API's maximum (`REPORT_ROWS_MAX`) and
  pages it twenty routes at a time, ranks running on across pages; the
  pager's show-all lists every route it holds in one table. When more
  routes qualify than it holds, the pager counts its ranks against
  `rows_total` and its show-all names the top it holds instead. The Export
  menu's CSV and workbook carry every route whichever page is open, and a
  bar's length is measured against the whole table on every page. A new
  sort, filter or window opens on page 1.
- **Context.** One line under the heading names the window
  (「30日間（…）の集計です。」) and the observation floor below which a route
  is not ranked. Naming the window keeps the figures from being mistaken for
  the Pulse screen's shorter window. The table comes right after the
  controls, and the definition's disclosure (「集計のしかた」) holds the
  reference legend. Under the table sit the on-time definition, a preset
  called by its reader's name (「定時（業界標準） = 遅れ5分以内、早発1分以内。」
  by default), and what 「5分超」 counts.
  `HeadwayQualityPanel` follows the on-time sort.
- **Trailing reference.** The `route_table` and `on_time` responses carry
  `reference`: each listed route's own on-time rate and average delay over
  the 90 days ending the day before the period, under the same scope and
  on-time window (`compute_route_references` in
  `pipeline/reports/route_table.py`). The figures are `compute_route_table`'s
  own over that window at a floor of one observation, so each reads as the
  table would print it for those days, from one aggregate read for every
  route, cached as the table is. Under a window only the merged histogram
  answers, that read merges the histogram over the 90 days, once per scope
  and window for the table and the on-time list together. The response names
  only the routes it lists, and a listed route the window never observed is
  `no_data`.
  - The withholding rules are Pulse's, in `pipeline/reports/reference.py`
    (`overview-tab.md` ▸ Trailing reference): data on fewer than four fifths
    of the selected days (`insufficient_days`, judged on the agency's feed,
    so it withholds every route), fewer than 100 observations of the route
    (`insufficient_samples`), or none (`no_data`). Every row is a route, so a
    time band is always the time band and routes combination Pulse cannot
    read either: `not_aggregated`, as is an on-time bound in the histogram's
    open end buckets. Both are decided before anything is read. The
    response-level `reason` and `samples` judge the scope's observations
    together; a reason there withholds every route.
  - The on-time cell carries a neutral chip, 「改善」, 「ほぼ同じ」 or
    「悪化」 (`onTimeReferenceMark` in
    `frontend/src/components/analysis/routeReferenceText.ts`), with the
    reference's rate in its tip, and a line inside the 「集計のしかた」
    disclosure says what the chips compare with, or why no route is
    compared, beside an ⓘ for the rules. A chip with a tip adds no words
    to the row, as the 「誤差大」 badge does, and sits before the figure so
    the column's figures stay aligned on their last character; the rule and
    the window are stated once, in that disclosure, rather than on every row.
    A route without a reference has no chip.
  - The judgement is a fixed tolerance in points
    (`onTimeReferenceJudgement` in
    `frontend/src/components/overview/storySentence.ts`): a change under 1
    percentage point (`FLAT_MAX_DELTA_PP`) is about the same, and a higher
    rate is better. A rate is already a share, so Pulse's share-of-the-figure
    bound (`FLAT_MAX_DELTA_PCT`) would let an 80% route move four points
    before it read as a change.
  - The CSV adds the reference's rate and, where it has none, why, as its
    last two columns, the window named in the first one's header.
- **Targets.** `PerformanceStandardPanel` follows the table under every sort,
  and the route page shows it for that route alone. It renders nothing until
  `GET /api/{agency_id}/performance_standards` returns a target to show. An
  `on_time_pct` target is judged on the Routes table's on-time figure for the
  route at its 100-observation floor (`compute_route_table` with
  `RANKING_MIN_SAMPLES`), over the page's scope less its route filter and
  under its `late`/`early` (or `preset`). The route page sends `route`, so the
  API returns that route's targets and reads its figures for that route
  alone. The panel states the definition from the response's
  `on_time_definition`, stamped as a report's is, and marks each figure
  「基準を満たす」 or 「基準に届かない」.
  - A route under the floor, or one whose feed always reports zero delay, is
    not judged. Its row's `not_judged` says why, with the route's observation
    count and the floor for the first, and the panel writes that in place of a
    verdict.
  - The route page's own on-time figure comes from the `on_time` list, which
    shows a route from 21 observations. Between 21 and 99, the page shows a
    rate the panel beneath it explains it does not judge.
  - A `service_delivered_pct` target is judged on the route's own
    service-delivered rate over the page's dates
    (`compute_service_delivered_by_route` in
    `pipeline/reports/service_delivered.py`), and a
    `vehicle_km_delivered_pct` target on the same rate where the timetable
    has route shapes. Neither follows the page's other filters, and the panel
    says so beneath the table. A route is judged only where the agency's own
    rate exists, every planned day of the dates has its plan by route saved,
    and the route has at least 100 planned trips and 100 observations, and
    not on a feed that reports zero delay only for it (`delivered_reading` in
    `pipeline/reports/performance_standard.py`). Its row's `not_judged` says
    which of these failed, with the count and floor for the two floors.
- **Colour.** A delay bar's colour and length come from the figure the cell
  prints, rounded to a tenth, so two rows printing the same figure share a
  colour. The severe-delay dot other delay tables draw is left off.

## Scope

Every analysis screen reads and writes one shared scope in the URL through
`frontend/src/api/scope.ts` (`useScope`, `parseScope`, `scopeToQueryString`,
`applyScopePatch`). The backend validates the same parameters in
`api/range.py`'s `clamp_range_ctx`, except `late`/`early`, which each
endpoint that takes them declares as its own bounded query params.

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

Rules the two sides share:

- **`dow` is canonical.** A list is de-duplicated and put in Monday-first
  order. A list that names exactly a legacy group becomes that group:
  `mon,…,fri` is `weekday`, `sat,sun` is `weekend`, and all seven days are
  `all`.
- **`hour` excludes `time_band`.** In the browser, `hour` wins and
  `time_band` is dropped. The API answers 422 when a request carries both.
- **`service` selects dates, not rows.** A value is the timetable a date runs
  by the agency's own calendar (`pipeline/day_types.py`), never the
  observations' raw `service_type`, which is a feed's own `service_id` and
  often empty. `api/range.py`'s `resolve_service_dates` turns it into the
  window's dates once per request, and every query filters on those dates.
  `土日祝` selects every weekend and holiday date. On an agency split
  平日 / 土日祝, `土曜` and `日祝` each select its 土日祝 dates, so a link shared
  across agencies never comes back empty; the scope control offers each
  agency's own buckets and shows such a value as the bucket it resolves to.
- **Invalid values.** An invalid value in the page URL falls back to that
  condition's default instead of reaching the API. The API itself answers
  422 for an invalid value of any scope field.
- **Unknown params survive.** `scope.ts` writes only its own params, so
  screen-local ones survive a scope change: `report`, `sort`, `by`, `doc`,
  `sub_tab`, and the route dossier's `compare=1` (the week-earlier overlay).
  An agency switch keeps the destination plus `by` and `doc`
  (`agencySwitchHref` in `destinations.ts`).
- **Each screen keeps its own scope.** The rail, the phone tab bar, the More
  sheet and the palette open a screen with the scope that screen last showed
  for the agency, never the scope of the screen being left
  (`frontend/src/api/screenScope.ts`). The record lives in sessionStorage, so
  a new tab opens every screen on its defaults, and it holds only the params
  a URL states outright, so the default period keeps rolling. Links whose
  job is to carry the current scope elsewhere (saved views) build their own
  query. The last-filter restore on a fresh visit (`filterPersistence.ts`) is
  keyed per screen the same way.

Every endpoint behind these screens returns `scope_applied`: one boolean per
field in `api/scope_applied.py`'s `SCOPE_FIELDS`, saying whether this
response honoured that field.

- **Where it is declared.** The honoured sets sit beside each endpoint.
  Per-report sets are `_REPORT_HONOURS` in `api/routers/reports.py`, and the
  panel endpoints' sets sit beside those; overview, network and map declare
  theirs in their own routers.
- **`late`/`early`.** They are the on-time tolerance, applied by `on_time`,
  `route_table`'s on-time column and `council_summary`; `early` also moves
  their early-departure rate's threshold. Each one left out is the default
  preset's (`DEFAULT_PRESET` in `pipeline/reports/rankings.py`, mirrored by
  `frontend/src/api/onTimeDefault.json`): `standard_m1_p5`, no more than 60 s
  early and 300 s late. `early=any` counts every early departure, so
  `early=any&late=60` is the `legacy_60s` window, as is `preset=legacy_60s`.
  A link or saved view that names only one of them gets the default for the
  other. Elsewhere they are
  ignored and reported as `false`, including `worst_5min`, whose over-5-min
  threshold stays its own `late_tolerance_sec`. `route_table`'s over-5-min
  share and count keep that fixed threshold too. The scope summary reports `early` as `true`, since
  it bounds that endpoint's tolerance curve.
- **Split figures.** `council_summary` also answers `delivered_scope_applied`
  (null on every other report): its planned/executed/service-delivered figures
  and data-quality caveat come from per-agency aggregates and honour only
  `from`/`to`. Under a narrower filter its headline, footnotes, CSV preamble
  and planned-trips tile label those figures as the whole agency's.
- **Not yet honoured.** `hour`, `stop` and `dir` are accepted and validated,
  but no endpoint honours them: no aggregate keeps a route's departures by
  date and hour, and none carries `direction_id`.

### The scope bar

The scope bar (`frontend/src/components/scope/ScopeBar.tsx`) is the app's
one filter component. Pulse, Routes, Time, Why, Compare and
the Reports summary show the scope above their content as a row of
labelled conditions, each a small label and a button holding its value,
for example `期間 [9/1〜9/28 28日] 曜日 [すべて] 時間帯 [全日] 系統 [すべて]`.
The order is the period, days, timetable, time, routes, stop, direction,
on-time tolerance and early tolerance. The other screens with filters use
the same bar and controls:

| Screen | Scope | Conditions used | Saved views / pin |
|---|---|---|---|
| A route's page | The URL's; the page's route is its routes baseline, never marked changed and never reset | What any of its sections used (`mergeScopeApplied` over the stop delays, the summary card's on-time list and the performance standard) | Yes; the menu ends with "Pin to My routes" |
| Live | The URL's; a routes change also drops the map selection | `LIVE_SCOPE_APPLIED` (`tabs/map/liveScope.ts`): routes and the on-time window | No |
| Compare ▸ Agencies | The URL's | The endpoint's `scope_applied`, and `BOARD_SCOPE_APPLIED` (the period alone) until it answers | No |
| Places | The URL's, outside any agency; its Days control reads and writes the day type (`day_type`, `pages/places/placeDays.ts`) and leaves the shared `dow` as it is | The period, and the days as the timetable day type | No |
| Corridors | The URL's, outside any agency | The period alone | No |
| Notebook | The open thread's `filter_ctx` (`source`), seeded from the URL's for a new thread | `THREAD_SCOPE_APPLIED` (`tabs/ask/filterCtx.ts`): the period, days, time band, timetable and routes, the conditions a thread stores | No |
| Why ▸ slow segments | Its own (`slowZoneScope` in `tabs/segments/slowZoneScope.ts`): the day type and departure band the URL's days and time read as, every route, and the latest complete weeks once they arrive | `SLOW_ZONE_APPLIED`: the days and time band | No |

The route forecast, the delay record, Compare ▸ the
planned-departures map and Compare ▸ Transfers have no bar. The forecast's own route picker reads and sets the
shared `routes` condition, and no other condition reaches it; the
delay record picks its own route and departure; the Transfers board reads a
defined pair (`pair`), one of its day types (`pair_day`) and the last 28
closed days, none of them a shared condition, and states its period and day
type above its figures.

`source` swaps the URL's scope for another one and its writer.
`actions={false}` leaves out the saved views and the pin, which hold and lay
out the URL's scope. `figures={false}` keeps the controls from fetching the
scope summary and the period's coverage: both are one agency's over the
scope's period, which the board (every agency), Places and Corridors (outside
any agency), Live (no period) and the slow segments (their own weeks) do not
count by, so their controls show without them.
`screen` fits the bar to a screen that answers for less than the URL's scope.
Its `scope` overrides the values the bar shows, `labels` replaces a value's
wording, and `controls` swaps in the screen's own control for a condition.
`locked` names the conditions it fixes whatever the scope holds: they show
their values greyed, open nothing, are left alone by Reset, and one reason line
under the row says why. Why fixes its time of day at the whole day this way,
and Compare's weekday-against-weekend view fixes the days at all days, since
it sets the two day types beside each other itself.
The slow segments lock the period and routes, and their own controls offer
only weekdays or weekends and holidays, a departure band with no whole day,
and the timetable.

- **Words.** `scopeTokens` in `components/scope/scopePhrases.ts` turns a
  scope into one labelled token per condition and names the `scope_applied`
  field each maps to. Timetable, stop, direction and the early tolerance
  are tokens only when set. A line picked by name reads as that line with
  its variant count, not as a route count. `scopeTitle` and the saved
  views' suggested names reuse the same words. The bar shortens a few
  values, since its label already names the condition: a default reads
  すべて or 全日, a timetable its day type alone, a direction its letter,
  and the early tolerance 「1分まで」 or 「すべて定時扱い」. The period carries its
  day count as a hint, and when the agency's feed holds data on fewer of
  those days, the observed count too (「30日・観測28日」).
- **Coverage.** `useScopeCoverage` reads `GET /api/{agency_id}/scope/coverage`
  (`pipeline/reports/feed_coverage.py`) for the period alone, keyed on
  agency, from and to, so changing any other condition never refetches, and
  without keeping the previous period's answer, so a count never sits beside
  the wrong dates. A period's calendar days split three ways: observed (the
  agency's `agg_daily_trend` holds the day), missing, and pending (after
  `last_closed_jst_day()`, not yet in the history). Day-of-week and
  timetable conditions do not change the count, so a weekday filter never
  reads as missing data, and a route that runs on fewer days than its
  agency is judged by whether the feed was there to see it, the rule the
  trailing reference uses (`feed_days`).
- **Popovers.** Every condition is a button that opens its own control in
  a `role="dialog"` popover (`ScopePopover.tsx`). Focus moves in. Escape
  closes it and returns focus to the button, through the shared Escape
  stack (`useTopmostEscape`), so an overlay opened over it takes the Escape
  instead. A click outside, or Tab walking off its last control, also
  closes it. It is positioned against the bar's section and slid left to
  fit, so it never runs off a phone screen. The controls are in
  `scopeControls.tsx`:
  - Period: presets ending on the agency's latest data day (see the
    controls' data below), and from/to dates (a start after the end is
    ignored).
  - Days: all, weekdays or weekend, seven weekday toggles that never
    remove the last day, and the timetable select.
  - Time: the seven bands and all day.
  - Routes: the grouped route picker.
  - On-time tolerance: 1/3/5 minutes, 5 by default, and a slider that writes
    when the drag ends.
- **The controls' data.** Once a popover opens or the strip is pinned,
  `useScopeSummary` reads `GET /api/{agency_id}/scope/summary`
  (`api/routers/scope_summary.py`, computed by
  `pipeline/reports/scope_summary.py`: the figures from
  `agg_route_daily_dist` alone, `feed_missing` from `agg_daily_trend`):
  - the period control draws the last 90 days of data as bars coloured by
    the delay ramp (`delayRampVar`, `--d0`…`--d4`) with a legend, each bar
    naming its date and mean. A day the agency's feed holds no data on
    (`feed_missing`) is drawn as a short mark, and the legend names that
    mark only when one is drawn; a day the feed holds but the chosen routes
    or timetable did not run draws nothing. Under the brush, when some of
    the period's days are unobserved, one sentence states the observed
    count and span, the missing days as runs (up to three, then 「ほかN日」
    counting days) and the days not yet aggregated (「集計前」), or that the
    period has no data at all.
    The period is outlined and the days outside it dimmed. A brush over the
    bars (`PeriodBrush.tsx`) selects a range by dragging across them, or
    moves one edge by dragging its handle; from the keyboard each handle
    moves a day at a time (Home/End, Page keys for a week). It writes when
    the drag, the key or the focus ends, and only the edge that moved, so an
    edge outside the window keeps its date. A tap, a cancelled drag or a
    non-primary button writes nothing. Presets are the last 7, 14 and 30 days and
    「収集開始から」 (from the earliest data day, at most 365 days back);
  - each weekday toggle shows that weekday's mean delay over the period;
  - each line in the route picker shows its mean delay over the period;
  - the tolerance control draws the on-time share at each late tolerance
    (0–10 min) with a marker and readout at the current one, and names the
    share on each preset. Each step is counted as the screens count it
    (`pipeline/histogram.py: count_on_time`): the one- and five-minute steps
    are exact when the early bound, if any, is on a bucket edge, read from
    the aggregate's exact columns, and the other steps are histogram
    estimates. An `early` over 300 s, below the histogram's
    floor, leaves the curve out. Beneath
    it, an early-departure choice sets `early`: none more than a minute
    early (the default, no param), which with the 5-minute pill is the
    `standard_m1_p5` window, or every early departure on time (`early=any`),
    which with the 1-minute pill is the `legacy_60s` window. An `early` a link
    set to anything else presses neither and is named beneath them. The
    bar's early condition, shown while `early` is set, opens the same
    choice. The scope summary
    reads the scope's `early` the same way, so the curve's early bound is
    one minute unless the scope names another.

  The bars ignore the period and the weekday filter, the weekday means
  ignore the weekday filter, and the route means ignore the routes filter,
  since each exists to choose that condition. The aggregate has no hour of
  day, stop or direction, so with one of those set the controls say their
  figures cover the whole day (and every stop and direction). The request
  carries only the fields the summary answers to (`scopeSummaryQuery`), and
  only the controls that draw its figures fetch it.
- **Live apply.** A single-choice change writes at once, the URL's with
  `replace`. The days and routes controls stage their picks behind their own
  Apply, so a half-built selection never reaches the screen.
- **Unused conditions.** Each screen passes its main response's
  `scope_applied`. A condition none of whose fields the screen used
  (`conditionUsed`) is not applied: the bar leaves it out while it is at
  its default and shows it greyed, marked 「この画面では使われません」,
  once it differs (`barConditions`). Its control still opens and edits it,
  but draws no figures and fetches none; setting it back to its default
  drops it from the bar, so the control closes and focus returns to the
  bar. The days control also holds the timetable, and the time control
  sets a band or an hour, so either field keeps it in use. A screen that
  passes nothing uses every condition. While the screen reloads, the bar
  keeps its last answer, so it does not grow every condition and shrink
  back on each change. Where a screen bands the day but takes no hour, the
  bar and its controls read the band, and the time control notes the hour
  a link carried as not used (「7時〜9時台はこの画面では使われません」,
  `scope.bar.unused_part`) until 「リセット」 clears it. On a phone the bar
  folds into one line that opens its controls; the line leaves a greyed
  condition out and ends with how many conditions the screen does not use,
  such an hour included (「使われない条件 2件」). AnalysisTab passes
  a report's map only once that report's response is the one on screen. A
  snapshot's statement marks an unused condition differently (see
  `docs/features/snapshots.md`).
- **Presets and reset.** Any visitor saves and loads named views, kept in
  this browser, at the end of the bar's row (`PresetMenu`). On a route's
  page (`pageRoute`) a view naming no route reads as that route, and the
  menu ends with "Pin to My routes", which pins that route to the rail's
  "My routes". 「リセット」 (named
  「条件をリセット」) appears once a condition the bar shows, the period
  and a greyed condition included, differs from what a reset gives back,
  and resets every condition the bar shows, greyed ones included. A
  route's page keeps its own route.

## Request path

| Frontend hook (`frontend/src/api/hooks.ts`) | Endpoint | Data source |
|---|---|---|
| `useScopeSummary(agencyId, scope, enabled)` | `GET /api/{agency_id}/scope/summary` (`api/routers/scope_summary.py: scope_summary`) | `pipeline/reports/scope_summary.py: compute_scope_summary()` — four reads of `agg_route_daily_dist` (span, daily, per-weekday, per-route) plus one merged histogram for the tolerance curve, and `feed_missing` from `agg_daily_trend`; no ClickHouse. |
| `useScopeCoverage(agencyId, from, to, enabled)` | `GET /api/{agency_id}/scope/coverage` (`api/routers/scope_summary.py: scope_coverage`) | `pipeline/reports/feed_coverage.py: compute_scope_coverage()` — the distinct `agg_daily_trend` dates in the period, split against its calendar days and `last_closed_jst_day()`; no ClickHouse. |
| `useReports(agencyId)` | `GET /api/{agency_id}/reports` (`api/routers/reports.py: list_reports`) | Static metadata only — the fixed `_REPORT_TYPES` tuple, no DB read. |
| `useReport(agencyId, reportType, ctx, options)` | `GET /api/{agency_id}/reports/{report_type}` (`api/routers/reports.py: get_report`) | Computed live per request from `pipeline/reports/rankings.py`'s `compute_ranking` / `compute_on_time` / `compute_worst_5min` / `compute_trend_series` / `compute_compare_ranking` / `compute_hourly_heatmap` — each follows the repo-wide pattern of a precomputed-`agg_*` fast path with a live ClickHouse fallback for a `time_band`-narrowed request (`compute_hourly_heatmap` also under a `routes` filter, since `agg_hour_daily` pools every route) (see `AGENTS.md` and the `ask-tab.md` doc's "ranking family" note — these are the same functions the Ask tab's `top_n`/`on_time`/`trend`/`cmp_service` tools call). `route_table` reads `pipeline/reports/route_table.py`'s `compute_route_table` the same way: the exact scalar columns of `agg_route_daily_dist` by default, the same exact columns for a requested on-time window they answer (`pipeline/histogram.py: exact_window`: a late tolerance of 60 s or 300 s with no early tolerance or one on a whole minute up to 300 s, the `standard_m1_p5` window among them), its merged histogram for any other window, and a live ClickHouse scan under a `time_band` or for a tolerance in the histogram's open end buckets (early over 300 s, late 1800 s or more), which the definition then names as `live`. It takes `sort`/`order` (a 400 on any other report but `on_time`'s `order`) and `include_sparse`, and returns `rows_total` and `reliable_min_samples`. `route_table` and `on_time` also return `reference`, each listed route's own trailing 90 days (`compute_route_references`; see The Routes table ▸ Trailing reference). `dwell_run` instead reads `pipeline/reports/dwell_run.py`'s `compute_dwell_run_decomposition` from `agg_route_daily_dwell_run` — no live fallback (a time-band filter gets an explicit `time_band_supported: false` instead). `council_summary` (`pipeline/reports/council.py: compute_council_summary`) pools the on-time rate over the scope's filter into one row beside the whole agency's service-delivered rate for the dates, footnoted from `pipeline/reports/definition.py`'s `DefinitionMeta` via `format_definition_footnotes`, and returns `covered_days`/`window_days` (the days a timetable plans), `delivered_missing` (why a missing rate is missing) and `comparability` (whether the agencies board would rank the agency over the same dates; see `docs/features/reports-tab.md` and `docs/features/network-tab.md`'s Comparability gate) beside it. `delay_certificate` (same module's `compute_delay_certificate`) always live-scans ClickHouse for individual over-threshold departures — no `agg_*` fast path exists at that granularity. Each row ends with the name of the earliest stop the feed recorded for the trip and whether the loaded timetable starts the trip there, both null when the timetable does not name it; the CSV writes them as 「記録した停留所」 and 「始発の停留所」 (はい/いいえ). Every per-route report is one row per route over all of its observations, never split by the observations' raw `service_type` (a feed's own `service_id`). In the tuple rows of `ranking`/`ranking_best`/`on_time`/`worst_5min`/`route_delay`, the second element names the active service filter, null without one. `route_delay` is `compute_ranking` over every route, floored at `MIN_GROUP_SAMPLES` rather than `RANKING_MIN_SAMPLES` because a timetable split thins each route's sample, and follows the `dow` and `service` filters like the other lists (`service=土日祝` takes the agency's weekend and holiday dates from `api.range.resolve_service_dates`, so a public holiday on a weekday is a 土日祝 day). `compare_ranking` splits days the same way, so each of its two sides matches `route_delay` on that timetable, and it and `hourly_heatmap` carry no service slot. `ranking`/`ranking_best` leave out routes observed fewer than `RANKING_MIN_SAMPLES` times unless `include_sparse=1` and return `rows_total` and `reliable_min_samples`, so the screen can say how many rows qualified and badge the thin ones. The route lists (`route_table`, `ranking`, `ranking_best`, `on_time`, `worst_5min`, `compare_ranking`, `route_delay`) leave out retired route codes (`pipeline/route_catalog.py: retired_route_codes`) unless `include_retired=1` (the screen's `retired=1`), and routes whose every observation reads exactly 0 seconds of delay, a feed echoing the timetable rather than reporting delay (`zero_delay_route_codes`, judged over at least `ZERO_DELAY_DAYS` through the agency's last day in the window and at least `ZERO_DELAY_MIN_SAMPLES` observations), unless `include_zero_delay=1` (the screen's `zero_delay=1`). A code that is both counts as retired. Every combination lists the same other routes, and `retired_rows`/`zero_delay_rows` say how many of each rank among them (`pipeline/route_catalog.py: route_list`); `route_table` counts them over every route it ranks (`left_out_counts`). Kept ones come on top of `limit`. `on_time` rates every route and returns `rows_total` counted the same way, so a caller can reach every route; it lists the lowest on-time rate first unless `order=best` (a 400 on any report but this and `route_table`), and each row's 7th element, `margin_pp`, is the rate's 95% Wilson half-width in points, rounded up to 0.1, which the 「誤差大」 badge and the CSV's `誤差(±ポイント)` column show. `compare_ranking` returns `rows_total` too, so the compare bars can say when the API's longest list still stops short of every compared route, and `compare_summary`, the answer over every route the list keeps whatever `limit` shows (`summarize_compare`), null for a CSV or when the list keeps no route. `delay_certificate` returns `rows_total` as well, counted in the same scan, and its summary text and CSV footnotes say when `limit` left only the earliest trips listed. `?format=csv` streams the same rows as a UTF-8-BOM CSV via `_csv_response`. |
| `useDelayRecordTrips(agencyId, date, route)` / `useDelayRecordStops(agencyId, date, route, trip)` (both drive `DelayCertificateLookup`) | `GET /api/{agency_id}/delay_record/trips` / `GET /api/{agency_id}/delay_record/stops` (`api/routers/reports.py: get_delay_record_trips` / `get_delay_record_stops`) | `pipeline/reports/delay_record.py`'s `compute_record_trips` / `compute_record_stops`: a live ClickHouse scan of one day, route (and trip) over the shared dedup, named from the loaded timetable only when it runs the trip that day. See `docs/features/reports-tab.md`. |
| `useForecastOverview(agencyId)` / `useForecastHeatmap(agencyId, route)` (both drive `RouteForecastSection`) | `GET /api/{agency_id}/forecast/overview` / `GET /api/{agency_id}/forecast/heatmap?route=...` (`api/routers/reports.py`) | Both re-pool `agg_route_hour_dow` on read (a seasonal-naive baseline, explicitly **not** a prediction — both responses carry a `disclaimer` string). With the `ml_forecast` flag on (off by default), fresh `agg_route_forecast_ml` rows replace the matching cells, marked `source: "ml"`, and the disclaimer then says some cells are a forecast model's estimate. An ML value is the model's point forecast, not an average, so `forecast/overview`'s `worst` carries its band's `source` too, and the section words an ML-sourced worst window as an expected delay and names the route figure in its detail "expected" rather than an average. A heatmap ML cell also carries its `q10`/`q90` (null on a past-average cell), the 10th-90th percentile range the section words as 「10回中8回は…の範囲」 on that cell and on the route headline's latest hour, never on a band, since bounds averaged over hours or routes are not an 80% range; a range whose point falls outside it is not shown. Bands pool every hour, and on the agency grid every route-hour, by its past observations, with the forecast's figure where there is one and the past average otherwise (`summarize_agency_overview` server-side, `collapseToBands` for a route); `_fetch_ml_cells` joins each forecast row's own route-hour history for that weight. The route headline names the latest hour first, then the latest band with its hours. Where any cell is the model's, a cell or band showing a past average instead is ringed and named so in its label and the legend. `forecast/overview`'s route list additionally joins the last 7 analyzed days from `agg_route_daily` for each route's sparkline (best-effort — a failure there degrades to no sparklines rather than a 500). Both responses name their dates: `forecast_days` lists the service date each ML weekday row forecasts, and `history_from`/`history_to` bound the analyzed days the past averages pool. `agg_route_hour_dow` keeps no date, so the overview reads them from `agg_hour_daily`, which keeps the same rows (those with a scheduled time), and the heatmap from its route's `agg_route_daily` days, an outer bound. The overview's `recent_from`/`recent_to` are the sparklines' window over `agg_route_daily`, read by the sparkline query itself, so they are null whenever the sparklines are. Like the sparklines, a failed span read degrades to null dates rather than a 500, and the heatmap skips its route span for a route with no pooled rows. The section states those dates above the grid, dates each forecast row, and sets the route list apart under its own past-observations heading. Its grids, bars and route bars shade by the shared delay steps (`delayRampVar`, labelled by `DelayScaleLegend`), which are anchored on minutes, so a delay keeps its colour whatever else the view holds and matches the Time page's other grids. |

## Key files

**Frontend**

| File | Role |
|---|---|
| `frontend/src/tabs/AnalysisTab.tsx` | Analysis tab shell: report-type selection, `TrendBlock` composition |
| `frontend/src/components/analysis/WhyAnalyses.tsx` | Why's analyses: `DwellRunBlock`, the rain and long-gap panels, and the not-shown list |
| `frontend/src/tabs/RouteTableScreen.tsx` | The Routes screen's one sortable table (`route_table`) |
| `frontend/src/components/analysis/RouteReference.tsx`, `routeReferenceText.ts` | Each route's trailing reference: the table's legend and chips, and the route page's notes |
| `frontend/src/components/ReportTable.tsx` | Generic report-row table renderer |
| `frontend/src/components/analysis/RouteDelayGroups.tsx`, `routeDelayGrouping.ts` | `route_delay` report body: the route delay list folded into four delay bands, the slowest open, ranked as one list |
| `frontend/src/components/charts/DailyChart.tsx` | Trend report's daily line chart |
| `frontend/src/components/charts/HourlyHeatmap.tsx` | Trend report's hourly heatmap |
| `frontend/src/components/charts/DowBandGrid.tsx` | `BandGrid`/`Legend` — dow x time-band grid used by `RouteForecastSection` |
| `frontend/src/components/charts/HeatSurface.tsx`, `heatSurfaceModel.ts` | The trend report's dow x hour surface: the two profiles, the faint low-confidence cells, and the generated row/column dim rules |
| `frontend/src/components/analysis/TrendAnswerHeading.tsx`, `frontend/src/components/charts/trendAnswer.ts` | The trend report's answer heading (the latest weekday and time band, its average and basis) and the basis note under the surface |
| `frontend/src/components/analysis/CompareAnswer.tsx` | The `compare_ranking` answer heading (the later day type over every compared route, both means and their basis) and the route split above the list |
| `frontend/src/components/charts/CompareBars.tsx`, `compareBarMath.ts` | `compare_ranking` report body: gap-ranked dumbbells on one axis, the top 10 with the rest folded, and a gap figure per row |
| `frontend/src/components/charts/delayAxis.ts` | The stepped delay axis (6/12/18/24 min) the compare bars and the Network screen's agency bars each pick from their own figures |
| `frontend/src/components/RouteForecastSection.tsx` | `route_forecast` report body (agency-wide + per-route views) |
| `frontend/src/components/InsightHint.tsx` | `?` hint popover explaining each report type |
| `frontend/src/routes/destinations.ts` | The per-screen report-type lists, `reportHref` (the report-type → screen map every report link goes through), and the Routes table's sorts and `routeTableView` |
| `frontend/src/routes/legacyRedirects.tsx` | `analysis/<segment>`, `reports/:reportType` and `forecast` redirects to the screen hosting the report |
| `frontend/src/api/hooks.ts` | `useReports`, `useReport`, `useForecastOverview`, `useForecastHeatmap`, `useDelayRecordTrips`, `useDelayRecordStops` |

**Backend**

| File | Role |
|---|---|
| `api/routers/reports.py` | `/reports` (list), `/reports/{report_type}` (compute + CSV), `/forecast/heatmap`, `/forecast/overview`, `/delay_record/trips`, `/delay_record/stops` |
| `pipeline/reports/rankings.py` | The seven report-tab `compute_*` functions |
| `pipeline/reports/route_table.py` | `compute_route_table`/`sort_route_table` — the Routes table, figure for figure as the per-figure reports compute it; `compute_route_references`/`route_references_for` — each route's trailing reference |
| `pipeline/reports/reference.py` | The trailing reference's window and withholding rules, shared by Pulse's headline and each route's reference |
| `pipeline/reports/dwell_run.py` | `compute_dwell_run_decomposition` — the `dwell_run` report's read side |
| `pipeline/reports/council.py` | `compute_council_summary`/`compute_delay_certificate` — the `council_summary`/`delay_certificate` reports' read side |
| `pipeline/reports/delay_record.py` | `compute_record_trips`/`compute_record_stops` — the passenger delay record's trips and per-stop readings |
| `pipeline/data_sources.py` | `source_of`/`credit_line` — the agency feed's open-data source and its plain-text credit, the CSV preamble's last row, read from `frontend/src/components/dataSources.json` and the `credits.*` locale keys |
| `pipeline/reports/definition.py` | `DefinitionMeta`/`resolve_definition_meta`/`format_definition_csv_line`/`format_definition_footnotes` — the shared on-time/late definition metadata every report/comparison view surfaces |
| `pipeline/dwell_run.py` | Pure dwell/running-time math (schedule + `arr_delay`/`dep_delay` → actual timestamps → dwell/running seconds) shared by the analyze-time builder and the read side |
| `pipeline/histogram.py` | Fixed-width histogram bucketing/percentile math, accepting custom `(lo, hi, width)` bounds so `pipeline/dwell_run.py` can reuse it with its own bucket scale |
| `pipeline/reports/forecast.py` | `summarize_agency_overview`, `summarize_expected_delay_heatmap`, `hourly_cells_to_dow_band` — shape the forecast endpoints' payloads |
| `pipeline/analyze.py` | Builds every `agg_*` table the fast paths and forecast endpoints read except `agg_route_forecast_ml` (loaded by `pipeline/ml_forecast_ingest.py`), including `agg_route_daily_dwell_run` (`static_join` agencies with a static schedule loaded only) |

## How to verify manually

**Automated tests:**

- Backend: `tests/api/test_reports.py`, `tests/api/test_forecast_heatmap.py`,
  `tests/api/test_forecast_overview_endpoint.py`,
  `tests/unit/test_forecast_heatmap.py`, `tests/unit/test_forecast_overview.py`,
  `tests/unit/test_reports_rounding.py`, `tests/unit/test_dwell_run.py`
  (pure dwell/running-time math), `tests/pipeline/test_analyze.py`'s
  `agg_route_daily_dwell_run` cases, `tests/unit/test_definition_meta.py`
  (definition-metadata resolution/rendering, both the CSV line and the
  locale-aware report-template footnotes), `tests/unit/test_council_report.py`
  (pure scheduled → actual clock-time arithmetic).
- Frontend: `frontend/src/components/ReportTable.test.tsx`,
  `frontend/src/components/charts/DowBandGrid.test.tsx`,
  `frontend/src/components/charts/HeatSurface.test.tsx`,
  `frontend/src/components/charts/heatSurfaceModel.test.ts`,
  `frontend/src/components/analysis/CompareAnswer.test.tsx`,
  `frontend/src/components/charts/CompareBars.test.tsx`,
  `frontend/src/components/charts/compareBarMath.test.ts`,
  `frontend/src/components/RouteForecastSection.test.tsx`,
  `frontend/src/tabs/destinationTabs.test.tsx` and
  `frontend/src/tabs/RoutesIndex.test.tsx` (which screen hosts which
  report types, and `sort`), `frontend/src/routes/destinations.test.ts`
  (every report type has exactly one home).

**Manual click-through** (`make serve` + `make frontend-dev`):

1. `make bootstrap && make serve` (+ `make frontend-dev`). Load data first:
   `make fetch-ingest` (or `make load_static` before `poetry run python gtfs_pipeline.py ingest_live`), then
   `make analyze` for the agency - otherwise every report shows the
   no-data empty state.
2. Click "Time" in the rail -> URL `/agencies/:agencyId/time`; expect its
   first report (`trend`) to be selected.
3. Click each report-type button in the report row on Time. Expect the
   URL's `report` param to update and the body to show either a table (with a working CSV download
   link) or, for `trend`, a heading naming the latest weekday and time band
  (or the report name when there is none) over the day x hour surface, the
  period and definitions note, the daily chart and the hourly heatmap.
   Open Why and "Compare" (by periods) - expect one full-width
   report with no list, and the same report whatever `?report=` holds.
   Open `/agencies/:agencyId/routes?report=on_time` - expect the Routes table
   sorted by on-time rate, lowest first; pick another sort and expect `sort`
   to replace `report` in the URL.
4. On Time, click "Route forecast" - expect the agency-wide grid/route list; select
   a route in the section's route picker - expect the view to switch to the
   per-route detail (band-collapsed grid, worst-window sentence).
5. Change the scope bar's period / days / time - expect the
   selected report to refetch with new numbers.

## i18n

- Frontend strings live under the `reports.*` namespace in
  `frontend/src/i18n/locales/{ja,en}.json` (key parity CI-linted via
  `npm run lint:i18n`), plus `forecast.*` (dow labels shared with
  `RouteForecastSection`) and `time_bands.*` (each band's name and hours). The host screens' rail labels are `nav.routes`,
  `nav.time`, `nav.why` and `nav.compare`.
- Server-side CSV column headers are hardcoded Japanese in
  `api/routers/reports.py`'s `_REPORT_CSV_COLUMNS` (operator-facing
  downloads, not routed through `_LOCALES` - update this table directly if a
  report's column set changes).
- Every JSON report response and CSV export carries a `definition` block
  (`pipeline/reports/definition.py`) stating the on-time/late tolerance,
  measurement point, dedup rule, and exclusion threshold that produced the
  numbers — resolved from the same tolerance params `get_report` validates,
  never hardcoded, so a custom-tolerance export can't silently read back as
  the default. Its `preset` names the window, `standard_m1_p5` for a request
  that names none. In the CSV it's a one-cell preamble row before
  the column header; in the UI, `DefinitionMetaBlock` renders it from the
  API response's `definition` field.
- The block also names the method version (`method_version`, see
  `DELAY_ANALYSIS.md`'s "Method versions"), its `source`, and `built_at`,
  the newest time analyze rewrote any of the agency's aggregates
  (`agg_table_state`; a run that rebuilds nothing leaves it). `source` is `live` when the rows come from a live scan
  (`pipeline/reports/rankings.py: report_reads_aggregates`: a time band, the
  trend heatmap under a route filter, the delay record), and then `built_at`
  is null and the stamp says 対象外（ライブ集計）; an aggregate view with no
  build recorded says 不明. The CSV preamble, the council report's footnotes
  and the delay record's summary each carry that stamp. `stamp_build` reads
  it before the rows, and forgets the compute caches when analyze has
  recorded a newer build, so cached rows never sit under a later build's
  date.
- `method_version` covers the dates analyze may still rebuild. Beside
  aggregates, `pre_floor_methods` lists the request's dates before each
  agency's retention floor, with the method the drop that froze them
  recorded, or null when it recorded none. The CSV preamble, the footnotes
  and `DefinitionMetaBlock` add a line for them (保存期間を過ぎた日の算出方法)
  only when that method is not the current one, or was not recorded, naming
  each agency on a stamp whose scope lists several. `docs/ops-monitoring-deploy.md`,
  "The retention floor and the `updates` prune", covers the floor.
- The stamp also says what the figures are made from and which timetables
  were in force. `value_basis` is `feed_prediction`: every figure is computed
  from the delays the operator's feed last predicted for each stop, never from
  an observed passage (値の根拠).
  `prediction_validations` gives each agency of the scope its newest
  validation of those predictions recorded in `prediction_validations`
  ([prediction-validation.md](prediction-validation.md)): the service dates
  and on-time window it covered, and how many points the on-time rate from the
  predictions stood above or below the one from the observed passages
  (予測値の検証). It is the newest whatever the request's dates, a live scan
  reads it too, and it is null when none is recorded. The CSV preamble and
  the footnotes print it right after the value basis, `DefinitionMetaBlock`
  after the paragraph that opens with it; each rounds the offset once and
  prints nothing when it is null.
  `timetable_versions` lists, per agency, each timetable in force on a day, or
  for a day no recorded timetable covers, the one most of its observations
  were ingested against (`agg_schedule_revision_daily`), and how
  many of the request's days it covers, then the days with none recorded (時刻表).
  These are days not yet analyzed, or days from an ingest that stamps no
  version. A version is named by its loaded zip's name, with the fetch day
  that `gtfs_static_YYYYMMDD` carries, and by `content_hash`, the first eight
  hex digits of the content the timetable archive maps the name to
  (`static_version_map`), so two names with one hash carried the same
  timetable and a name refetched with other content shows the other one
  (内容ハッシュ). It is read from the map's Postgres mirror
  (`static_version_contents`, written right after each map row by
  `pipeline/static_archive.py`), in one primary-key probe per name, never from
  ClickHouse. A name the archive does not map carries none, as does any name
  on a database not yet migrated to the mirror. Beside aggregates, a name
  carries its hash only when the agency's archive-joined aggregates were last
  rebuilt after the name was mapped to that content (`agg_table_state.built_at`
  against the mirror's `archived_at`, both to the millisecond). A remap clears
  those tables' states, so until analyze rebuilds them the stamp beside their
  older figures carries none. A live scan carries the content the join that
  filed its rows maps each name to (`pipeline/live_filing.py: schedule_join`,
  read once per request in `api/routers/reports.py: _scanned_schedule`),
  never the mirror's: a remap made in another process reaches both its rows
  and its stamp once that cached join expires. An agency whose ingest stamps
  no version has no such join, and its live stamp carries none. A live scan names its timetables too,
  and files every observation as analyze does, under the timetable in force on
  its service date (`pipeline/live_filing.py`), so its figures and the
  aggregates agree. A day analyze refiled is read from the rows it wrote
  filed (`pipeline/refiled.py`) while that day's filing holds. Where a load or
  a span has moved the version in force since analyze last ran, the live scan
  already files those days under the new one, joining the archive until
  analyze writes them again, and its stamp names that one rather than the one
  analyze recorded.
  The names come from one indexed read per request
  (`pipeline/reports/schedule_revision.py: read_schedule_days`), and they render
  in the same four places as the method stamp. The trend chart's
  `timetable_version` annotations read the same stored per-day versions
  through their own request, without the live filing, so after a load or a span
  has moved a version they can differ from a live-scan stamp until analyze
  reruns ([annotations.md](annotations.md)).
- The stamp then says where each day's observations came from (観測データ).
  `source_mix` lists, per agency, how many of the request's days most of their
  observations came from the collector's archive (`archive_days`: every poll
  it made that day), from the live path (`live_days`: only what the app
  received in real time), or from neither (`none_days`: no observations, a day
  not analyzed yet, or one analyzed before sources were counted). The three add
  up to the range, and a tie reads live. It counts days rather than
  observations because a live day holds far fewer observations than an archive
  day, so an observation share would read as almost all archive. analyze
  counts each day's rows by source into `agg_feed_health.archive_rows`/
  `live_rows` (`pipeline.clickhouse.LIVE_SOURCED` tells them apart), and
  `stamp_build` reads them in one indexed read over the range, for a live scan
  too. They render in the same four places, with one clause saying what the
  two sources are. On a database not yet migrated to those columns,
  `source_mix` is null and the line is left out rather than failing the
  report.
- The stamp ends with the period's feed quality for the whole agency
  (フィード品質), whatever filter narrows the figures beside it. `feed_quality`
  holds, per agency, the agencies board's observation coverage
  (`coverage_pct`, `observed_trips` of `coverage_planned_trips`) and clamp share
  (`clamp_pct`), by the comparability gate's own rules, so a report, the
  board and the feed-quality scorecard's month agree over the same days: all
  three end coverage at the newest day any listed agency observed and count
  the clamp share over the whole period. Beside each are the gate's flags
  (`coverage_low`, `clamp_high`) and the thresholds they were judged against.
  - **Missing figures.** A figure that cannot be computed is null beside its
    reason (`coverage_missing`: `no_data`, `unmatched`, `no_plan`,
    `no_plan_observed`, `unreadable`; `clamp_missing`: `no_data`), never 0.
    `no_data` means the aggregates hold no observation in the period, which a
    live scan beside them can still list before analyze reaches its days.
  - **Wording.** A flagged figure is worded as the board words its unranked
    reason.
  - **Reads.** `stamp_build` reads one agency's figures through
    `pipeline/reports/network.py: compute_agency_feed_quality`: a probe per
    listed agency for its newest observed day, the board's service-delivered
    read for the plan, and `agg_feed_health`. The result is cached as the
    compute functions are. Beside aggregates it is read after the build check,
    so a rebuild clears it first; a live scan states the figures too, from that
    cache, which can trail a rebuild by up to its TTL.
  - **The council report** states the figures its verdict judges, from the
    board's cached row, without reading its own (`stamp_build`'s
    `read_feed_quality=False`), and then leaves out its own quality note. Only
    without a verdict does it read them the board's way itself.
  - **Old definitions.** One saved before the stamp carried the figures has no
    `feed_quality`, and renders without the line. If the read fails, the
    figures are left out; if only the plan read fails, coverage reads
    `unreadable`.
- Above the credit, a report CSV's preamble lists the period's annotations
  (`docs/features/annotations.md`, In a report CSV).
- Every CSV export's preamble ends, right before the column header, with a
  one-cell credit for the open data behind the figures:
  `pipeline/data_sources.py`'s `credit_line` for the agency's `feed_url`, so
  an Aomori City Bus file carries the CC BY credit with its modification
  note and a Hiroshima operator's the Hiroshima Bus Association's CC0
  courtesy credit, never both. Each linked name is followed by its URL,
  since a CSV cell keeps no link. Unlike the Japanese-only rows above it,
  the credit is in the UI's language. A plain download link sends the
  browser's `Accept-Language`, which need not be the UI's, so `CsvLink`
  and `ExportMenu`'s `fileLinks` (the Routes table's files) add `lang`
  (`ja`/`en`, from `contentLocale`) to every report CSV link.
  `get_report` writes the credit in `lang`, else in `Accept-Language`;
  `lang` changes no other row and is a 400 without `format=csv`. A feed no
  source covers adds no row. The source list and the wording are read from
  the frontend's `dataSources.json` and `credits.*` locale keys, not copied
  (see `docs/features/reports-tab.md`).
