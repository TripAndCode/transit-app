# Pilot evaluations (実証運行)

English | [日本語](experiments.ja.md)

**Frozen.** The pilot evaluation stays in the code and keeps working, but nothing
new is built for it; [Audience and job](audience.md#frozen-features) says why.

An experiment is a pilot an admin defines: a period, its treated routes, its control routes, a pre-period, an
optional post-period and an optional hub place. The experiment screen compares each route before, during and
after the period, across agencies. The methodology section (実証運行の評価,
[ja](../methodology.md#実証運行の評価), [en](../methodology.en.md#pilot-evaluations)) defines the figures. This page
covers how they are stored and served.

## Tables

Migration 0124 creates `experiments`, `experiment_routes` and `experiment_hub_stops`.

- **Admin data.** Admins write them through `api/routers/admin_experiments.py`
  ([admin-control-room.md](admin-control-room.md#pilot-evaluations)). Nothing rebuilds them, so the down migration
  loses data.
- **A member is a route code.** It is the key every route aggregate uses, with no foreign key, so a route the
  timetable has retired keeps its history. A write only checks that each operator exists.
- **The hub is stored as its stops.** Analyze renumbers places routinely, so an old place id could later refuse an
  edit or point at another place's stops. Saving the same hub keeps its stops. A new or cleared hub reads them
  again, and so does `refresh_hub`, which the admin form sends when the hub is picked from the search.
- **Lengths.** The period is at most 365 days (`MAX_RANGE_DAYS`), the longest any report reads. The pre- and
  post-periods are 7 to 366 days each.

## Reading

`compare` in `pipeline/reports/experiments.py` reads each member route per period, then the treated-minus-control
differences, then the hub's gap time. The rules worth knowing before you change it:

- Every cell is read from Postgres aggregates (route, service delivered, stop supply), so nothing scans
  ClickHouse. Each cell passes the same comparability gate as any other figure, and shows its delay figures
  only when `places.figures_shown` passes and the feed reports any delay at all.
- A feed-based figure (on time, mean delay, service delivered) is never differenced across operators
  (`cross_operator`). Planned trips are.
- A difference is withheld when one of its cells has no interval, as with a mean over fewer than seven service
  days (`no_interval`). It is never shown as more certain than it is.
- A day's gap time is unknown when an operator can't be read, or when none of its kept stops is in its version's
  archived stop times (`static_stop_times_archive`). A period with any unknown day has no gap figure
  (`period_gap`). An operator whose kept stops depart nothing, because every trip ends there, adds no departures,
  as the places-to-monitor list counts such a stop.
- Soft-deleted operators are left out of the members and the hub.
- Each operator's figures carry their own `DefinitionMeta` stamp.
- `compare_cached` keeps a comparison for five minutes. Its key moves with any admin edit, a soft delete or
  restore, and any rebuild of the places. Every analyze rebuild drops the cache whole.

## API

Public reads live in `api/routers/experiments.py`.

- `GET /api/experiments` lists the active experiments, newest period first.
- `GET /api/experiments/{id}?preset=&from_hour=&to_hour=` reads one. `preset` is an on-time preset, and the band
  is the gap time's.
- The same with `format=xlsx`, plus `lang=` and `layout=`, writes the comparison as a workbook. A withheld
  difference is an empty cell with its reason, never a number ([office-exports.md](office-exports.md)).

## Screens

`/experiments` and `/experiments/:experimentId` are lazy-loaded pages outside the agency routes. The sidebar links
them as Pilot evaluations. The page prints on one A4 sheet (`experiment.css`), with its definitions and caveats as
footnotes. Admins define experiments at `/admin/experiments`.

## Not supported

- Variants of one route code, by headsign or shape. The route aggregates do not keep them. 広島バス 29 runs both
  its 矢賀 and 大内越峠 variants under one route_id.
- A live card on Pulse, ridership columns, the 背景・内容・結果・課題 one-pager, PowerPoint or CSV export, and
  suggested control routes.
