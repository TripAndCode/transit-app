# Corridors

A corridor is a run of places ([places.md](places.md)) in order that an admin
names, such as 広島駅 → 紙屋町, read across every operator running along it.
The corridor screen reads it outside any agency's scope. The methodology's
section on corridors (路線軸, [ja](../methodology.md#路線軸),
[en](../methodology.en.md#corridors)) is the definition readers see; this page
is how it is stored and served.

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
No aggregate keeps on-time counts by route and stop, so a figure of the
serving routes alone is not read. Nothing is pooled across operators or
places.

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
  and each operator's observed figures per place with its definition stamp.

## Screens

`/corridors` (list) and `/corridors/:corridorId` are lazy pages outside the
agency routes, reached from the sidebar's Corridors link and from a place's
screen. The corridor's map is its own chunk
(`frontend/src/pages/corridors/CorridorMap.tsx`).

## Example: 広島駅–紙屋町

Along 相生通り, by stop names as a place search finds them:
広島駅 → 稲荷町 → 銀山町 → 八丁堀 → 紙屋町. On the committed fixtures,
広島バス calls at all five; 広島交通 runs 広島駅 → 八丁堀 → 立町 → 紙屋町
without calling at 稲荷町 or 銀山町, so it serves only 八丁堀–紙屋町.
`tests/api/test_corridor_hiroshima.py` builds this corridor from those
fixtures and reads its combined departures. No environment is seeded with it.

## Not here yet

- observed figures of the serving routes alone at the corridor's places: they
  need on-time, late and early counts in `agg_route_stop_daily` and a full
  rebuild of it, and a figure across places must count each trip-day once.
  Until then each place's own figures stand, labelled as including the
  operator's routes off the corridor;
- the council report's corridor section;
- slow segments across operators;
- a corridor's planned trips across timetable versions over time.
