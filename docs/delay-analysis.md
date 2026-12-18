# How delay analysis works

English | [日本語](delay-analysis.ja.md)

The developer's map from the methodology to the code: where each rule lives, and what the
code adds that a reader never sees. The methodology ([en](methodology.en.md),
[ja](methodology.md)) defines every figure, so this file links there instead of restating
it. [Architecture](architecture.md) covers the data path and its design decisions.

## The raw data

Each poll of an agency's realtime feed (GTFS-RT), from the Oracle collector or the in-repo
poller, goes into `updates_live` through `pipeline/collector_push.py`, and each closed day
is promoted into `updates`. One row is one poll's report on one trip at one stop: usually
"N seconds late", otherwise a cancellation or a skipped stop.

`dep_delay` is the delay the feed predicted for the stop's departure as of that poll, not a
departure anyone saw ([value basis](methodology.en.md#value-basis-and-validation-status)).
The feed gives us the delay; we don't compute it.

## The processing (`pipeline/analyze.py`)

Each rule is stated in the methodology's [Processing](methodology.en.md#processing).

1. **clamp**: a reading more than 120 minutes early or late is dropped before dedup
   (`MAX_PLAUSIBLE_DELAY_SEC` in `pipeline/db.py`).
2. **dedup**: only the latest reading per trip, stop and service day is kept. The rules are
   the methodology's [Deduplication and withdrawal](methodology.en.md#deduplication-and-withdrawal),
   [Service day and time](methodology.en.md#service-day-and-time) and
   [Reports received after the departure](methodology.en.md#reports-received-after-the-departure).
   What the code adds:
   - **A cancellation listing no stop.** Ingest stores it as a cancellation of each stop
     whose scheduled departure is still to come when it arrives. A trip with no such stop
     gets one trip-level row instead: it counts as not run and is not a stop. Days ingested
     before method `2026.11.6` hold only that row until they are ingested again.
   - **Its route.** Each stop's cancellation takes the route the cancellation names, or the
     timetable's, so it replaces a prediction filed under the same route. If the feed names
     different routes on the two, the prediction keeps counting.
   - **Counts of readings.** Feed-health rows, the implausible share and message age count
     every reading, however late, on its capture's service day.
   - **The `aomori_regex` feed** stores no `scheduled_sec`, and its `scheduled_time` is the
     trip's first departure, so its readings are never ignored for coming late.
3. **aggregate**: averages and percentiles are precomputed into `agg_*` tables. The
   docstring of `pipeline/analyze.py` lists them. The headway tables:
   - `agg_route_headway`: a route's scheduled headway median under the loaded timetable's
     dominant service, and its high-frequency class;
   - `agg_route_headway_daily`: per route and day, the actual headway median, the gaps
     longer than 1.75 times the day's scheduled median, and that day's own scheduled median,
     high-frequency test and scheduled gap sums.

   A median is the middle gap, or the mean of the two middle gaps for an even count
   (`PERCENTILE_CONT(0.5)` scheduled, `statistics.median` actual). The rules are the
   methodology's "Headway metrics", under [Main metrics](methodology.en.md#main-metrics).
   In code:
   - A day's scheduled gaps come from `pipeline/scheduled_headways.py`, over the services
     its archived calendar runs that day. A terminus is found by `stop_sequence`, so a stop
     that ends one trip and lies mid-route on another keeps the other's departures.
   - `pipeline.headways.is_high_frequency` is the one classifier. Both engines' SQL yields
     only its inputs; the thresholds live in Python.
   - A day's scheduled gap sum and sum of squares give the scheduled mean wait, so days pool
     across timetables.
   - A day whose timetable, calendar or schedule the archive lacks is left out of headway
     quality and counted. `scripts/backfill_timetable_archive.py --calendars` archives a
     calendar later.
   - Whether an agency has any high-frequency route uses the class each timetable keeps
     (`route_headway_by_content.is_high_frequency` in `pipeline/static_headways.py`). A
     timetable recorded before `2026.12.1` keeps none until
     `scripts/backfill_timetable_archive.py --headways` records it again from its zip.

## Method versions

Every report, CSV export and council document names the method version its figures were
made with ([Definition stamp](methodology.en.md#definition-stamp)). Aggregate-backed figures
also name the day those last changed; a live scan names no build day.

The version covers every `agg_*` table's logic version and the plausibility clamp, so a
change to any of them is a new version:

- `METHOD_VERSIONS` in `pipeline/agg_registry.py` records what each version set, tables
  included;
- `tests/unit/method_versions.json` pins each released one;
- `tests/unit/test_method_version.py` keeps the registry and the table below, in both
  languages, in step.

What a rebuild does to earlier exports is the methodology's
[Rebuild record](methodology.en.md#rebuild-record), written by `pipeline/rebuild_headline.py`.

**The timetable hash** on the stamp is the first eight hex digits of the content hash that
`static_version_map` gives the version name, read from the Postgres mirror
`static_version_contents`. A live scan shows the content of the join that filed its rows,
which can lag a remap made in another process while that join stays cached.

**Completeness and the clamp share** are stated for the whole agency over the period,
whatever filter narrows the figures beside them, by the comparability gate's rules
(`pipeline/reports/comparability.py`), so the board, a footnote and the scorecard agree.
Completeness is the board's coverage (`compute_agency_feed_quality` in
`pipeline/reports/network.py`); the clamp share comes from `agg_feed_health`. The gate flags
coverage under 70% (`MIN_COVERAGE_PCT`) or implausible readings over 5% (`MAX_CLAMP_PCT`),
each compared as printed to a tenth. A figure it cannot compute is empty beside a reason
(`no_data`, `unmatched`, `no_plan`, `no_plan_observed`, `unreadable`), never 0. Both read
Postgres aggregates, never ClickHouse, and are cached for five minutes, so a live stamp can
trail a rebuild by that long. A council report takes the figures its verdict judges from the
board's cached row, and states its clamp share only there. Stating them is not a method
version.

| Version | What changed |
|---|---|
| `2026.11.0` | Baseline: latest reading per trip, stop and service day; readings over 120 minutes off dropped; rows join the timetable each reading's feed version archived. |
| `2026.11.1` | A departure scheduled at 24:00 or later counts under hour 24, 25, … and in the time band of its clock time. |
| `2026.11.2` | Feed-health rows count observations by ingest source. |
| `2026.11.3` | A reading joins the timetable in force on its service day, not the one loaded on arrival. |
| `2026.11.4` | The feed's last report on a stop decides whether it departed: a later CANCELED or SKIPPED removes the departure, a later prediction restores it. A trip is not run when its last status is CANCELED or every reported stop was last SKIPPED. |
| `2026.11.5` | The monthly feed-quality scorecard. |
| `2026.11.6` | A cancellation listing no stop is stored per stop still to come. |
| `2026.11.7` | Trips not run are counted per route, giving each route a service-delivered rate. |
| `2026.11.8` | The scorecard's message age counts archived polls, with the capture instant read from the file name. |
| `2026.11.9` | A scheduled headway median over an even count of gaps is the mean of the two middle gaps, not the lower. A timetable replaced earlier keeps the old median until `scripts/backfill_timetable_archive.py --headways --apply` and analyze. |
| `2026.11.10` | Headway quality judges each day's high-frequency test and scheduled wait by the timetable in force that day, which keeps the sum and sum of squares of its gaps. A day without them is left out and counted; the same backfill restores them. |
| `2026.11.11` | The scorecard counts a month as the agencies board counts a range (see "Feed-quality scorecard"). |
| `2026.11.12` | The scorecard counts polls more than 65 s old when captured. |
| `2026.11.13` | A stop event is filed under its trip's service day, so a departure near 04:00 counts once. A reading moves to the adjacent day only when the stop's scheduled departure there is within four hours of the capture. |
| `2026.11.14` | A reading captured more than 130 minutes after its stop's scheduled departure is ignored, as is a stop-less cancellation that late. A stop with no stored scheduled departure keeps every reading. |
| `2026.11.15` | Departure counts per route, service day and time band. |
| `2026.11.16` | The scorecard states the GTFS-RT validator's counts. |
| `2026.11.17` | The scorecard states poll success and outage minutes inside planned service. |
| `2026.11.18` | Running time per timetable segment, counted only when the feed reported the segment's first stop. |
| `2026.11.19` | Planned departures per stop and hour for each timetable version. |
| `2026.11.20` | Bunched gaps (under a quarter of the day's scheduled headway) and gaps judged. A day not judged stays empty, never zero. |
| `2026.11.21` | Observed departures per stop, day and hour, with delay sum and on-time, late and early counts. |
| `2026.11.22` | Observed departures per stop and service day with scheduled times and delays. |
| `2026.12.0` | A day's scheduled headways come from every trip of every service the day's calendar runs, leaving out each trip's last stop. A day whose calendar is not archived is not judged. |
| `2026.12.1` | A route is high-frequency on a day when scheduled gaps of 12 minutes or less cover half or more of its gap time and the median over its stops of the longest run of service-day hours with five departures or more is three hours or more. A route is classed as a whole. |
| `2026.12.2` | Departures per route, stop, day and band also carry on-time (within 1 minute late), late (over 5) and early (over 1) counts. |
| `2026.12.3` | Each counted departure is also kept with its trip and call, in ClickHouse only. |

Unless a row says otherwise, a version changes no existing delay or on-time figure.

## What counts as on time

The windows, the default `standard_m1_p5` preset and the legacy one, are the methodology's
[On-time definition](methodology.en.md#on-time-definition). In code:

- **One default.** `DEFAULT_PRESET` in `pipeline/reports/rankings.py` names it;
  `frontend/src/api/onTimeDefault.json` mirrors it and `tests/unit/test_on_time_default.py`
  keeps the two in step. Every on-time figure uses it unless the request names another.
- **Another window.** `preset=legacy_60s`, or `early=any&late=60`, asks for the legacy one
  (on screen 「早発も定時に含める」). A request may name its own `late` and `early` in
  seconds; an omitted one is the default's (300, 60). A window equal to a
  preset takes its name, else `custom`.
- **Exact or estimated.** Both presets, and any window with a late tolerance of 1 or 5
  minutes and a whole-minute early tolerance up to 5, are read exactly from analyze's
  columns (`on_time_count`, `late5_count`, the delay histogram's leading buckets). Any other
  window is estimated from the histogram, within one minute. A late tolerance of 30 minutes
  or more, an early tolerance over 5 minutes, or a time-band filter is scanned live.
- **The early-departure rate** counts departures more than 1 minute early under either
  preset. The count more than 5 minutes late ignores the preset.
- **Ask's on-time ranking** uses the default unless the question names how late counts
  (「5分以内の定時率」); then every early departure counts as on time.

A preset is not a method version; a figure is identified by both.
The CSV preamble has `プリセット=` and `算出方法=`.

## Feed-quality scorecard

Each analyze run keeps `feed_quality_monthly`: one row per agency and calendar month of
service date (`pipeline/feed_quality.py`). The methodology defers here for these figures'
full definitions.

A month's window runs from the 1st through its last day, or the last closed service day for
the month in progress, and never past the newest day any listed agency's aggregates reach.
It is counted the way the agencies board counts a range:

- **Against the plan, through the coverage day.** Trips and stop events reported count
  planned days only through the newest day of the window any listed agency has observations
  for (`through_date`; `coverage_through` in `pipeline/reports/network.py`), because a later
  day is a lag or outage every feed shares. A window no agency observed counts through its
  end.
- **Everything else, over the whole window**, including `covered_days`.

A month is rebuilt when a day of its window, its window or coverage day, a validator summary
of its window, or the other agencies' rows its outage split was read against has moved.

| Figure | Definition |
|---|---|
| Trips reported (RT completeness) | Trips the feed reported a plausible departure for, of the trips planned, through `through_date`. It is the board's coverage, by the same rules and SQL. |
| Stop events | Stop events reported, of the stop times the planned trips call at, through `through_date`. One per trip, stop and service date. Reported means any poll carries a plausible departure or arrival delay, or reports the trip CANCELED or the stop SKIPPED. This is reporting coverage, not service delivered. Only planned days whose stop events are known count (`stop_plan_days`); `scripts/fill_planned_stop_events.py` fills an older day from the archived timetable where its calendar is archived and its trip count matches. |
| Message age | Per poll, capture instant minus FeedHeader timestamp: median and 95th percentile (`quantilesExactInclusive`, numpy's default rule), with the polls measured. A live poll's capture instant is its stored time; an archived poll's is read from its file name, `YYYYMMDD/TripUpdate_HHMMSS.pb`, the UTC time the collector (`oracle_cloud/v3/bin/rt-poller.sh`) began the fetch. Any other name shape gives no instant: the poll is left out and counted (`message_age_undated_polls`). A message generated during a slow fetch reads a small negative age, which stands. |
| Polls over 65 s | Polls whose message was more than 65 s old when captured (`message_age_stale_polls`) and their share to two decimals (`message_age_stale_pct`). 65 s is Cal-ITP's threshold and the validator's W008 (`STALE_MESSAGE_AGE_SEC`); exactly 65 s or a negative age does not count. Empty exactly when message age is. |
| Implausible readings | The board's clamp share, from `agg_feed_health`, over the whole window. A day whose every reading was implausible counts even after `through_date`. |
| Field coverage | For `stop_id`, `arr_delay`, the trip's and the stop's `schedule_relationship`, the share of stored stop_time_updates carrying it. The rows ingest writes for a stop-less cancellation are not updates the feed sent and count here neither way. They are told apart by shape alone (trip CANCELED, no delay, no stop status). |
| Poll success and outages | Defined in [the methodology's "Feed quality"](methodology.en.md#feed-quality) (`pipeline/poll_outages.py`). Service hours come from the timetable in force each day (`in_force_hours`). |
| GTFS-RT validator | MobilityData's validator runs daily on the VPS over one sampled hour (09:00–09:59 JST) of each agency's archived TripUpdates (`scripts/rt_validate_sample.py`); summaries are read from R2 into `rt_validation_daily` (`pipeline/rt_validation_ingest.py`). A month states days validated (`validator_ok_days`), days it could not run (`validator_failed_days`), polls validated (`validator_files_validated`) and per rule its severity, occurrences, polls and days fired (`validator_rules`). A day without a summary is not validated, never a day of zero findings. Recorded, not graded. |

A figure the feed or app cannot supply is empty beside a reason, never 0. Reported trips and
stop events need, in the gate's order: an analyzed observation (`no_data`), trip IDs matched
to the timetable (`coverage_unknown`) and a plan through `through_date` (`no_plan_observed`,
`no_plan`). Stop events also need a known stop plan (`no_stop_plan`), message age a poll
header with a known capture instant (`no_header`, `archive_stamped`), and field coverage an
ingest strategy that stores the fields (`feed_cannot_report`).

**Grade.** The admin drawer grades each month A to F from its stored figures alone
(`pipeline/feed_quality_grade.py`); the criteria and thresholds are the methodology's
"Feed quality" ([en](methodology.en.md#feed-quality), [ja](methodology.md#フィードの品質)).
In code:

- Implausible readings reuse `clamp_is_high` and field coverage reuses
  `assess_field_coverage`, so the grade, the gate and the probe cannot disagree.
- A failed criterion is named with its figure, and for field coverage each short field
  (`grade_failing_fields`). A month missing a figure a criterion needs has no grade and
  names that figure's reason (`not_recorded` for the 65 s share before analyze rebuilds it).
- Stop-event completeness and the message-age quantiles are shown but decide nothing.
- The grade is recomputed under current thresholds on every read, so it is not part of the
  method version. Only admins see it.

## Service delivered per route

A route's service-delivered rate is the agency's ratio on the route's own trips: planned
trips less those reported not run under it, of planned trips
(`pipeline/reports/service_delivered.py`).

- **Trips not run.** `agg_service_delivered_daily` counts them per date and route
  (`pipeline/agg_sql.py`), each trip-day once under the route its latest report naming one
  names, or under `''` where none does, so a day's routes sum to the agency's.
- **Planned trips.** Each day's capture (`pipeline/planned_trips.py`) saves the plan split by
  route, keyed by the code the static `route_id` maps to, and `''` for a trip naming none. A
  day not yet captured is split by the loaded timetable; one saved before the split keeps it
  unknown, because its timetable may be gone.
- **Which days count.** A route's figure is read only when every day the agency's rate
  counts is split.

A performance standard on `service_delivered_pct` is judged on this rate
(`pipeline/reports/performance_standard.py`); `vehicle_km_delivered_pct` uses it as a proxy
(`pipeline/reports/supply.py`). A route is judged only with at least `RANKING_MIN_SAMPLES`
(100) planned trips and as many observations: below that, a barely reported route has no trip
reported not run, and a feed reporting zero delay only echoes the timetable, so either
would read 100%.

## Serving

A report endpoint reads an `agg_*` table by default rather than scanning `updates`.

- A filter no aggregate can apply, such as a time band, falls back to a live ClickHouse scan
  of `updates`; the live and today views read `updates_live`.
- A few reads always scan `updates`: `/route-shape` and several Ask tools (see
  [Ask](features/ask-tab.md)).

## The "expected delay" endpoints

The route forecast's baseline is not a trained model. It looks up an average already
computed: a route's hour-17 Monday–Friday rows in `agg_route_hour_dow`, pooled by sample
count. This seasonal-naive baseline assumes the future resembles the past, so call it
"expected" or "typical" delay, not a prediction. Two endpoints serve it:

- `GET /api/{agency_id}/forecast/heatmap?route=…`: the day-of-week × hour grid for one
  route.
- `GET /api/{agency_id}/forecast/overview`: all routes pooled into a day × time-band grid,
  with the worst window and a delay-ranked route list.

Both report the sample-weighted mean (the exact pooled mean), never a percentile. A
**sample** is one run of a scheduled departure at one stop on one day.

With the `ml_forecast` flag on (off by default), both overlay the published ML forecast
from `agg_route_forecast_ml`; each cell carries `source: "ml"` or `source: "baseline"`
([ML forecast](features/ml-forecast.md)).

The response always carries a `disclaimer` saying what the figure is drawn from and that it
cannot see incidents or today's conditions; with ML cells, that some cells are a model's
estimate. **Any visualization of this number must show it.**
