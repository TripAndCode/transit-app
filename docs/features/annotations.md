# Annotations

English | [日本語](annotations.ja.md)

Annotations put dated context on an agency's trend charts, so a spike reads with its likely cause beside it: a
holiday, a timetable change, heavy rain, a feed gap, an operator's alert or an admin's note. Read this before you
change how any of them is read, ranked or shown.

## Kinds

One endpoint returns every kind, merged and ordered by start date, then by kind.

| Kind | Source | What it marks |
|---|---|---|
| `note` | `annotations` table | An event an admin typed in, for the whole agency or one route. |
| `service_alert` | `service_alerts` table | A GTFS-RT Service Alert the operator published, for the agency or the routes it names (Service Alerts, below). |
| `holiday` | `jpholiday` | Japan's public holidays, substitute and citizens' holidays included, by their Japanese names. |
| `timetable_version` | `agg_schedule_revision_daily`, through `ScheduleDays.boundary_versions` | The first day a new timetable version is in force, by the per-day versions analyze stored. |
| `weather_extreme` | `weather_daily_observations` at the agency's station (`agency_weather_stations`) | Daily rainfall at or over `HEAVY_RAIN_PRECIP_MM` (20 mm). |
| `feed_outage` | `agg_daily_trend.samples`, with `agg_feed_health`'s source counts | An archive-sourced day observed at under `FEED_GAP_SHARE` (half) of a usual day of its day type. |
| `live_sampled_day` | `agg_feed_health.archive_rows` / `live_rows` | Most of the day's observations came from the live path, not the collector's archive (`pipeline.clickhouse.majority_source`). |

- **Read, not stored.** Every automatic kind is computed when it is asked for, by one reader in
  `pipeline/reports/annotations.py`. A reloaded timetable, a revised weather reading or a rebuilt feed-health day
  therefore shows up without a rebuild. The `annotations` table has no kind column, so it cannot hold one.
- **Service Alerts are the exception.** A feed forgets an alert once it leaves, so its `service_alerts` row is the
  only record. The marks are still built from those rows at read time.
- **Two timetable answers can differ.** `timetable_version` reads the versions analyze stored for each day. A
  live-scan trend's definition stamp files its days under the versions in force now (`ScheduleDays.filed_under`).
  After a timetable load or a span change, the two can name different versions until analyze reruns.
- **Scope.** Every automatic kind except `service_alert` covers the whole agency. A route note, or an alert scoped to
  routes, comes back only when one of its routes is asked for.

**Heavy rain:**

- The figure is the station's daily total, aggregated from JMA AMeDAS 10-minute readings (`pipeline.weather`).
- The rain-vs-delay comparison's heaviest bucket (`20mm+`) starts just above 20 mm. A day of exactly 20 mm is marked
  here but counted under `5-20mm` there.
- The observations hold no snowfall, so snow is never marked.
- A day the station did not observe (NULL precipitation) is not a dry day, and it is not marked.
- Whenever a weather mark is present, the response carries the source's attribution (`weather_attribution`).

**Feed outage:**

- A day's observations are counted the way Pulse counts them: the deduplicated stop events of `agg_daily_trend`,
  every route and service pooled.
- The usual day is the median of the same day type's days (`pipeline.day_types.load_day_types`) in the range and the
  `FEED_GAP_PEER_DAYS` (28) days before it. Nothing is claimed until a day has `FEED_GAP_MIN_PEERS` (3) such peers.
- A live-sampled day is sparse because of how it was collected, not because collection failed. It is neither judged
  nor used as a peer, and carries `live_sampled_day` instead.
- A day with no recorded source counts as a peer but is not itself judged.
- A day with no observations has no point on the chart, so it is not marked.

## API

`GET /api/{agency_id}/annotations?from=YYYY-MM-DD&to=YYYY-MM-DD[&route=CODE]`, in `api/routers/annotations.py`.

- **Access:** public and rate-limited, like the charts. A range wider than the reports allow is clamped at its start
  (`clamp_annotation_range`). `from` after `to` is a 422.
- **Response:** `{annotations, from_date, to_date, thresholds, weather_attribution, failed_kinds}`.
- **Each annotation:** `kind`, `start_date`, `end_date` (inclusive service dates), `scope` (`agency` | `route`),
  `scope_id`, `title`, `body`, `value`, `id`, `cause` and `effect`.
  - `value` is the figure the kind was judged on: millimetres of rain, or the day's observations as a percent of a
    usual day.
  - `cause` and `effect` are a service alert's GTFS-RT `Alert.Cause` and `Alert.Effect` enum names (`UNKNOWN_CAUSE`,
    `DETOUR`, …), and null for every other kind. The client turns them into words.
  - `id` is set for notes only. A note's author is never returned.
