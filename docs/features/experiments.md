# Pilot evaluations (実証運行)

English | [日本語](experiments.ja.md)

**Frozen.** The pilot evaluation stays in the code and keeps working, but nothing
new is built for it; [Audience and job](audience.md#frozen-features) says why.

An experiment is a pilot an admin defines: a period, treated routes, control routes, a
pre-period, and an optional post-period and hub place. The experiment screen compares
each route before, during and after the period, across agencies. The methodology
(実証運行の評価, [ja](../methodology.md#実証運行の評価),
[en](../methodology.en.md#pilot-evaluations)) defines the figures.

## Where it is

- Screens: `/experiments` and `/experiments/:experimentId`. Admins define experiments at
  `/admin/experiments` ([admin-control-room.md](admin-control-room.md#pilot-evaluations)).
- Code: `pipeline/reports/experiments.py` (`compare`), `api/routers/experiments.py` and
  `api/routers/admin_experiments.py`.
- Tables: `experiments`, `experiment_routes`, `experiment_hub_stops`. `format=xlsx` writes
  a workbook ([office-exports.md](office-exports.md)).

## What to know

- Admin-written rows are the only copy. Nothing rebuilds them, so the down migration
  loses data.
- A member is a route code, with no foreign key, so a retired route keeps its history.
  The hub is stored as its stops, because analyze renumbers places.
- A feed-based figure is never differenced across operators. A difference is withheld
  when one of its cells has no interval.
- Variants of one route code, by headsign or shape, are not told apart. The route
  aggregates do not keep them.
