# Pilot evaluations (実証運行)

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
(experiment_id, agency_id, stop_id)`, migration 0122.

- **Admin data.** Admins write them through `api/routers/admin_experiments.py`
  ([admin-control-room.md](admin-control-room.md#pilot-evaluations)); nothing
  rebuilds them, so the down migration is destructive.
- **A member is a route code.** It is the key every route aggregate is filed
  under, and carries no foreign key: a route the loaded timetable has retired
  keeps its history. A write checks only that each operator exists.
- **The hub is its stops.** As with corridor points, a write keeps every stop
  the hub place holds then, in the statement that checks the place exists, and
  the hub is read at those stops; the place's name is the one holding most of
  them now.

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
  across operators (`cross_operator`); planned trips are.
- **Gap time.** Each date's operators' versions in force
  (`stop_supply.in_force`) and day type map to one read of
  `agg_stop_supply_hourly` per version, folded across operators with
  `monitoring.fold`; `gap_seconds` sums stretches longer than the
  places-to-monitor list's shortest gap threshold. An unreadable operator or a
  hub no version departs from makes the day unknown, and a period with an
  unknown day has no figure (`period_gap`).
- **Stamp.** Each operator's figures carry their own `DefinitionMeta`, stamped
  over the periods read.

## API

Public reads (`api/routers/experiments.py`):

- `GET /api/experiments` lists the active experiments, newest period first.
- `GET /api/experiments/{id}?preset=&from_hour=&to_hour=` reads one active
  experiment's comparison; `preset` is one of the on-time presets, the band is
  the gap time's.

The payload is grouped by period, operator and route so a later Excel or
PowerPoint export can lay it out without recomputing anything.

## Screens

`/experiments` (list) and `/experiments/:experimentId` are lazy pages outside
the agency routes, reached from the sidebar and from the corridor list. The
page prints on one A4 sheet (`experiment.css`) with its definitions and
caveats as footnotes. Admins define experiments at `/admin/experiments`.

## Not here yet

- variants of one route code (by headsign or shape), which the route
  aggregates do not keep; 広島バス 29 runs both its 矢賀 and 大内越峠 variants
  under one route_id;
- a live monitoring card on Pulse, ridership columns, the 背景・内容・結果・課題
  one-pager, the Excel and PowerPoint export, a CSV export, and auto-suggested
  control routes.