- **`thresholds`** carries the heavy-rain and feed-gap rules, so the chart can state them.
- **`failed_kinds`** lists the kinds whose read failed. Each kind is read in its own savepoint, so one broken source
  is logged and left out while the rest still return.
- **Language:** the weather attribution follows `Accept-Language`, so the client fetches the endpoint through
  `useLocalizedQuery`.

Admins write notes through `/api/admin/annotations` ([admin-control-room.md](admin-control-room.md)).

## Manual notes

- **Columns:** `annotations` holds `agency_id`, `scope` (`agency` | `route`), `scope_id` (the route code, or null for
  the agency), `start_date`, `end_date`, `title` (1–120 characters), `body` (up to 2,000), `created_by`,
  `created_at` and `updated_at`.
- **Checks:** CHECK constraints enforce the scope pairing, the date order and the lengths. The API's own checks, a
  live agency and a route that belongs to it, are in the admin doc's Annotations section.
- **Visibility:** readers are anonymous, so every note is shown to everyone who opens the agency's charts. A note is
  prose for any reader, never internal-only content. The note form says so.

## Service Alerts

An agency's GTFS-RT Service Alerts feed, when it has one, is read into `service_alerts` and shown as
`service_alert` marks. The ingest is `pipeline/service_alerts.py`.

**Source and fetch:**

- The feed is the agency's `alerts_url`, which an admin sets on the agencies page
  ([admin-control-room.md](admin-control-room.md)). It stays empty until an admin sets it; the code names no
  operator's URL.
- The standalone poller reads every agency's feed every `ALERTS_INTERVAL_SEC` (5 minutes, `pipeline/poller.py`). It
  uses its own thread and connection, so a failing or hanging alerts fetch never holds up a TripUpdates poll.
- An ingest sweep over every agency (the cron poke, or a board run) reads them once, after its lock is released.
  `gtfs_pipeline.py ingest_alerts` reads them once, for any other scheduler.
- Without the poller, an alert is seen only if one of those runs while it is in the feed.
- The fetch goes through `pipeline.url_guard.safe_urlopen`: http(s) only, every redirect hop vetted, the body capped
  at `ALERTS_MAX_BYTES`, one deadline for the whole fetch. A body that is not a FeedMessage, such as an error page,
  is a failed fetch and changes nothing.

**Parsing and scope:**

- Each Alert entity gives its id, `active_period`s, cause, effect, `header_text`, `description_text` and
  `informed_entity`. Text is taken in Japanese, else English, else the first translation. Deleted entities are
  skipped.
