# Corridors

English | [日本語](corridors.ja.md)

A corridor is a run of places ([places.md](places.md)) in order that an admin
names, such as 広島駅 → 紙屋町, read across every operator running along it.
The corridor screen reads it outside any agency's scope. The methodology's
section on [corridors](../methodology.en.md#corridors) (路線軸) is the
definition readers see; this page is how it is stored and served.

## Tables

`corridors (id, name, place_ids, active, created_at, updated_at)` and
`corridor_points (corridor_id, position, agency_id, stop_id)`, migration 0118.

- **Admin data.** Admins write them through `api/routers/admin_corridors.py`
  ([admin-control-room.md](admin-control-room.md#corridors)); nothing rebuilds
  them, so the down migration is destructive.
- **Points outlive a place's id.** A place's id is a hash of its lowest member,
  so a rebuild of the places moves it when a stop sorting lower joins the place
  or its lowest stop leaves. `place_ids` is the list as the admin last wrote it,
  and no reader takes a place from it. `corridor_points` keeps, for each
  position, every stop the place held when the corridor was written, and a read
  takes each position's place to be the one holding most of those stops now
  (`pipeline.reports.corridors.RESOLVED_SQL`, ties to the lowest id). A point
  none of whose stops is in a place reads as `unresolved`; one whose place its
  neighbour before it now shares reads as `merged` and stands for that
  neighbour; one whose place an earlier, non-neighbouring point already has
  reads as `repeated`. An unresolved or repeated point breaks the corridor
  there.
- **Written in one statement.** A write turns `place_ids` into points with one
  `INSERT … SELECT` from `stop_place_members`, so the places it checks are the
  places whose stops it keeps even when a rebuild commits during the write. A
  place with no stop is refused with 422, naming it.

## Serving trips

`pipeline.reports.corridors.trip_on_corridor` decides, trip by trip, from its
calls at the corridor's stops in stop order. A trip serves the corridor when it
calls at `MIN_CONSECUTIVE_PLACES` (2) neighbouring points in a row, either way.
Two calls in a row at stops of one place are one call; calls at stops off the
corridor are ignored; a point a trip passes without calling breaks its run
there. Two excludes a route that crosses the corridor at one place and keeps
one that runs a single stretch of it; it is also the most a two-place corridor
allows.

Each serving trip counts once along the corridor, in the service-day hour of
its departure from the first place of its first serving run; with no time
there, in the hour of its first timed departure along that run. Between two
neighbouring places every pass is a departure there in its direction:
`forward` in the corridor's order, `reverse` against it. A trip or pass with
no time at all counts in the totals and in no hour, and the screen says how
many there are. A pass whose arrival reads earlier than its departure (a clock
written at face value across the 04:00 cutover) has no running time.

## Reading the timetables

Each operator's version in force on the date, its typical day of the day type
and its readability come from the supply aggregates through
`pipeline.reports.stop_supply.agency_statuses`, as the place screen and the
supply map read them. The supply aggregates count departures per stop with no
trip or route, so the trips come from that version's archived stop times
(`_TRIP_CALLS_SQL` over `static_stop_times_archive` and
`static_schedule_archive`) on the services its kept calendar runs on the
typical day. A trip's every call is read, its last stop's and untimed ones
included, so a trip ending at a corridor place still runs the last stretch.
A pass's planned running time runs from its departure at the first place to
its arrival at the second (the stop time's `arrival_time`, its departure where
it gives none), so a dwell at the second place is not in it. Two calls in a row
at one place's stops leave at the last timed departure.

An operator whose timetable cannot be read is listed with its status and left
out of every combined figure, never counted as zero. Besides the supply map's
statuses there are two of its own: `calendar_missing`, a version that keeps no
calendar to tell the typical day's services, and `read_failed`, a read that
failed, which leaves the other operators standing. Such an operator is also
named at each place it has stops at (`observed[].not_read`) and on each
stretch it has stops at both ends of (`pairs[].directions.*.not_read`); a
stretch whose only operators there are unread has `departures: null`.

## Observed figures

At each place, each operator a serving trip of which calls there is read
exactly as the place screen reads it (`pipeline.reports.places.observed_at`,
judged through `observed_through` of every operator at the place): every
departure of that operator at the place, its routes off the corridor included.

Beside it (`observed[].operators[].serving`) is the figure of the corridor's
routes alone there (`_serving_at`). Its routes are those the operator's
serving trips calling at the place run on, on the typical day of the plan
read, by route code; a route whose code changes across timetable versions is
matched under the code it has there.

- **Observed.** Every departure of those routes at the place's stops, from
  `agg_route_stop_daily`'s on-time, late and early counts, judged by the same
  gate as the place's own figure.
- **Planned.** Those routes' departures at those stops in the timetable
  version in force each day, on its typical day of that day's type. A day
  without a readable plan leaves the planned side unknown, as on the place
  screen.
- **Days without counts.** A day on which the aggregate keeps no on-time
  counts for those routes leaves the observed days and the planned ones alike
  and is counted in `uncounted_days`, so coverage never compares a partial
  numerator with a whole denominator.

It is a figure of routes, not of trips: it takes those routes' trips that
turn short of the corridor or leave it on a branch as well. It is no part of
the place's figure either, which counts only departures with a scheduled
time, so its count can exceed that one's. No serving trip naming a route
leaves `observed: null`. Nothing is pooled across operators or places.

## On time per trip along the corridor

`pipeline.reports.corridor_trips.read_corridor_trips` gives each operator
whose trips could run along the corridor one figure of its trips there, not
of its places: for each trip-day, the share of its departures at its serving
calls that were on time (`-60 <= dep_delay <= 300`, the place figure's
edges), averaged over the period's trip-days. A trip-day counts once however
many places it calls at, so a trip late all along weighs no more than one
late at one place, and the mean is not the share of all their departures
pooled.

- **Which calls.** A trip's serving calls are its calls in its runs along
  the corridor (`serving_calls`, the same `_runs` as the planned count), read
  from the archived timetable version in force on the trip-day's date
  (`stop_supply.in_force`, `version_on`). A departure counts only when its
  `(stop_sequence, stop_id)` is one of that version's serving calls, so a row
  joined under another version's sequences is never misread. A trip-day none
  of whose serving calls was observed is not one.
- **Departures.** `trip_departures` (ClickHouse), written by analyze from the
  same deduplicated departures as `agg_stop_departures_daily`. Its `trip_id`
  is the timetable's only under `static_join`; any other strategy reads
  `unmatched`, and no figure.
- **Exact arithmetic.** Each share and their sum are `Fraction`s, and the
  percentage rounds half-up from the exact mean. The interval is `assess`'s,
  with the sum of shares as the on-time count and the trip-days as the
  sample size, which `trip_interval` also counts as its trips.
- **Gate.** `trip_figures` runs the place figure's gate (`assess`,
  `figures_shown`) with trip-days as the sample size. Coverage divides the
  trip-days observed by the serving trips the timetable plans on each day
  (`planned_by_day`, the day's version on its typical day of the day type),
  through `observed_through` of every operator with stops at the corridor's
  places. A day whose plan cannot be read leaves both sides of the coverage,
  and when no day's can, the coverage is unknown and the figure withheld.
  Implausible readings are the operator's whole feed's share (`feed_counts`).
- **Statuses.** `ok` has `observed`; `unmatched`, `no_timetable` (no version
  in force over the period) and `read_failed` (any failed read of its
  timetables, `trip_departures` or its feed's counts, with no partial
  figure) do not. No status reads as zero.
- **Reads.** One archive query per timetable content in force and one
  `trip_departures` query per operator, cached per agency for five minutes
  (`_operator_trips`).

## Running time between places

`pipeline.reports.corridor_segments.read_corridor_segments` reads each
stretch between neighbouring places, each direction, with every operator that
has stops at both places, by name, from `agg_route_segment_runtime` over slow
zones' window (`pipeline.reports.slow_zones.week_window`: the newest
`WINDOW_WEEKS` complete weeks, a time band, weekdays or 土日祝).

- **Which segments.** An operator's stretch is its stop pairs running directly
  from one of its stops at the first place to one at the second, in that
  direction (`stretch_pairs`); their runs pool, as slow zones pool a pair
  over its routes. One query per operator joins those pairs and groups them
  by stretch through `slow_zones.weekly_ctes(..., by=("low", "direction"))`,
  so each week reads under the operator's own timetable in force on its last
  date read.
- **Direct pairs only.** A trip calling at a stop between the two places has
  no direct pair, and the stretch is not read: the aggregate keeps
  each pair's runs with no trip, so two pairs' runs cannot be joined into one
  run, a sum of their medians is not a run's median, the second pair is banded
  by the departure from the stop between, and slow zones' thresholds are set
  for one stop pair. On the Hiroshima example below, 広島交通 always runs
  八丁堀 → 立町 → 紙屋町, so neither direction of that stretch is read
  for it; 広島バス has direct pairs on every stretch both ways, and its
  trips there via 立町 are simply not in them.
- **Why a stretch has no run.** The aggregate cannot tell a missing pair from
  an unobserved one: a direct pair no run of which was observed, or whose
  rows are under another timetable than the week's, leaves no row. So a
  stretch with no observed run in the window asks the operator's archived
  timetables in force on the weeks' last dates read (`stop_supply.in_force`)
  for consecutive calls between its corridor stops (`_DIRECT_PAIRS_SQL`).
  None running one directly reads `no_direct_pair`, which says only that:
  the trips may call between the places or not run between them. Some
  running one, none in force, a failed read (cached briefly,
  `cache_briefly`), or a timetable whose trips call at no stop of one of the
  two places, as when stops are renumbered between versions
  (`direct_pair_planned`), reads `no_observed_runs`, which claims no pair is
  missing.
- **Reads.** Field coverage is read once for every listed operator
  (`rt_field_coverage_states`); each operator's stretches are one Postgres
  query and its timetable check, cached per agency like slow zones.
- **Figures.** The newest week's median, the mean scheduled running time of
  the same trip-days, the excess and slow zones' own `slow_streak`. Below
  `MIN_WEEK_SAMPLES` the figures are withheld (`too_few_runs`, with the run
  count), unlike the slow-segments map, which still shows such a week's
  median. A newest week with no run after an earlier one reads
  `no_runs_newest_week`; an operator whose
  arrivals are not trusted reads `unavailable` with its coverage reason. No
  status reads as zero.
- **Never pooled, never ranked.** Operators stand side by side; nothing
  ranks stretches by minutes lost or lists bus-priority candidates, which
  wait for an observed-position basis (`value_basis`).
- **Two scheduled times.** The planned running time between neighbouring
  places above reads every trip of the typical day, calls between included;
  this one is the observed runs' trip-days, so the two can differ.

## API

Public reads, outside any agency's scope (`api/routers/corridors.py`):

- `GET /api/corridors?place_id=` lists the active corridors by name with their
  points as read now; with `place_id`, only those with a point there. The
  place screen links its corridors through it.
- `GET /api/corridors/{id}?date=&day_type=&from=&to=` reads one active
  corridor (`read_corridor`): its points, each operator's serving trips by
  hour and routes, every readable operator's trips together, each pair of
  neighbouring places' departures in each direction merged into one timeline
  (average interval, longest wait in the hour, median planned running time),
  and each operator's observed figures per place, with those of its corridor
  routes alone there and the definition stamp. The council report reads the
  place's own figures only.
- `GET /api/corridors/{id}/annotations?from=&to=` lists the period's annotations for the operators at its places ([annotations.md](annotations.md)).
- `GET /api/corridors/{id}/trips?from=&to=` reads one active corridor's
  per-trip figure for each operator (`read_corridor_trips`), with the
  definition stamp for each operator with observed trip-days.
- `GET /api/corridors/{id}/slow-segments?time_band=&day_type=` reads one
  active corridor's running time between places (`read_corridor_segments`),
  with slow zones' thresholds; `day_type` is `weekday` or `weekend_holiday`.

## Screens

`/corridors` (list) and `/corridors/:corridorId` are lazy pages outside the
agency routes, reached from the sidebar's Corridors link and from a place's
screen. Until an admin defines a corridor, the list says so in one note, says
why, and links to the place search. The corridor's map is its own chunk
(`frontend/src/pages/corridors/CorridorMap.tsx`). The scope bar uses the
period and, as the day type the trips are counted for, the days: as on a
place's screen, its Days chip opens weekday / Saturday / Sunday & holiday
(`day_type` in the URL). The screen leads with the day type's trips along the
corridor, each operator's trips and routes beside the colour the chart draws
it in (operators beyond the first three share the chart's "Other" colour),
any operator whose timetable could not be read and so is left out, and the
date of the timetables they are counted from. Beside it the chart draws the
trips per hour by operator, its hour table kept behind a "View as a table"
disclosure. Each stretch and direction opens with one sentence on its
departures (the hours they span, how many each hour has, any hour with none,
and the longest wait within one hour) above the median running time, its hour table likewise
behind a disclosure. The planned trips, the neighbouring stretches and the
running time between places each keep a one-line basis in view and how their
figures are counted in one closed disclosure. The running time between
places (`CorridorSegments.tsx`) reads its own endpoint, with its own day type
and band in the URL (`segment_days`, `segment_band`), since its weeks and
day types are slow zones', not the screen's date and supply day type. The per-trip
figure (`CorridorTrips.tsx`) reads its own endpoint over the screen's period.

## Council report

The council report (`council_summary`, [reports-tab.md](reports-tab.md))
carries a `corridors` section built by
`pipeline.reports.corridors.council_corridors` from the same reads as the
screen (`_resolved`, `_read_plans`, `_observed`), in the JSON, the text after
the report's only blank line, the CSV after the report's row, and the
report's screen and print (`CouncilCorridors.tsx`).

- **Which corridors.** Active ones, by name and never by a figure, where the
  report's agency has stops at both ends of a pair of neighbouring points
  now, and on some day type its trips run along it or its timetable cannot
  be read (so whether it runs there is unknown); a corridor whose every read
  day type has none of the agency's trips is left out. A broken corridor
  (`broken`) is also listed when the agency had stops at two consecutive
  points when it was written, one of which now breaks it, and so has no
  neighbouring pair left, as long as it still has stops at one of its
  places: with none, nothing of the corridor is the agency's to show. A
  corridor broken away from the agency's own places is judged like any
  other.
- **Planned trips.** Each operator's version in force on the period's last
  day, read on its weekday, Saturday and Sunday & holiday typical days: the
  screen's own counting, three times. A figure summed over the period's days
  would need each version's typical days and calendar across the period for
  every operator on every corridor, so the typical days are stated as they
  are. `own_share_pct` is withheld (null) while the agency's plan or that of
  any operator with stops at two neighbouring places is unread, since the
  total leaves their trips out, or when no operator has a trip along it that
  day; unread operators are named per day type (`not_read`).
- **Observed figures.** The agency's own, at each place its trips along the
  corridor call at on any day type, exactly as the screen reads them, judged
  through the newest day any operator at the place was observed, and stamped
  once for the agency. Other operators running along it are named in
  `others` and nothing of theirs is read.
- **Failure.** A failed read leaves the report standing with `corridors:
  null`, which the text and screen state as "could not be read", never as
  "none"; a failed stamp leaves the corridors with no `definition`. A
  snapshot reads the section once and stores it in both languages; one
  taken before the section existed has no `corridors` key and shows nothing
  of corridors.
- **Reads.** `_read_plans` reads each operator's status once per day type
  and its kept calendar once for every corridor, and its trips once per
  corridor over every day type's services, split by service. The screen
  reads one day type through the same function.

## Example: 広島駅–紙屋町

Along 相生通り, by stop names as a place search finds them:
広島駅 → 稲荷町 → 銀山町 → 八丁堀 → 紙屋町. On the committed fixtures,
広島バス calls at all five; 広島交通 runs 広島駅 → 八丁堀 → 立町 → 紙屋町
without calling at 稲荷町 or 銀山町, so it serves only 八丁堀–紙屋町.
`tests/api/test_corridor_hiroshima.py` builds this corridor from those
fixtures and reads its combined departures. No environment is seeded with it.

## Not here yet

- running time across a stretch whose trips call at stops between its places,
  which needs runs kept per trip rather than per stop pair;
- a ranking of stretches by minutes lost and a bus-priority candidate list:
  nothing is ranked across operators on feed-predicted delays until an
  observed-position basis exists;
- a corridor's planned trips across timetable versions over time.
