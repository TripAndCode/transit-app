# Corridors

English | [日本語](corridors.ja.md)

Audience job: read one street or rail line as riders do, across every operator along it. A corridor is a run of
places ([places.md](places.md)) in order that an admin names, such as 広島駅 → 紙屋町. The screen sits outside any
agency's scope. Which trips count and what each figure means is defined in the methodology's
[Corridors](../methodology.en.md#corridors). This page covers storage, reads and the API.

## Storage

`corridors` and `corridor_points (corridor_id, position, agency_id, stop_id)`, written by admins through
`api/routers/admin_corridors.py` ([admin-control-room.md](admin-control-room.md#corridors)). Nothing rebuilds them.

- **Points outlive a place's id.** A place's id can move when places are rebuilt, so `corridor_points` keeps every stop
  each place held at write time. A read takes each position's place to be the one holding most of those stops now
  (`RESOLVED_SQL`, ties to the lowest id).
- **Point states.** A point with none of its stops in a place reads `unresolved`; one whose place its previous
  neighbour now shares reads `merged`; one whose place an earlier, non-neighbouring point has reads `repeated`. An
  unresolved or repeated point breaks the corridor there.
- **Writes.** A corridor holds two to thirty places (`MAX_POINTS`). A write turns `place_ids` into points in one
  `INSERT … SELECT`, and a place with no stop is refused with 422.

## Trips and figures

- **Serving trips.** `trip_on_corridor` decides trip by trip. A trip serves the corridor when it calls at
  `MIN_CONSECUTIVE_PLACES` (2) neighbouring points in a row, either way. Passing a point without calling breaks the
  run. Every call is read, the last stop's and untimed ones included.
- **Source.** Each operator's version in force, typical day and readability come from `stop_supply.agency_statuses`.
  Trips come from the archived stop times (`_TRIP_CALLS_SQL`).
- **Unread operators** are listed with their status and left out of every combined figure, never counted as zero
  (`not_read`). A stretch whose only operators are unread has `departures: null`.
- **Observed at a place.** Each operator gets the place screen's figure (`places.observed_at`), covering all its
  departures there. `observed[].operators[].serving` gives the corridor's routes alone, matched by route code; it
  counts routes, not trips, so it can exceed the place figure. A day with no on-time counts leaves both sides
  (`uncounted_days`). Nothing is pooled across operators or places.
- **On time per trip** (`corridor_trips.read_corridor_trips`). One figure per operator over its trips along the
  corridor, each trip-day weighing once. It needs `trip_departures` matched to the timetable, which only `static_join`
  gives; other strategies read `unmatched`. On time is `-60 <= dep_delay <= 300`. The figure goes through the place
  figure's gate with trip-days as the sample, and is withheld when no day's plan can be read. Statuses: `ok`,
  `unmatched`, `no_timetable`, `read_failed`; none reads as zero.
- **Running time between places** (`corridor_segments.read_corridor_segments`). Per stretch and direction, from
  `agg_route_segment_runtime` over slow zones' window (`slow_zones.week_window`). Only direct stop pairs are read,
  because per-pair runs cannot be joined and a sum of medians is not a median; a trip calling between the two places
  gives that stretch no reading. Below `MIN_WEEK_SAMPLES` runs a stretch reads `too_few_runs`. `no_direct_pair`,
  `no_observed_runs`, `no_runs_newest_week` and `unavailable` say why else a stretch has no figure. Operators are never
  pooled or ranked.

## API

Public, outside any agency's scope (`api/routers/corridors.py`):

- `GET /api/corridors?place_id=`: active corridors by name; with `place_id`, those with a point there.
- `GET /api/corridors/{id}?date=&day_type=&from=&to=`: points, trips by hour and operator, merged departures per
  stretch, observed figures and the definition stamp.
- `GET /api/corridors/{id}/annotations?from=&to=` ([annotations.md](annotations.md)).
- `GET /api/corridors/{id}/trips?from=&to=`: the per-trip figure.
- `GET /api/corridors/{id}/slow-segments?time_band=&day_type=`: running time between places.

`/corridors` and `/corridors/:corridorId` are lazy pages outside the agency routes, reached from the sidebar and a
place's screen.

## Council report

The council report ([reports-tab.md](reports-tab.md)) carries a `corridors` section from `council_corridors`, built
from the screen's own reads.

- **Which corridors.** Active ones, by name, never ranked. The agency must have stops at both ends of a neighbouring
  pair and trips along it, or an unread timetable. A `broken` corridor stays listed while the agency still has stops
  at one of its places.
- **Planned trips.** Each operator's version in force on the period's last day, on its weekday, Saturday and Sunday &
  holiday typical days. `own_share_pct` is null while any relevant operator's plan is unread, or when nobody runs along
  the corridor.
- **Observed figures.** Only the agency's own. Other operators are named in `others`.
- **Failure.** A failed read leaves `corridors: null`, shown as "could not be read", never "none".

## Where the code lives

- `pipeline/reports/corridors.py`, `corridor_trips.py`, `corridor_segments.py`.
- `api/routers/corridors.py`, `api/routers/admin_corridors.py`.
- `frontend/src/pages/corridors/`.
- `tests/api/test_corridor_hiroshima.py` builds the 広島駅–紙屋町 corridor from the committed fixtures.

Not built: running time across a stretch whose trips call between its places, and a ranking of stretches by minutes lost.