- An alert whose informed entities name a route (`route_id`, or a trip's `route_id`) or a trip (`trip_id`) is
  route-scoped. Trips resolve to routes through the agency's loaded timetable (`static_trips`), and every route goes
  through the route-code rule (`pipeline.route_catalog`). Feeds that post one alert per trip are scoped this way.
- A trip the timetable lacks resolves to nothing. The alert stays route-scoped with no route and is shown nowhere,
  rather than being widened to the agency. A later sighting, after a timetable load, resolves it.
- An alert covers the agency when it names only the agency, a route type or a stop, or when it resolves to more than
  `MAX_ROUTE_CODES` routes on one sighting or over several.

**Identity and history:**

- An alert is keyed by what it says, not by its entity id. `alert_key` is a digest of its text, cause, effect,
  periods and informed routes and trips. Some feeds reissue the same alert under a new entity id on every fetch, and
  an id key would add a row per alert per poll.
- An edited alert becomes a new row. `entity_id` keeps the id last seen.
- Every sighting moves `last_seen`, adds its day in Japan to `seen_days` (the newest `MAX_SEEN_DAYS` are kept) and
  merges the routes it resolves into those found before. A timetable rollover that retires some of the alert's trips
  therefore keeps their routes. `first_seen` never moves.
- The ingest never deletes a row. All of a poll's alerts are upserted in one transaction.
- `reach_to` is the latest instant the alert can be drawn on: its latest period end, or, with no period or an open
  end, the later of that and its last sighting. A range read uses it, through its index, to skip alerts that ended
  before the range.

**Gone:**

- A complete poll marks the agency's alerts it did not carry as gone (`gone_at`, the first such poll). A later
  sighting clears the mark.
- An empty feed is a complete poll, so it marks every alert gone. A failed fetch marks nothing, and neither does a
  poll cut short at `MAX_ALERTS`, which the run's outcome reports as truncated.
- A poll is stamped when its fetch starts. A slow run that overlaps a faster one therefore never marks gone an alert
  the faster run saw after it, and never clears a mark a later poll set.

**Bounds:** the text is untrusted and public, so it is stored as plain text.

- Invalid UTF-8 is replaced and the text is normalized to NFC. Control, format (except the zero-width joiners) and
  line or paragraph separator characters become spaces, and whitespace is collapsed.
- The header is cut at 200 characters and the description at 2,000. A cut never splits a character from its
  combining marks or joined characters.
- A feed is read for at most `MAX_ALERTS` alerts, each with at most `MAX_PERIODS` periods and `MAX_ROUTE_CODES`
  routes. The table's CHECK constraints hold the same lengths.
- The client renders the text as React text nodes, never as markup.

**Span** (`alert_spans`), clamped to the requested range:

- An alert with no period is drawn on each run of consecutive days a poll carried it. A notice posted again after
  leaving the feed is two marks, not one span over the days it was absent. A day on which no poll ran splits a run.
- An alert with periods is drawn as each period states, on the civil clock in Japan rather than by service day.
  Operators publish whole days from one midnight to the next, which the 04:00 cutover would file under the day
  before. The end is exclusive, so such a period is one day.
- An open start runs from the first day seen, and an open end to the last.
- Once the alert is gone, no period runs past the day of the poll that first found it missing (`gone_at`). A period
  that would then end before it starts is not drawn.
- The clamp is the day it was found missing, not the last day it was seen, because polls can be a day apart and the
  alert may have stood for most of that day. An early withdrawal is over-drawn by at most the gap between polls, and
  never past its stated period.
- Marks that say the same thing (header, description, cause, effect, scope) over the same days collapse into one,
  since a feed that names each trip repeats one notice per trip.

## Charts

`frontend/src/components/charts/DailyChart.tsx` draws the marks on Time's daily trend.

- **Scope:** the trend asks for the scope's period, plus the route's notes and alerts when exactly one route is in
  scope. A route's own daily chart is this trend filtered to the route.
- **Marks:** `timetable_version` is a full-height dotted "Schedule change" rule. Every other kind is a short bar in
  its own lane between the plot and the date labels, one bar per run of days.
- **Tone:** a note takes the accent tone, and the other kinds take the tertiary text tone. No alarm colours.
- **Plotted days only:** a mark on a day the chart has no point for is not drawn. A week or month bucket takes every
  annotation overlapping its days.
- **Tooltip:** the day's tooltip lists its annotations by kind, name and dates, most explanatory first. A service
  alert also shows the first 120 characters of its description and its cause and effect in words. A value the
  client has no label for reads as not stated.
- **Toggles:** one checkbox per kind present hides that kind, remembered in this browser (`localStorage` key
  `transit.annotationKindsHidden`). If the browser refuses storage, every kind stays on.
- **Missing marks:** when the read fails, or some kinds fail, a calm line under the chart says which marks are
  missing. The figures are unaffected.
- **Adding a note:** an admin who clicks a day, or presses Enter or Space on it with nothing selected, opens that
  day's notes to edit or delete, and can add a note dated that day for the route in view. A drag still brushes the
  range. Other readers see no add control.

## Naming the anomaly day

The names appear where an anomaly day is already shown: under the trend's worst day, and in Pulse's latest-day
note. There is no separate insight panel, and no model.

`explainingAnnotations` (`frontend/src/components/charts/chartAnnotations.ts`) ranks the annotations overlapping
the day:

1. a route's note or alert before the agency's;
2. then more days overlapped;
3. then the narrower span;
4. then kind order (`note`, `service_alert`, `timetable_version`, `holiday`, `weather_extreme`, `feed_outage`,
   `live_sampled_day`);
5. then start date.

At most two names are written. Past two, the clause lists the calendar instead of explaining the day.

- **Trend:** under the daily chart, for example "On the worst day, 8/6: 平和記念式典 交通規制".
- **Pulse:** when the latest day is among the period's slowest, its note ends with "On that day: …". `feed_outage`
  is left out there, because the note ranks a day only once it has judged the day fully observed.
- **Alert names:** a service alert is named by its header. When the header is missing, or the alert states neither
  cause nor effect (`UNKNOWN_*`/`OTHER_*` for both), the header tends to be a category label every alert of the feed
  shares. The first 60 characters of the description name it instead.

## In a report CSV

A report CSV (`GET /api/{agency_id}/reports/{report_type}?format=csv`) lists the period's annotations in its
preamble, after the definition line and any caveats and before the source credit. Someone citing the file then sees
the days the chart marks.

- **Read:** `_csv_annotation_rows` in `api/routers/reports.py` calls the endpoint's `read_annotations` over the
  request's `from`/`to`. It adds the route's own notes and alerts when exactly one route is selected.
- **Lead row:** gives the count and says the figures neither leave these days out nor adjust for them. Annotations
  are chosen by date alone, so the lead also says so when the request narrows the day of week, hours, service, stop
  or direction.
- **Rows:** one per annotation in date order, using the chart's tooltip sentence with ISO dates. A run of
  consecutive live-sampled days is one row. Then the rule behind each kind listed, the weather source when heavy rain
  is listed, and the kinds whose read failed.
- **Wording:** `format_annotation_footnotes` in `pipeline/query/formatter.py` writes the rows from the frontend's
  `annotations.*` locale keys (`pipeline/reports/annotation_text.py`), not from a copy. Like the definition line, the
  rows are in Japanese.
- **Cap:** past `ANNOTATION_ROWS_MAX` (50) rows, notes and alerts are kept before the automatic kinds, and one row
  counts the rest by kind.

Two monitoring lists write the same rows through `format_annotation_footnotes`. Both read one day type, so their
lead rows say the annotations are chosen by date alone.

- **Slow zones** (`GET /api/{agency_id}/segments/slow-zones?format=csv`): the agency's own annotations over the
  eight weeks the list reads. The list spans every route, so no route's notes or alerts are read, and the lead says
  so. A list the agency's arrivals cannot support carries none.
- **A transfer pair** (`GET /api/{agency_id}/transfer-pairs/{id}/reliability?format=csv`): one block per operator
  over the pair's window, each with the notes and alerts of that operator's routes on the pair.

No other "Download CSV" file carries annotations. The timetable-revision CSVs compare two timetables and read no
observed period. The council report, route report cards, pilot evaluations and the office files are frozen
(`docs/features/audience.md`).

## At a place and along a corridor

The Places screen (`/places/:placeId`) and the Corridors screen (`/corridors/:id`) list the period's annotations
under their figures, so a reader sees what qualifies them.

- **Endpoints:** `GET /api/places/{place_id}/annotations?from=&to=` and `GET /api/corridors/{id}/annotations?from=&to=`
  (`api/routers/scope_annotations.py`). Both are public and rate-limited, and clamp the range like the agency
  endpoint. An unknown place, or an unknown or inactive corridor, is a 404.
- **Operators:** each live operator with a stop at the place, or at any of the corridor's places, is read once
  through `read_annotations` (`pipeline/reports/place_annotations.py`). Its agency-wide marks are tagged with it.
- **Serving routes:** the route-scoped notes and alerts of the routes serving those stops are added. The routes come
  from `agg_stop_routes` over all time, so a route that served a stop only outside the period is included. The date
  filter still applies, so this over-includes rather than omits.
- **Holidays** are added once, with no operator (`agency_ids` empty).
- **Merging:** marks identical in every field but the operator become one item with the sorted `agency_ids`. An
  alert naming several serving routes is one item listing them in `routes`. Its `scope_id` is the route when there
  is exactly one, else null.
- **Response:** each annotation's fields plus `agency_ids` and `routes`, then `agencies` (every operator read),
  `from_date`, `to_date`, `thresholds`, `weather_attribution` and `failed`.
- **Failures:** each read has its own savepoint. A failed read is logged and listed in `failed` as
  `{agency_id, kind}`, and the request still succeeds.
- **Screen:** a plain list in date order, each row the chart's tooltip sentence. An item names its operators only
  when they are some, not all, of those read.

## Not built

- notes scoped to a place or a corridor, and alerts naming stops;
- importing public events (city events, home-game schedules).

## Where the code lives

- `pipeline/reports/annotations.py`: every kind, its rules, and the alert spans.
- `pipeline/service_alerts.py`: the Service Alerts ingest.
- `api/routers/annotations.py` and `api/routers/scope_annotations.py`: the public endpoints.
- `frontend/src/components/charts/chartAnnotations.ts`: ranking, names and the kind toggles.
- `frontend/src/components/charts/DailyChart.tsx`: drawing the marks.
