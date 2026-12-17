# Corridors

English | [日本語](corridors.ja.md)

A corridor is a run of places ([places.md](places.md)) in order that an admin names, such as
広島駅 → 紙屋町, read across every operator running along it. The corridor screen sits outside any
agency's scope. The methodology's [corridors](../methodology.en.md#corridors) section defines which
trips count and what each figure means. This page covers how corridors are stored, read and served.

## Tables

`corridors (id, name, place_ids, active, created_at, updated_at)` and
`corridor_points (corridor_id, position, agency_id, stop_id)`, migration 0118.

- **Admin data.** Admins write them through `api/routers/admin_corridors.py`
  ([admin-control-room.md](admin-control-room.md#corridors)). Nothing rebuilds them, so the down
  migration loses data.
- **Points outlive a place's id.** A place's id hashes its lowest member stop, so a places rebuild
  can move it. No reader takes a place from `place_ids`, which is only the list as last written.
  `corridor_points` keeps every stop each place held at write time. A read takes each position's
  place to be the one holding most of those stops now (`RESOLVED_SQL`, ties to the lowest id).
- **Point states.** A point with none of its stops in a place reads `unresolved`. One whose place its
  previous neighbour now shares reads `merged` and stands for that neighbour. One whose place an
  earlier, non-neighbouring point already has reads `repeated`. An unresolved or repeated point
  breaks the corridor there.
- **One statement per write.** A write turns `place_ids` into points with a single
  `INSERT … SELECT` from `stop_place_members`. The places it checks are then the places whose stops
  it keeps, even when a rebuild commits during the write. A place with no stop is refused with 422,
  naming it. A corridor holds two to thirty places (`MAX_POINTS`).

## Trips and timetables

`trip_on_corridor` decides trip by trip from its calls at the corridor's stops. A trip serves the
corridor when it calls at `MIN_CONSECUTIVE_PLACES` (2) neighbouring points in a row, either way.
Two leaves out a route that only crosses the corridor at one place, and is the most a two-place
corridor allows.

- **Calls.** Consecutive calls at one place's stops count as one call. Calls off the corridor are ignored.
  Passing a point without calling breaks the run.
- **Which hour.** A trip is filed under its departure from the first place of its first serving run, or its
  first timed departure if there is none. Untimed trips count in totals and in no hour.
- **Planned running time** runs from departure at the first place to arrival at the second.
- **Where the trips come from.** Each operator's version in force, its typical day and its
  readability come from `stop_supply.agency_statuses`, as on the place screen and the supply map.
  The supply aggregates hold no trips, so the trips come from that version's archived stop times
  (`_TRIP_CALLS_SQL` over `static_stop_times_archive` and `static_schedule_archive`).
- **Every call is read**, the last stop's and untimed ones included. A trip ending at a corridor
  place still runs the last stretch.
- **Clock trap.** A pass whose arrival reads earlier than its departure has no running time. That
  happens when a clock is written at face value across the 04:00 cutover.
- **Unread operators.** An operator whose timetable cannot be read is listed with its status and
  left out of every combined figure, never counted as zero. Besides the supply map's statuses there
  are `calendar_missing` and `read_failed`. Such an operator is also named in `observed[].not_read`
  and `pairs[].directions.*.not_read`. A stretch whose only operators are unread has
  `departures: null`.

## Observed figures

At each place, each operator with a serving trip there gets the place screen's own figure
(`places.observed_at`, judged through `observed_through` of every operator at the place). It covers
every departure of that operator at the place, including routes off the corridor.

Beside it, `observed[].operators[].serving` (`_serving_at`) gives the corridor's routes alone there.

- The routes are those the operator's serving trips run on, matched by route code per timetable
  version.
- Observed counts come from `agg_route_stop_daily`, under the place figure's gate. Planned counts
  come from the version in force each day.
- A day with no on-time counts for those routes leaves both sides and is counted in
  `uncounted_days`. Coverage never divides a partial numerator by a whole denominator.
- `observed` is `null` when no serving trip names a route.
- It counts routes, not trips, so it also takes trips that turn short or branch off. It can exceed
  the place figure, which counts only departures with a scheduled time. Nothing is pooled across
  operators or places.

## On time per trip

`corridor_trips.read_corridor_trips` gives each operator one figure of its trips along the corridor.
Each trip-day weighs once, however many places it calls at.

- **Departures** come from `trip_departures` in ClickHouse. Its `trip_id` matches the timetable only
  under `static_join`, so any other strategy reads `unmatched` with no figure.
- **On time** is `-60 <= dep_delay <= 300`, the place figure's edges.
- **Serving calls** come from the version in force on the trip-day (`serving_calls`, `version_on`).
  A departure counts only when its `(stop_sequence, stop_id)` is one of them, so a row joined under
  another version's sequences is never misread.
- **No serving call observed.** Such a trip-day is not a trip-day.
- **Exact arithmetic.** Shares and their sum are `Fraction`s, and the percentage rounds half-up from
  the exact mean. The interval comes from `assess`, with the sum of shares as the on-time count.
- **Gate.** `trip_figures` applies the place figure's gate with trip-days as the sample. Coverage
  divides observed trip-days by planned serving trips (`planned_by_day`). A day whose plan cannot be
  read leaves both sides. When no day's plan can be read, the figure is withheld. Implausible readings are
  the operator's whole-feed share (`feed_counts`).
- **Statuses.** `ok` has a figure. `unmatched`, `no_timetable` and `read_failed` have none, and no
  status reads as zero.
- **Cache.** Each operator's read is cached per agency for five minutes (`_operator_trips`). A
  `read_failed` timetable read is cached only briefly (`cache_briefly`).

## Running time between places

`corridor_segments.read_corridor_segments` reads each stretch and direction for every operator with
stops at both places. It reads `agg_route_segment_runtime` over slow zones' window
(`slow_zones.week_window`: the newest `WINDOW_WEEKS` complete weeks, in one time band, weekdays or
土日祝) and pools an operator's direct stop pairs (`stretch_pairs`).

- **Direct pairs only.** The aggregate keeps runs per stop pair, not per trip. Two pairs' runs cannot
  be joined into one run, and a sum of medians is not a median. So a trip that calls between the two
  places gives that stretch no reading. In the example below, 広島交通 always calls at 立町 between
  八丁堀 and 紙屋町, so that stretch is not read for it.
- **No observed run.** The aggregate cannot tell a missing pair from an unobserved one. The stretch
  then asks the archived timetables in force for a direct pair (`_DIRECT_PAIRS_SQL`). None reads
  `no_direct_pair`. A pair that exists, no timetable in force, a failed read or renumbered stops
  (`direct_pair_planned`) read `no_observed_runs`, which claims nothing is missing.
- **Withheld figures.** Below `MIN_WEEK_SAMPLES` runs the stretch figures are withheld and it reads
  `too_few_runs`, with the run count. The slow-segments map still shows such a week's median.
  An empty newest week reads `no_runs_newest_week`, and untrusted arrivals read `unavailable`. No
  status reads as zero.
- **Never pooled or ranked.** Operators stand side by side. Nothing ranks stretches by minutes lost
  or lists bus-priority candidates until an observed-position basis exists (`value_basis`).
- **Two scheduled times.** The planned running time on the main screen reads every trip of the
  typical day. This one reads the observed runs' trip-days, so the two can differ.

## API

Public reads, outside any agency's scope (`api/routers/corridors.py`):

- `GET /api/corridors?place_id=`: active corridors by name with their points as read now. With
  `place_id`, only those with a point there; the place screen links its corridors this way.
- `GET /api/corridors/{id}?date=&day_type=&from=&to=`: one corridor's points, trips by hour and
  operator, each stretch's merged departures, and the observed figures with the definition stamp.
- `GET /api/corridors/{id}/annotations?from=&to=`: annotations for the operators at its places
  ([annotations.md](annotations.md)).
- `GET /api/corridors/{id}/trips?from=&to=`: the per-trip figure for each operator.
- `GET /api/corridors/{id}/slow-segments?time_band=&day_type=`: running time between places, with
  slow zones' thresholds. `day_type` is `weekday` or `weekend_holiday`.

## Screens

`/corridors` and `/corridors/:corridorId` are lazy pages outside the agency routes. They are reached
from the sidebar and from a place's screen.

- Until an admin defines a corridor, the list says why in one note and links to the place search.
- The map is its own chunk (`CorridorMap.tsx`).
- The Days chip sets `day_type` in the URL, as on a place's screen.
- `CorridorSegments.tsx` keeps its own `segment_days` and `segment_band`, because its weeks and day
  types are slow zones', not the screen's.
- `CorridorTrips.tsx` reads its own endpoint over the screen's period.

## Council report

The council report ([reports-tab.md](reports-tab.md)) carries a `corridors` section from
`council_corridors`. It uses the screen's own reads and appears in the JSON, text, CSV, screen and
print (`CouncilCorridors.tsx`).

- **Which corridors.** Active ones, by name, never ranked by a figure. The agency must have stops at
  both ends of a neighbouring pair, and its trips must run along it on some day type, or its
  timetable must be unread. A broken corridor (`broken`) stays listed when the agency had stops at
  two consecutive points at write time and still has stops at one of its places.
- **Planned trips.** Each operator's version in force on the period's last day, read on its weekday,
  Saturday and Sunday & holiday typical days. `own_share_pct` is null while the agency's plan, or
  that of any operator with stops at two neighbouring places, is unread. It is also null when no
  operator runs along the corridor that day. Unread operators are named per day type (`not_read`).
- **Observed figures.** Only the agency's own, at each place its trips call at. Other operators are
  named in `others`, and nothing of theirs is read.
- **Failure.** A failed read leaves the report standing with `corridors: null`. The text and screen
  say "could not be read", never "none". A snapshot stores the section in both languages.
  - A failed stamp leaves the corridors without `definition`.
  - A snapshot taken before the section existed has no `corridors` key.

## Example: 広島駅–紙屋町

Along 相生通り, by stop names as a place search finds them:
広島駅 → 稲荷町 → 銀山町 → 八丁堀 → 紙屋町. On the committed fixtures, 広島バス calls at all five.
広島交通 runs 広島駅 → 八丁堀 → 立町 → 紙屋町 without calling at 稲荷町 or 銀山町, so it serves only
八丁堀–紙屋町. `tests/api/test_corridor_hiroshima.py` builds this corridor from those fixtures and
reads its combined departures. No environment is seeded with it.

## Not here yet

- Running time across a stretch whose trips call between its places. That needs runs kept per trip.
- A ranking of stretches by minutes lost, or a bus-priority candidate list.
- A corridor's planned trips across timetable versions over time.

## Where the code lives

- `pipeline/reports/corridors.py`: point resolution, serving trips, plans, observed figures and the
  council section.
- `pipeline/reports/corridor_trips.py`: on time per trip.
- `pipeline/reports/corridor_segments.py`: running time between places.
- `api/routers/corridors.py` and `api/routers/admin_corridors.py`: the public reads and admin writes.
- `frontend/src/pages/corridors/`: the screens.
