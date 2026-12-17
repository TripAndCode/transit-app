# Live map

English | [日本語](map-tab.ja.md)

The Live map shows each trip's latest reported stop and delay, and whether the feed is fresh enough
to trust. A day playback replays one service day on the same map. Trends and comparisons stay on
the other screens. Read this page before you change Live's data path, its empty states or its layers.

MapLibre conventions (lazy loading, re-attaching layers after a style change) live in
`.claude/skills/maplibre-map/SKILL.md`, and this page does not repeat them.

## What a marker means

A marker is "this trip's latest reported stop and delay", not a vehicle position. Collectors take
GTFS-Realtime `TripUpdate` messages, not GPS. For each trip the API picks the nearest stop update
from its newest poll and places it on the static stop's coordinates:

1. Match the realtime `stop_id` to `static_stops`.
2. If the feed omits `stop_id`, resolve it through `(trip_id, stop_sequence)` in
   `static_stop_times`.
3. Read `stop_lat` and `stop_lon` from `static_stops`.

A trip whose stop cannot be resolved stays in the counts but is not drawn. The screen states this
below the map.

For a selected trip, `/delays/live-progress` applies the same rule to each poll of the past six
hours and keeps the newest report per stop sequence. Its trail is reported progress, not confirmed
stop crossings.

## Routes and scope

- `/agencies/:agencyId/live` is the one mount point. `operations`, `overview` and `map` under the
  same agency redirect there with the query string. The component mounts once, so moving between
  those URLs keeps MapLibre's GL context.
- On arrival the camera frames the agency's stops (`GET /api/{agency_id}/stops/bounds`,
  `revealAgency` in `cameraChoreography.ts`), once per agency. It does so even with no trip
  reporting, so a quiet night still opens on the agency's network.
- Live applies only `routes`, `late` and `early` (`LIVE_SCOPE_APPLIED`). Any other condition
  carried over from another screen is greyed and kept for the screens that use it.
- With all routes selected, the right panel lists routes by maximum delay.
- Selecting a route groups trips by `direction_id`, falling back to `trip_headsign`.
- A routes change drops the focused route, direction and trip in the same URL write
  (`liveScope.ts`).
- The tiles count each trip's latest report against the scope's on-time window, so "late" follows
  `late`, not a fixed five minutes. A trip earlier than the early edge counts as neither, and a
  note says how many. The CSV holds exactly the trips the tiles count.
- A row in "Trips to check" links to the route's page through `routeHref`. It is the one deep link
  from Live into a historical view.

## Feed status and the empty map

`FeedStatus.tsx` is the screen's one statement about the feed: the last report, today's first
departure and last arrival, and **Refresh now**. The shell's freshness chip drops its live reading
here, and nothing is laid over the map.

With no trip reporting, `emptyMapReason.ts` says why, using today's hours by the loaded timetable
(`GET /api/{agency_id}/today/service-hours`):

- **Ended or not started.** After the last arrival it says service has ended. Before the first
  departure it gives the first trip's time. Either is claimed only when the feed last reported
  during the service it follows.
- **Stalled.** During service hours, a feed quiet for longer than the live window says since when.
  The silence counts from the first departure at the earliest.
- **Filtered.** A feed still reporting means a route filter left nothing to draw.
- **No hours.** When the timetable runs no trip that day or the hours cannot be read, the fixed
  overnight break (00:00–05:00 JST) stands in.

The "Observed", "More than N late" and "On-time rate" tiles show only while a trip is reporting. A
dash or a zero never stands for an empty feed.

## Refresh

The client refetches the live trips and the selected trip's progress every 30 seconds, and the
service hours every five minutes.

**Refresh now** sends `POST /api/{agency_id}/delays/refresh`, which writes to `updates_live`:

- It pulls the collector's newest protobuf when the local-dev SSH transport is configured, and
  otherwise polls the agency's live feed URL.
- It works signed out, limited to five calls a minute per caller (address, or account when signed
  in).
- Within `LIVE_POLL_COOLDOWN_S` (30 s) of the last successful poll it answers
  `{"status": "recent"}` without polling.
- The ingest advisory lock refuses an overlapping poll with 409.

## Layers and basemaps

The bar under the map (`MapBar.tsx`) holds the marker legend and the actions: **Fit all trips in
view**, **Play the day**, a link to replay a past day in Bus Town, and **Layers**. The Layers panel
(`MapStyleControl.tsx`) opens upward over the map.

- **Basemaps:** `osm`, `pale`, `std` and `photo` (`frontend/src/styles/mapStyle.ts`). `pale` is
  the default (`DEFAULT_MAP_STYLE_ID`). The URL's `style` wins over localStorage
  `transit.mapStyle`.
