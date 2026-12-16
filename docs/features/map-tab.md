# Live map

English | [日本語](map-tab.ja.md)

The Live map is a current-service triage workspace for analysts and
transportation operators. It answers four questions on one screen:

1. Which direction is the selected trip running?
2. At which stop did each trip most recently report a delay?
3. At which reported stops did that delay grow or recover?
4. Is the realtime feed fresh enough to trust?

A day-playback mode (below) replays how delay moved across the whole service
day on this same map, so a look back at "how did today unfold" never needs a
second map screen. Deeper historical analysis — trend lines, route
comparisons, forecasts — stays on the Time, Routes and Compare screens; a
delayed trip's row in the "Trips to check" panel links straight to that route's
dossier.

## Location semantics

The map does not require or imply GPS vehicle positions. Oracle collectors can
capture GTFS-Realtime `TripUpdate` messages every 30 to 60 seconds. For each
trip, the API selects the nearest stop update from its newest poll and locates
that report using the static GTFS stop coordinates.

Resolution order:

1. Match the realtime `stop_id` to `static_stops`.
2. If the feed omits `stop_id`, resolve it through
   `(trip_id, stop_sequence)` in `static_stop_times`.
3. Read `stop_lat` and `stop_lon` from `static_stops`.

For a selected trip, `/delays/live-progress` applies the same nearest-stop rule
to each source snapshot from the preceding six hours and keeps the newest
report for each stop sequence. Its trail therefore means "reported progression"
rather than a confirmed stop crossing.

The marker therefore means "this trip's latest reported stop and delay," not
"the vehicle is physically at this coordinate." The UI states this distinction
below the map. Trips whose stops cannot be resolved remain in summary counts
but are not plotted.

## User flow

- The rail's Live entry (`SIDEBAR_NAV_ITEMS` in
  `frontend/src/components/sidebarNavItems.ts`, labeled from the `nav.live`
  i18n key — "Live" / "ライブ") opens `/agencies/:agencyId/live`, the single
  mount point for this tab. On a phone, Live is under the bottom bar's More sheet.
- `/agencies/:agencyId/operations`, `/agencies/:agencyId/overview` and
  `/agencies/:agencyId/map` all redirect here, preserving the agency and
  query string. They render a redirect only — this component is mounted once,
  so navigating between those URLs never tears down and rebuilds MapLibre's GL
  context.
- The period summary is Pulse at `/agencies/:agencyId/pulse` — see
  `docs/features/overview-tab.md`.
- On arrival at an agency the camera reveals the extent of its stops
  (`GET /api/{agency_id}/stops/bounds`, `revealAgency`), once per agency,
  whether or not any trip is reporting, so a quiet night or a stalled feed
  still opens on the agency's own network. Only an agency with no located
  stop is framed on its live trips instead, and a selected route frames its
  own shape rather than the agency.
