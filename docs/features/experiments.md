# Pilot evaluations (実証運行)

English | [日本語](experiments.ja.md)

**Frozen.** The pilot evaluation stays in the code and keeps working, but nothing
new is built for it; [Audience and job](audience.md#frozen-features) says why.

An experiment is a pilot an admin names: a period, its treated routes, its
control routes, a pre-period length, an optional post-period and an optional
hub place. The experiment screen reads each member route before, during and
after the period, outside any agency's scope. The methodology's section
(実証運行の評価, [ja](../methodology.md#実証運行の評価),
[en](../methodology.en.md#pilot-evaluations)) is the definition readers see;
this page is how it is stored and served.

## Tables

`experiments (id, name, start_date, end_date, pre_days, post_days,
hub_place_id, active, created_at, updated_at)`, `experiment_routes
(experiment_id, agency_id, route_code, role)` and `experiment_hub_stops
(experiment_id, agency_id, stop_id)`, migration 0124.

- **Admin data.** Admins write them through `api/routers/admin_experiments.py`
  ([admin-control-room.md](admin-control-room.md#pilot-evaluations)); nothing
  rebuilds them, so the down migration is destructive.
- **A member is a route code.** It is the key every route aggregate is filed
  under, and carries no foreign key: a route the loaded timetable has retired
  keeps its history. A write checks only that each operator exists.
- **The hub is its stops.** As with corridor points, a write keeps every stop
  the hub place holds then, in the statement that checks the place exists, and
  the hub is read at those stops; the place's name is the one holding most of
  them now. A replacement naming the hub as last written keeps those stops:
  analyze refreshes the places and moves their ids routinely, so re-reading
  the old id would refuse the edit or keep another place's stops. A new or
  cleared hub reads the stops again, and so does `refresh_hub`, which the
  admin form sends whenever the hub is picked from the search: an explicit
  re-read rather than a union, since another place can inherit an id.
- **The period is at most 365 days** (`api.range.MAX_RANGE_DAYS`), the
  longest range any report reads; the pre- and post-periods at most 366 each.

## Reading

`pipeline.reports.experiments.compare` reads, per operator, each member
route's cells per period (`read_operator`), then every treated-control pair's
differences, then the hub's gap time (`read_hub`).

- **Cells.** On time (under the request's preset, which the exact columns
  answer, so nothing scans ClickHouse) and mean delay from
  `agg_route_daily_dist`, per day; planned trips and service delivered from
  `compute_service_delivered_by_route`, judged by `delivered_reading`. Each
  cell is gated by `comparability.assess` on the route's own trips and the
  operator's clamp share over the period, and shows its delay figures only when
  `places.figures_shown` passes and the feed reports more than zero delay.
- **Differences.** `difference` draws treated change minus control change
  from the pre-period, with a MOVER interval (`stats.combined_interval`).
  Feed-based figures (on time, mean delay, service delivered) are never drawn
  across operators (`cross_operator`); planned trips are. A sampled figure one
  of whose four cells has no interval (a mean over fewer than seven service
  days) is not drawn either (`no_interval`), rather than shown more certain
  than it is.
- **Gap time.** Each date's operators' versions in force
  (`stop_supply.in_force`) and day type map to one read of
  `agg_stop_supply_hourly` per version, folded across operators with
  `monitoring.fold`; `gap_seconds` sums stretches longer than the
  places-to-monitor list's shortest gap threshold. An unreadable operator, or
  one none of whose kept stops is in its version's archived stop times
  (`static_stop_times_archive`), makes the day unknown, and a period with an
  unknown day has no figure (`period_gap`). An operator whose kept stops are
  in its version but depart nothing, every trip ending there, adds no
  departure, as the places-to-monitor list counts such a stop.
- **Soft-deleted operators** are left out of the members and the hub, as
  every reader across operators leaves them out.
- **Stamp.** Each operator's figures carry their own `DefinitionMeta`, stamped
  over the periods read, with the same as footnote lines in the request's
  language.
- **Cache.** `compare_cached` keeps a comparison for five minutes, keyed on
  everything that moves it besides the request: the definition's
  `updated_at`, which every admin write moves; the live operators among its
  members and hub stops, which a soft delete or a restore changes; and the
  places' `built_at`, which every rebuild of the places moves, analyze's
  refresh included. Every analyze rebuild of the aggregates drops it whole.
  Outside it, a request reads only the definition's row and live operators
  (`freshness`). The stamps and footnotes are added per request, outside it,
  since they follow the language.

## API

Public reads (`api/routers/experiments.py`):

- `GET /api/experiments` lists the active experiments, newest period first.
- `GET /api/experiments/{id}?preset=&from_hour=&to_hour=` reads one active
  experiment's comparison; `preset` is one of the on-time presets, the band is
  the gap time's.
- The same with `format=xlsx` (and `lang=`, `layout=`) writes the cached
  comparison as a workbook (`pipeline/reports/experiment_layout.py`): a row
  per route and period with every figure, its interval and its reason; the
  differences, a withheld one empty with its reason, so a feed-based figure
  across operators reads "not drawn" and never a number; the hub's gap time
  with its unknown days by reason; one definitions sheet per operator; and
  the comparability thresholds and rules ([office-exports.md](office-exports.md)).
  The page links it.

## Screens

`/experiments` (list) and `/experiments/:experimentId` are lazy pages outside
the agency routes, reached from the sidebar and from the corridor list. The
page prints on one A4 sheet (`experiment.css`) with its definitions and
caveats as footnotes. Admins define experiments at `/admin/experiments`.

## Not supported

- variants of one route code (by headsign or shape), which the route
  aggregates do not keep; 広島バス 29 runs both its 矢賀 and 大内越峠 variants
  under one route_id;
- a live monitoring card on Pulse, ridership columns, the 背景・内容・結果・課題
  one-pager, a PowerPoint export, a CSV export, and auto-suggested control
  routes.