- **Dim:** a basemap dim slider, kept in `transit.mapDim`.
- **Relief:** a column per stop, its height the average delay. It is off by default and tilts the
  map to `RELIEF_PITCH`. The URL's `relief` wins over `transit.mapRelief`.
- **Segment highlight** (`transit.mapPearl`) and **Ambient light** (`transit.mapLight`) are on by
  default. Both stay off under reduced motion, whatever the chip says.
- `VITE_MAP_STYLE_URL` replaces the basemap catalog and hides the Layers control.

## Day playback

**Play the day** switches the map to a replay of one service day, hour by hour.

- `useDayPlayback` fetches `GET /api/{agency_id}/delays/timeline` once playback starts. The playhead
  comes from elapsed wall-clock time, so a late timer tick never drifts behind.
- With no `date`, the endpoint uses the latest observed service day. Frames cover 05:00–24:00 in
  60-minute buckets. A stop needs `MIN_BUCKET_SAMPLES` observations in a bucket to be drawn, and a
  frame holds at most `MAX_POINTS_PER_FRAME` points (`pipeline/reports/timeline.py`).
- `useTimelineLayers` hides the live layers while playback is on. It draws the current frame and
  the two before it as a fading trail (`GHOST_OPACITY`).
- Playback loops at the end of the day. Under reduced motion it offers step buttons and never
  autoplays.

## Data path

| Frontend hook | Endpoint | Purpose |
|---|---|---|
| `useLiveTrips` | `GET /api/{agency_id}/delays/live` | One latest report per trip, with stop coordinates and headsign |
| `useLiveTripProgress` | `GET /api/{agency_id}/delays/live-progress?trip_id=...` | One trip's reported stops |
| `useTodayRouteSummary` | `GET /api/{agency_id}/today/route-summary` | Today's figures per route against a same-day-type baseline |
| `useServiceHours` | `GET /api/{agency_id}/today/service-hours` | Today's first departure and last arrival |
| `useRouteShape` | `GET /api/{agency_id}/route-shape` | The selected route's geometry |
| `useTimeline` | `GET /api/{agency_id}/delays/timeline` | One service day's delay frames for playback |

- **`/delays/live`** reads the five minutes before the agency's latest stored observation, one row
  per trip, at most 500. The window is relative, so a delayed feed still shows. The UI therefore
  shows each report's age and labels the count "Observed".
- **`/today/route-summary`** reads the service day in progress. It turns over at
  `SERVICE_DAY_CUTOVER_HOURS` (04:00 JST), so the late-night tail belongs to the day before. The
  baseline is the route's closed days of today's timetable class over `TODAY_BASELINE_LOOKBACK_DAYS`.
  The class comes from `pipeline.day_types.load_day_types`. A route with fewer than
  `MIN_SAME_CLASS_BASELINE_DAYS` such days falls back to all its days, and the response does not
  say which was used. Baselines are read at most once every five minutes per agency.
  - Today's figures are computed live from `updates_live`. The baseline comes from `agg_route_daily_dist`.
  - **Day-type classes** come from the agency's calendar. On a feed split 平日 / 土曜 / 日祝, a Saturday is
    compared with past Saturdays, and a holiday run on the Sunday timetable with past Sundays and
    holidays. On a feed split 平日 / 土日祝, a 土日祝 day is compared with past Saturdays, Sundays and
    holidays together.
  - **Baseline definition.** `mean` = summed delay / summed observations. `p90` comes from merged delay
    histograms. `late5_pct` is the share of those observations more than five minutes late.
    `baseline_samples` is the observation count.
  - A timetable load that changes a date's class takes effect on the next request.
- **`/today/service-hours`** answers `{date, hours}`, with `hours` as UTC instants or null.
  `pipeline/service_hours.py` reads them from the timetable alone, with the same `running` rule as
  the planned trip counts (`pipeline.planned_trips.plan_ctes`). Times past midnight belong to the
  evening before. The result is cached for five minutes per agency and day, and a timetable load
  clears it. The client uses the hours only when the response names its own service date.
- **Two ClickHouse tables.** `updates_live` holds the current service day, the one before and any
  later day. `updates` holds every older day and anything archive ingest wrote. An endpoint that
  can be asked about today or a past day resolves the table through `api.clickhouse.table_holding`
  (built on `pipeline.clickhouse.live_table_for`), never by naming `updates`.

## Where the code lives

- `frontend/src/tabs/MapTab.tsx`: the workspace, the MapLibre lifecycle and the layer preferences.
- `frontend/src/tabs/map/`: feed status, empty-map reasons, markers, scope writes and playback.
- `frontend/src/styles/mapStyle.ts`: the basemap catalog and its stored choice.
- `api/routers/map.py`: live trips, progress, refresh, today's summary and the timeline route.
- `pipeline/reports/timeline.py` and `pipeline/service_hours.py`: playback frames and today's hours.