- The scope bar above the map (`ScopeBar`, `frontend/src/components/scope/ScopeBar.tsx`;
  see `docs/features/analysis-tab.md`'s "The scope bar" section) holds Live's
  filters: Live counts the trips reporting now, by their routes and the
  on-time window, over no period. Its routes control is the one every screen
  uses: each line's row carries its route number, a line expands to its
  service patterns, and picks stay staged until **Apply**, so a half-built
  pick never re-derives the counters. A change to the routes also drops the
  map's focused route, direction and trip, in the same URL write
  (`frontend/src/tabs/map/liveScope.ts`).
- Live honours `routes`, `late` and `early` (`LIVE_SCOPE_APPLIED`). A
  period, day, time, timetable, stop or direction condition carried over
  from another screen is not applied: the bar leaves it out while it is at
  its default and shows it greyed once it differs, and it keeps its value
  for the screens that use it until Reset returns it to its default.
- With all routes selected, the right panel lists routes from the latest
  observation by maximum delay instead of leaving the panel empty.
- Selecting a route groups simultaneous trips by GTFS `direction_id`, falling
  back to `trip_headsign` when older static data has no direction field.
- Selecting a trip emphasizes its latest report and reported stop trail.
- Selecting **All routes** removes the route line and retains all trip markers.
- Trips reported at the exact same stop show as one marker labelled with the
  overlap count; the selected trip (if any) is always the one drawn on top.
- Clicking a marker shows route, delay, reported stop, and update age.
- A bar under the map (`frontend/src/tabs/map/MapBar.tsx`) reads the markers
  and holds the actions that act on the map. It names the delay scale the
  markers are painted with (the same steps `DelayScaleLegend` labels on every
  screen), the trail and overlap marks, the on-time window apart from that
  scale, and how many trips have a located stop. Its actions are
  **Fit all trips in view**, **Play the day** and **Layers**, whose panel
  opens upward over the map. The map keeps only its zoom buttons and
  attribution, plus what one state brings: the clicked trip's card, the
  last-reported label, the playback rail.
  - While the map has nothing to draw, the bar says only that, in one
    sentence, and leaves why to the feed status. During playback it drops
    the live count.
  - The map's canvas ends above the bar rather than running under it. On a
    phone the map ends where the resting bottom sheet begins, so the bar
    sits on the sheet's top edge.
- The right panel shows stop-by-stop delay values, a trend chart, and the
  largest delay growth/recovery insight for the selected trip.
- The client refetches current reports and selected-trip progress every 30
  seconds. Manual refresh first pulls the Oracle collector's newest loose
  protobuf into `updates_live` when the local-dev SSH transport is configured;
  environments without that transport use the agency's live feed URL as a
  fallback, writing to `updates_live` as well, then the client reads the
  newly persisted data. Manual refresh works signed out, under a per-caller
  rate limit (per address, or per account when signed in). Within 30 seconds of an agency's last successful poll, it reads
  the stored data instead of polling again.
- The side panel opens with the feed's status (`frontend/src/tabs/map/FeedStatus.tsx`),
  the screen's one statement of it: when the feed last reported, today's
  first departure and last arrival when the timetable has trips that day, and
  **Refresh now**, whose outcome a polite live region announces. The shell's
  freshness chip drops its live reading on this screen, and nothing is laid
  over the map, so the map and its playback stay usable while it is empty.
- With no trip reporting, that status heads the panel and says why
  (`frontend/src/tabs/map/emptyMapReason.ts`), what the panel will show once
  trips report, and, for a stalled feed, offers the last reported positions.
  The reason comes from today's hours by the loaded timetable
  (`GET /api/{agency_id}/today/service-hours`): the first departure and the
  last arrival among the trips the calendar runs that service day.
  - After the last arrival it says the day's service has ended and when the
    last trip arrived. Before the first departure it names the first trip's
    time. Neither is claimed unless the feed last reported during the
    service it follows: the day ending, or for the first trip, the day
    before.
  - During service hours, a feed quiet for longer than the live window says
    since when it has been quiet and that either the operator's feed has
    stopped or the app's own collection is behind. The silence counts from
    the first departure at the earliest, so the first trip has the live
    window to start reporting.
  - A feed still reporting within the live window names neither: a route
    filter left nothing to draw.
  - When the timetable runs no trip that day, does not cover it, or the
    hours cannot be read, the fixed overnight break (00:00–05:00 JST) stands
    in for them.
  - The "Observed", "More than N late" and "On-time rate" tiles show only
    while at least one trip is reporting. With none, the tiles are hidden and
    the feed status is the one statement, so neither a dash nor a zero stands
    for it. The "Trips to check" heading and the observed-trip inspector are
    hidden with them.
- The tiles count each reporting trip's latest report against the scope's
  on-time window, so "late" follows the `late` condition rather than a fixed
  five minutes; a trip more than the window's early edge early counts as
  neither late nor on time, and a note says how many. Beside them the panel
  offers a CSV download of exactly the trips the tiles count. When the
  endpoint truncates the trips, a note says the counts cover only those shown.
- A delayed trip's row in the "Trips to check" panel links to
  `/agencies/:agencyId/routes/<route_code>`, that route's dossier
  (built by `routeHref` in `frontend/src/routes/destinations.ts`), the one
  deep link from this tab into a historical view.

## Day playback

The "Play the day" toggle in the bar under the map (`PlaybackToggle`) switches the map from current
observations to a replay of one whole service day, one hour at a time
(`operations.playback.toggle_on`/`toggle_off`, `Clapperboard` icon).

- `useDayPlayback` fetches `GET /api/{agency_id}/delays/timeline` once
  playback is switched on and derives the playhead from elapsed wall-clock
  time rather than incrementing per tick, so a delayed timer tick lands on the
  frame the clock says it is instead of drifting behind.
- With no `date` given, the endpoint resolves to the agency's latest observed
  service day. Frames cover the 05:00–24:00 service window in 60-minute buckets
  (the endpoint also accepts a 15-minute step; the UI always asks for the
  60-minute one); each bucket needs at least 3 observations at a stop before
  that stop is drawn, and a frame is capped at 400 points.
- `useTimelineLayers` hides the live trip layers for as long as playback is on
  and instead draws the current frame's stops plus its two preceding frames as
  a fading trail (`GHOST_OPACITY`), colored by delay severity the same way the
  live markers are.
- `PlaybackRail`, pinned to the bottom of the map, provides play/pause, a
  scrubber whose track is pre-colored by each frame's own mean delay, a
  1x/2x speed toggle, the current frame's clock and date, and an exit
  control. Playback loops at the end of the day instead of stopping.
- A viewer with `prefers-reduced-motion` gets step-forward/step-back buttons
  instead of autoplay; the rail also answers arrow-key and Space input for
  stepping/toggling.

## Data path

| Frontend hook | Endpoint | Purpose |
|---|---|---|
| `useLiveTrips` | `GET /api/{agency_id}/delays/live` | One latest report per trip from the feed's rolling five-minute window, enriched with static stop coordinates and headsign |
| `useLiveTripProgress` | `GET /api/{agency_id}/delays/live-progress?trip_id=...` | Nearest reported stop per source snapshot for one trip, compacted to one report per sequence |
| `useTodayRouteSummary` | `GET /api/{agency_id}/today/route-summary` | Today's figures, one row per route, computed live from `updates_live` against a same-day-type baseline from `agg_route_daily_dist` |
| `useServiceHours` | `GET /api/{agency_id}/today/service-hours` | Today's first departure and last arrival by the loaded timetable, which the feed status names and an empty map is judged by |
| `useRouteShape` | `GET /api/{agency_id}/route-shape` | Static GTFS geometry for the selected route |
| `useTimeline` | `GET /api/{agency_id}/delays/timeline` | One service day's worth of per-stop delay frames, backing day playback |

`/delays/live` deduplicates the newest five-minute feed window relative to the
agency's latest stored observation to one row per trip and returns at most 500
rows. This remains useful for replayed or delayed feeds, so the UI always shows
the observation age and labels the count "Observed" rather than claiming
stale rows are physically operating now.

`/today/route-summary` pools each route's observations into one row, whatever
service ids they matched; many match none and carry an empty one. Today is
the service day in progress, which turns over at the cutover hour in
`pipeline/service_day.py` rather than at midnight: until then it is still the
previous date, so the late-night tail is counted, and judged, with the day it
belongs to. Its baseline is that route's closed days of today's timetable
class over the previous eight weeks (`TODAY_BASELINE_LOOKBACK_DAYS` in
`api/routers/map.py`).
The class of today and of each past date comes from the agency's calendar
through `pipeline.day_types.load_day_types`, as the service filter reads it.
On a feed split 平日 / 土曜 / 日祝, a Saturday is compared with past Saturdays,
and a holiday the calendar runs on the Sunday timetable with past Sundays and
holidays. On a feed split 平日 / 土日祝, a 土日祝 day is compared with past
Saturdays, Sundays and holidays together. The baseline mean is
summed delay over summed observations, p90 is interpolated from the merged delay
histograms, and `late5_pct` is the share of the same observations more than five
minutes late; `baseline_samples` counts them. A route with fewer than
`MIN_SAME_CLASS_BASELINE_DAYS` such days is compared with all of its days in
the window instead. The response does not say which of the two was used.
Every route's baseline for the day is read at most once every five minutes
per agency, the report caches' lifetime. A timetable load that changes the
class of any date in the window takes effect on the next request.

`/today/service-hours` answers `{date, hours}` for the same service day in
progress. `hours` holds `first_departure_at` and `last_arrival_at` as UTC
instants, or is null when the loaded timetable runs no timed trip that day.
`pipeline/service_hours.py` reads them from the timetable alone: the trips
the `running` rule of `pipeline.planned_trips.plan_ctes` puts on the day, the
same rule the planned trip counts use. A trip starts when it leaves its first
stop and ends when it reaches its last. Times past midnight belong to the
evening before, whether the feed writes `24:30` or `00:30`
(`pipeline.service_day.service_day_seconds`). The result is cached per agency
and day for five minutes, and a timetable load in the API process forgets it
at once. The client keys the query by the service date its own clock is in,
so the hours are read again when the day turns over at 04:00 JST. It uses
them only when the response names that same date.

Observations split across two ClickHouse tables: `updates_live` serves the
current service day, the one before it and any later day; `updates` serves
every older day, and any day that arrived by archive ingest.
`pipeline.clickhouse.live_table_for` holds the date rule, and
`api.clickhouse.table_holding` builds on it to pick the one table holding a
whole day, so endpoints that can be asked about either today or a past day
(day playback, route trips, stop profiles) resolve the table through
`table_holding` rather than hardcoding `updates`.

## Key files

| File | Role |
|---|---|
| `frontend/src/tabs/MapTab.tsx` | Operations workspace, MapLibre lifecycle, marker interactions, and route selection |
| `frontend/src/tabs/map/FeedStatus.tsx` | The feed's one status statement: last report, today's hours, refresh, and why nothing is reporting |
| `frontend/src/tabs/map/useOperationsMapLayers.ts` | Trip markers (stacked by exact reported stop), selected-route shape, selected-trip report trail, and the once-per-agency reveal of its stop extent |
| `frontend/src/tabs/map/emptyMapReason.ts` | Why an empty map is empty: the timetable's hours, the overnight fallback, a stalled feed, or nothing yet received |
| `pipeline/service_hours.py` | A service day's first departure and last arrival by the loaded timetable |
| `frontend/src/tabs/map/selectedRouteDelay.ts` | Mean live delay of the selected route, which keys the route overlay's severity colour |
| `frontend/src/tabs/map/OperationsTripPanel.tsx` | Direction picker, concurrent trips, stop timeline, and delay trend |
| `frontend/src/tabs/map/operationsMap.css` | Desktop and mobile workspace layout |
| `frontend/src/tabs/map/liveScope.ts` | Live's scope writes (a routes change drops the map selection) and the conditions it applies |
| `frontend/src/tabs/map/MapBar.tsx` | The bar under the map: the marker legend, on-time window and located-trip count, or the no-trips sentence, beside the map's actions |
| `frontend/src/tabs/map/PlaybackToggle.tsx` | The day-playback toggle in the bar under the map |
| `frontend/src/tabs/map/useDayPlayback.ts` | Playback clock/state: frame index, play/pause, speed |
| `frontend/src/tabs/map/playbackFrames.ts` | Pure frame-index math and the timeline GeoJSON builder |
| `frontend/src/tabs/map/PlaybackRail.tsx` | Playback transport UI pinned to the bottom of the map |
| `frontend/src/tabs/map/useTimelineLayers.ts` | Playback map layer; hides/restores the live trip layers |
| `frontend/src/api/hooks.ts` | Current report, route baseline, shape, timeline, and detail queries |
| `api/routers/map.py` | Current report enrichment and map/detail/timeline endpoints |
| `api/routers/static.py` | Static routes and stops, and the stop extent the map opens on (`/stops/bounds`) |
| `pipeline/reports/timeline.py` | `compute_delay_timeline()` — per-bucket positioned stop delays for one service day |

MapLibre is lazy-loaded through `MapTab` so it does not enter the main
application chunk. Basemap switching uses `MapStyleControl`
(`frontend/src/tabs/map/MapStyleControl.tsx`), whose **Layers** entry sits in
the bar under the map; overlay hooks must use
`whenStyleReady()` from `frontend/src/tabs/map/styleReady.ts` so sources and
layers are restored after a style change (see the `maplibre-map` skill).

## Verification

Automated coverage:

- `tests/api/test_api_map.py` verifies live-trip deduplication, report-history
  compaction, schedule-time normalization, and static stop enrichment.
- `frontend/src/tabs/map/useOperationsMapLayers.test.ts` verifies marker
  filtering, delay labels, route coloring, and overlay removal.
- `frontend/src/tabs/map/FeedStatus.test.tsx` verifies the last-report line,
  the reason a quiet feed gives, which line each reason leaves out, and the
  refresh's busy state and announced outcome.
- `frontend/src/tabs/map/MapBar.test.tsx` verifies the legend, the on-time
  window apart from the delay scale, the located-trip count, and the one
  sentence that replaces them while nothing is drawn.
- `frontend/src/tabs/map/selectedRouteDelay.test.ts` verifies the selected
  route's mean delay, including the no-route and no-rows cases.
- `frontend/src/tabs/map/OperationsTripPanel.test.tsx` verifies direction,
  concurrent-trip selection, and stop progression.
- `frontend/src/routes/legacyRedirects.test.tsx` verifies the `operations`,
  `overview` and `map` redirects to `/live`.
- `frontend/src/tabs/map/playbackFrames.test.ts` verifies frame-index math
  (advance, wrap, clamp) and the ghost-trail GeoJSON builder.
- `frontend/src/tabs/map/useDayPlayback.test.ts` verifies the playback clock,
  play/pause/step, speed changes, and index clamping when a shorter day loads.
- `frontend/src/tabs/map/PlaybackRail.test.tsx` verifies the transport UI,
  keyboard control, and the reduced-motion stepping fallback.
- `frontend/src/tabs/map/useTimelineLayers.test.ts` verifies the playback
  layer is a no-op while playback is off and restores the live layers on exit.

Manual checks:

1. For an agency with a recent TripUpdate feed, click "Live" in the rail →
   URL `/agencies/:agencyId/live`.
2. Confirm the side panel's last-report line advances after collection and
   **Refresh now**, and that the shell chip shows only the analyzed day.
3. Compare marker stop names with the latest TripUpdate and static GTFS stop
   coordinates; do not compare them as GPS positions.
4. Select a route, direction, and trip; verify the report trail and chart.
5. Select All routes and verify the route shape disappears.
6. Switch basemaps from **Layers** in the bar under the map; confirm its panel
   opens upward over the map and that markers and the route overlay reappear.
7. Narrow the viewport to a phone's width: the trip panel moves into a bottom
   sheet over the map, and the bar under the map sits on the sheet's top edge.
8. Toggle "Play the day" and confirm the live layers disappear, the rail
   appears with a pre-colored scrubber, and pressing play advances the clock
   and the map's stop trail together; confirm it loops past the last frame
   instead of stopping.
9. With reduced motion enabled at the OS level, confirm the rail offers only
   step buttons and never autoplays.
