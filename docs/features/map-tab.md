# Live map

English | [日本語](map-tab.ja.md)

Serves the reader asking what is running today and how delay moves across a day. Live shows each trip's latest reported stop and delay, and whether the feed is fresh
enough to trust. A day playback replays one service day. MapLibre conventions: `.claude/skills/maplibre-map/SKILL.md`.

## What a marker means

A marker is "this trip's latest reported stop and delay", not a vehicle position. Collectors take
GTFS-Realtime `TripUpdate` messages, not GPS. The API takes each trip's nearest stop update from its
newest poll and places it on the static stop's coordinates, resolving a missing `stop_id` through
`(trip_id, stop_sequence)`. A trip whose stop cannot be resolved stays in the counts but is not drawn,
and the screen says so. `/delays/live-progress` gives a selected trip's reported progress over six
hours, not confirmed stop crossings.

## Scope

- `/agencies/:agencyId/live` is the one mount point; `operations`, `overview` and `map` redirect here.
- Live applies only `routes`, `late` and `early` (`LIVE_SCOPE_APPLIED`). Other conditions are greyed.
  A routes change drops the focused route, direction and trip.
- The tiles count each trip's latest report against the scope's on-time window. A trip earlier than the
  early edge counts as neither, and a note says how many. The CSV holds the trips the tiles count.
- "Trips to check" links to the route's page, the one deep link into a historical view.

## Feed status and the empty map

`FeedStatus.tsx` is the one statement about the feed: last report, today's first departure and last
arrival, and **Refresh now**. With no trip reporting, `emptyMapReason.ts` says why from today's service
hours (`GET /api/{agency_id}/today/service-hours`): service ended or not started, the feed stalled
during service hours, a route filter that left nothing, or, with no hours, the fixed 00:00–05:00 JST
overnight break. The "Observed", "More than N late" and "On-time rate" tiles show only while a trip is
reporting. A dash or zero never stands for an empty feed.

The client refetches trips every 30 seconds. **Refresh now** sends `POST /api/{agency_id}/delays/refresh`,
which polls the agency's live feed into `updates_live`. It works signed out, at five calls a minute per
caller. Within `LIVE_POLL_COOLDOWN_S` (30 s) of the last poll it answers `{"status": "recent"}`, and an
overlapping poll gets 409.

## Layers and day playback

The bar under the map offers **Fit all trips in view**, **Play the day**, and **Layers**. Basemaps are
`osm`, `pale` (default), `std` and `photo` (`frontend/src/styles/mapStyle.ts`). Layers also holds a dim
slider and Relief, a column per stop whose height is the average delay. `VITE_MAP_STYLE_URL` replaces the
catalog and hides Layers. Segment highlight and ambient light stay off under reduced motion.

**Play the day** replays the latest observed service day (or `date`) from `GET /api/{agency_id}/delays/timeline`:
05:00–24:00 in 60-minute frames, a stop drawn only with `MIN_BUCKET_SAMPLES` observations
(`pipeline/reports/timeline.py`). Under reduced motion it offers step buttons and never autoplays.

## Data path

| Endpoint | Purpose |
|---|---|
| `GET /api/{agency_id}/delays/live` | One latest report per trip, with stop coordinates |
| `GET /api/{agency_id}/delays/live-progress?trip_id=...` | One trip's reported stops |
| `GET /api/{agency_id}/today/route-summary` | Today's figures per route against a same-day-type baseline |
| `GET /api/{agency_id}/today/service-hours` | Today's first departure and last arrival |
| `GET /api/{agency_id}/route-shape` | The selected route's geometry |

- `/delays/live` reads the five minutes before the agency's latest observation, at most 500 trips. The
  window is relative so a delayed feed still shows, and the UI shows each report's age.
- `/today/route-summary` reads the service day in progress, which turns over at 04:00 JST. Its baseline
  is the route's closed days of today's timetable class (`pipeline.day_types`), falling back to all days
  under `MIN_SAME_CLASS_BASELINE_DAYS`. Today is computed live from `updates_live` and the baseline comes
  from `agg_route_daily_dist`.
- `updates_live` holds the current service day, the one before and any later day. `updates` holds older
  days. Resolve the table through `api.clickhouse.table_holding`, never by naming `updates`.

Code: `frontend/src/tabs/MapTab.tsx`, `frontend/src/tabs/map/`, `api/routers/map.py`,
`pipeline/service_hours.py`.
