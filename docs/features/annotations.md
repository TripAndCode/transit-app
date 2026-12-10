# Annotations

Dated, scoped context on an agency's trend charts: what happened on a day, so a
spike reads with its likely cause beside it instead of as a mystery. It serves the
reader's question on Pulse and Time ("what changed, and why?"), and any
before/after reading around a dated event.

## Kinds

One endpoint returns every kind, merged and ordered by start date, then by kind:

| Kind | Source | Rule |
|---|---|---|
| `note` | `annotations` table (migration 0119) | An event an admin typed in, for the whole agency or one route. |
| `service_alert` | `service_alerts` table (migration 0120) | A GTFS-RT Service Alert the operator published, for the agency or the routes it names (Service Alerts, below). |
| `holiday` | `jpholiday` | Japan's public holidays, substitute and citizens' holidays included, by their Japanese names. |
| `timetable_version` | `agg_schedule_revision_daily` via `ScheduleDays.boundary_versions` | The first day a new timetable version is in force, by the per-day versions analyze stored. |
| `weather_extreme` | `weather_daily_observations` at the agency's `agency_weather_stations` station | Observed daily rainfall at or over `HEAVY_RAIN_PRECIP_MM` (20 mm). |
| `feed_outage` | `agg_daily_trend.samples`, with `agg_feed_health`'s source counts | An archive-sourced day observed at under `FEED_GAP_SHARE` (half) of a usual day of the same day type (the median of the other days, live-sampled days left out). |
| `live_sampled_day` | `agg_feed_health.archive_rows` / `live_rows` | Most of the day's observations came from the live path, not the collector's archive (`pipeline.clickhouse.majority_source`). |

Each automatic kind other than `service_alert` is read when it is asked for,
through one reader in `pipeline/reports/annotations.py`, and none is stored.
A Service Alert is stored because the feed forgets it: once an alert leaves
the feed nothing else holds it, so its row is the only record. Its marks are
still built at read time from that row. A stored copy would have
to be rebuilt whenever its source moved: a reloaded timetable, a revised weather
observation, a rebuilt feed-health day. The `annotations` table has no kind
column, so it cannot hold one.

`timetable_version` reads the versions analyze stored for each day. A live-scan
trend's definition stamp files its days by the versions in force now
(`ScheduleDays.filed_under`), so after a timetable load or a span change the
two can name different versions until analyze reruns.

Every automatic kind but `service_alert` covers the whole agency. A route note,
or an alert scoped to routes, is returned only when one of its routes is asked
for. The constants are:

- **Heavy rain:** 20 mm or more in the day, from the JMA AMeDAS daily totals
  aggregated here (`pipeline.weather`). The rain-vs-delay comparison's heaviest
  bucket (`20mm+`) starts just above it, so a day of exactly 20 mm is marked but
  counted there under `5-20mm`. The observations hold no
  snowfall, so snow is not marked. A day the station did not observe (NULL
  precipitation) is not a dry day, and it is not marked. Any weather mark
  carries the source's attribution (`weather_attribution`).
- **Feed outage:**
  - A day's observations are counted as Pulse counts them: the deduplicated
    stop events of `agg_daily_trend`, every route and service pooled.
  - A live-sampled day is sparse by how it was collected, not because
    collection failed. It is neither judged nor counted as a usual day; it
    carries `live_sampled_day` instead. A day with no source
    recorded counts as a usual day but is not itself judged, since nothing says
    how it was collected.
  - The usual day is looked for over the range plus the `FEED_GAP_PEER_DAYS`
    (28) days before it, among days of the same day type
    (`pipeline.day_types.load_day_types`, the agency's calendar).
  - A day needs at least `FEED_GAP_MIN_PEERS` (3) such peers before anything is
    claimed.
  - A day with no observation at all has no point on the chart, so it is not
    marked.
  - The monthly outage minutes of the feed-quality scorecard are read from poll
    instants per month and are not split by day. This per-day rule is what a
    chart can place.
  - Pulse's latest-day note judges "collected only in part" against its own
    period's days, so it never names this kind for the day it ranks (see
    Naming the anomaly day).

## API

`GET /api/{agency_id}/annotations?from=YYYY-MM-DD&to=YYYY-MM-DD[&route=CODE]`
(`api/routers/annotations.py`):

- **Access:** public and rate-limited, like the charts. A range wider than the
  reports allow is clamped at its start, and `from` after `to` is a 422.
- **Response:** `{annotations, from_date, to_date, thresholds, weather_attribution, failed_kinds}`.
  - Each annotation has `kind`, `start_date`, `end_date` (inclusive service
    dates), `scope` (`agency` | `route`), `scope_id`, `title`, `body`, `value`,
    `id`, `cause` and `effect`.
  - `cause` and `effect` are a service alert's GTFS-RT `Alert.Cause` and
    `Alert.Effect` enum names (`UNKNOWN_CAUSE`, `DETOUR`, …), null for every
    other kind; the client turns them into words.
  - `value` holds the figure the kind was judged on: millimetres of rain, or the
    day's observations as a percent of a usual day.
  - `id` is set for notes only. A note's author is not returned.
  - `thresholds` carries the heavy-rain and feed-gap rules, so the chart can
    state them.
  - `failed_kinds` names the kinds whose read failed. Each kind is read in its
    own savepoint; a failed one is logged and left out, and the rest are still
    returned, so one broken source cannot take the others down.
- **Language:** the response is localized, because the weather attribution
  follows `Accept-Language`. The client fetches it through `useLocalizedQuery`.

Admins write notes through `/api/admin/annotations`
([admin-control-room.md](admin-control-room.md)).

## Manual notes

- **Columns:** `annotations` holds `agency_id`, `scope` (`agency` | `route`),
  `scope_id` (the route code, or null for the agency), `start_date`,
  `end_date`, `title` (1–120 characters), `body` (up to 2,000), `created_by`,
  `created_at` and `updated_at`.
- **Checks:** CHECK constraints enforce the scope pairing, the date order and the
  lengths. The API additionally checks that the agency is live and that the
  route is the agency's: in its loaded timetable or in its observations of the
  last 400 days. A PATCH that keeps its route is not checked again.
- **Visibility:** readers are anonymous, so every note is shown to everyone with
  the agency's charts, and only admins write them. A note is prose for any
  reader, never internal-only content. The note form says so.

## Service Alerts

An agency's GTFS-RT Service Alerts feed, when it has one, is read into
`service_alerts` and shown as `service_alert` marks.

- **Source:** the agency's `alerts_url` (migration 0120), set by an admin on the
  agencies page ([admin-control-room.md](admin-control-room.md)). It is empty
  unless an admin sets it; nothing in the code names an operator's URL. The
  Hiroshima operators' alerts feeds sit beside their TripUpdates feeds, as
  `…/realtime/<n>/alerts.bin` on the same host.
- **Ingest:** `pipeline/service_alerts.py`.
  - The standalone poller reads every agency's feed every
    `ALERTS_INTERVAL_SEC` (5 minutes), on its own thread and connection, so an
    alerts fetch that fails or hangs never holds up a TripUpdates poll.
  - The cron poke reads them once per poke, after its lock is released.
  - `gtfs_pipeline.py ingest_alerts` reads them once, for any other scheduler.
  - A deployment without the poller sees an alert only when one of those runs
    while the alert is in the feed.
- **Fetch:** through `pipeline.url_guard.safe_urlopen`: http(s) only, every
  redirect hop vetted, the body capped at `ALERTS_MAX_BYTES`, the whole fetch
  within a deadline. A body that is not a FeedMessage (an error page) is a
  failed fetch and changes nothing.
- **Gone:** a complete poll marks the agency's alerts it did not carry as gone
  (`gone_at`, the first such poll), and a later sighting clears the mark. A
  poll is stamped when its fetch starts, so a slow run overlapping a faster
  one never marks gone an alert the faster run saw after it, nor clears a
  mark a later poll set. An
  empty feed is a complete poll, so it marks every alert gone. A failed fetch
  marks nothing, and neither does a poll cut short at `MAX_ALERTS`, which the
  run's outcome reports as truncated.
- **Parsing:** each Alert entity's id, `active_period`s, cause, effect,
  `header_text` and `description_text` (Japanese, else English, else the first
  translation) and `informed_entity`. Deleted entities are skipped.
- **Scope:**
  - An alert whose informed entities name a route (`route_id`, or a trip's
    `route_id`) or a trip (`trip_id`) is route-scoped. Its trips are resolved
    to their routes in the agency's loaded timetable (`static_trips`), and
    every route through the route-code rule (`pipeline.route_catalog`).
  - Hiroshima's feeds name each trip, one alert per trip, so the trip lookup
    is what scopes their alerts.
  - A trip the timetable lacks resolves to nothing: the alert stays
    route-scoped with no route and is shown nowhere, rather than being widened
    to the agency. A later sighting, after a timetable load, resolves it.
  - An alert resolving to more than `MAX_ROUTE_CODES` routes, on one sighting
    or over several, covers the agency instead.
  - An alert naming only the agency, a route type or a stop covers the agency.
- **Identity:** an alert is keyed by what it says (`alert_key`: a digest of
  its text, cause, effect, periods and informed routes and trips), not by its
  entity id. Hiroshima's feeds carry the same alert under a new entity id
  from one fetch to the next, so an id key would add a row per alert per
  poll. An edited alert becomes a new row; `entity_id` keeps the id last seen.
- **History:** every sighting moves `last_seen`, adds its day in Japan to
  `seen_days` (the newest `MAX_SEEN_DAYS`, 366, kept) and merges the routes it
  resolves into those found before, so a timetable rollover that retires some
  of the alert's trips keeps their routes. `first_seen` stays. An alert that
  leaves the feed keeps its row, and the ingest never deletes one. All of a
  poll's alerts are upserted in one transaction.
- **Reach:** `reach_to` is the latest instant an alert can be drawn on: its
  latest period end, or, with no period or an open end, the later of that and
  its last sighting. A range read skips by it, through its index, the alerts
  that ended before the range.
- **Bounds:** the text is untrusted and public, so it is stored as plain text:
  invalid UTF-8 replaced; normalized to NFC; control, format (but the
  zero-width joiners) and line/paragraph-separator characters replaced by a
  space; whitespace collapsed; the header cut at 200 characters and the
  description at 2,000, before any character whose combining marks or joined
  characters the cut would split off. A
  feed is read for at most `MAX_ALERTS` alerts, each with at most
  `MAX_PERIODS` periods and `MAX_ROUTE_CODES` routes. The table's CHECK
  constraints hold the same lengths. The client renders the text as React
  text nodes, never as markup.
- **Span** (`alert_spans`), clamped to the requested range:
  - An alert with no period is drawn on each run of consecutive days a poll
    carried it, so one posted again after leaving the feed is two marks, not
    one span over the days it was absent. The runs follow the days a poll ran:
    a day no poll ran (the poller down, or only cron pokes on other days)
    splits a run there.
  - An alert with periods is drawn as each period states. Periods are read on
    the civil clock in Japan, not by service day: operators publish whole days
    from one midnight to the next, which the 04:00 cutover would file under
    the day before. The end is exclusive, so such a period is one day.
  - An open start runs from the first day seen and an open end to the last.
  - Once the alert is gone, no stated period runs past the day of the poll
    that first found it missing (`gone_at`), so an alert withdrawn early, or
    edited into a new alert, is not drawn to its old stated end; a period
    that would then end before it starts is not drawn. The clamp is the day
    it was found missing, not the last day it was seen, because polls can be
    a day apart and the alert may have stood for most of that day: an early
    withdrawal is over-drawn by at most the gap between polls, and never past
    its stated period.
- **Collapse:** marks saying the same thing (header, description, cause,
  effect, scope) over the same days collapse into one, since a feed that names
  each trip repeats one notice per trip.

## Charts

`frontend/src/components/charts/DailyChart.tsx` draws them on Time's trend
(`TrendBlock` in `AnalysisTab.tsx`):

- **Scope:** the trend asks for the scope's period, and for the route's notes
  when exactly one route is in scope. A route's own daily chart is this trend
  filtered to the route, which its page links to.
- **Marks:**
  - `timetable_version` is a full-height dotted "Schedule change" rule.
  - Every other kind is a short bar in its own lane between the plot and the
    date labels, one bar per run of days.
  - A note takes the accent tone, and the other kinds take the tertiary text
    tone. No alarm colours.
  - A service alert's hover gives its header, the first 120 characters of its
    description, and its cause and effect in words
    (`annotations.alert_cause.*`, `annotations.alert_effect.*`; a value the
    client has no label for reads as not stated), so notices sharing one
    header read apart.
  - In the worst-day and Pulse sentences (Naming the anomaly day) a service
    alert is named by its header, unless the header is missing or the alert
    states neither cause nor effect (`UNKNOWN_*`/`OTHER_*` for both). Then the
    header is a category label every alert of the feed shares (Hiroshima's
    「お知らせ（広電）」), so the first 60 characters of the description name
    it.
- **Plotted days only:** an annotation on a day the chart has no point for is
  not drawn. A week or month bucket takes every annotation overlapping its days.
- **Hover:** the day's tooltip lists its annotations by kind, name and dates,
  most explanatory first.
- **Toggles:** one checkbox per kind present switches it off, remembered in this
  browser (`localStorage` key `transit.annotationKindsHidden`, read through
  `utils/safeStorage`). A refused store leaves every kind on.
- **Unavailable marks:** when the read fails, or some kinds failed, a calm line
  under the chart says which marks are missing; the figures are unaffected.
- **Adding a note:** an admin who clicks a day, or presses Enter or Space on it
  with no selection, opens `AnnotationNotePanel`. It lists that day's notes for editing
  or deletion, and adds a note dated that day and scoped to the route in view.
  A drag still brushes the range. Non-admins get no add affordance.

## Naming the anomaly day

There is no separate insight panel: the names appear where an anomaly day is
already shown, on the trend's worst day and in Pulse's latest-day note.

Deterministic, with no model. `explainingAnnotations`
(`frontend/src/components/charts/chartAnnotations.ts`) ranks the annotations
overlapping a window in this order:

1. a route's note or alert before the agency's;
2. then more days overlapped;
3. then the narrower span;
4. then kind order (`note`, `service_alert`, `timetable_version`, `holiday`,
   `weather_extreme`, `feed_outage`, `live_sampled_day`);
5. then start date.

At most two names are written, because past two a clause lists the calendar
rather than explaining the day:

- **Trend:** under the daily chart, the worst day's annotations ("On the worst
  day, 8/6: 平和記念式典 交通規制").
- **Pulse:** when the latest-day note appears (the latest day is among the
  period's slowest), it ends with "On that day: …", from the agency's
  annotations of that day. `feed_outage` is left out there: the note ranks a
  day only once it has judged the day fully observed. An agency-wide service
  alert is named there like any other kind.

The strings are client-side `t()` keys, so no server sentence (`_LOCALES`) is
involved.

## In a report CSV

A report CSV (`GET /api/{agency_id}/reports/{report_type}?format=csv`) lists
the period's annotations in its preamble, after the definition line and any
caveats and before the source credit. A reader citing the file then sees the
days the chart marks. `api/routers/reports.py`'s `_csv_annotation_rows` reads
them and `pipeline/query/formatter.py`'s `format_annotation_footnotes` writes
the rows.

- **Read:** the same `read_annotations` as the endpoint, over the request's
  `from`/`to`, with the route's own notes and alerts when exactly one route is
  selected. Annotations are chosen by date alone, so the lead row says so when
  the request also narrows the day of week, hours, service, stop or direction.
- **Rows:** a lead row gives the count and says the figures neither leave
  these days out nor adjust for them. Then one row per annotation in date
  order, the chart's hover sentence with ISO dates; a run of consecutive
  live-sampled days is one row. Then the rule behind each kind listed, the
  weather source when heavy rain is listed, and the kinds whose read failed.
- **Wording:** the names and sentences are the chart's, read from the
  frontend's `annotations.*` locale keys (`pipeline/reports/annotation_text.py`
  through `pipeline/frontend_locales.py`), not copied. Like the definition
  line, the rows are in Japanese; the credit stays the one row in the UI's
  language.
- **Cap:** past `ANNOTATION_ROWS_MAX` (50) rows, notes and alerts are kept
  before the automatic kinds, and one row names the rest by count and kind.
- **The council report** gains none, in its CSV or its print: it is frozen
  (`docs/features/audience.md`).

Two other monitoring lists write the same rows in their preambles through
`format_annotation_footnotes`, after their own description lines and before
the source credit:

- **Slow zones** (`GET /api/{agency_id}/segments/slow-zones?format=csv`,
  `api/routers/segments.py`): the agency's own annotations over the eight
  weeks the list reads, Monday of the first to Sunday of the last. The list
  spans every route, so no route's notes or alerts are read, and the lead says
  so. A list the agency's arrivals cannot support carries none.
- **A transfer pair** (`GET /api/{agency_id}/transfer-pairs/{id}/reliability?format=csv`,
  `api/routers/transfers.py`): over the pair's window, one block per operator,
  each with the notes and alerts of that operator's routes on the pair. A
  block's lead names its operator when the pair spans two. An operator running
  both sides is read once per route, and a row both reads return is written
  once.

Both lists read one day type (and the slow zones one band of hours), so their
lead rows say the annotations are chosen by date alone.

The other "Download CSV" files carry none. The timetable-revision CSVs
(`/timetable-revisions/diff` and `/new-gaps`) compare two timetables and read
no observed period. Route report cards, pilot evaluations and the office files,
the route workbook (xlsx) and the places-to-monitor list among them, are frozen
(`docs/features/audience.md`, `docs/features/office-exports.md`).

## At a place and along a corridor

The place screen (`/places/:placeId`) and the corridor screen (`/corridors/:id`)
list the period's annotations under their observed figures, so a reader sees what
qualifies them (`ScopedAnnotations`).

- **Endpoints:** `GET /api/places/{place_id}/annotations?from=&to=` and
  `GET /api/corridors/{id}/annotations?from=&to=` (`api/routers/scope_annotations.py`).
  Both are public and rate-limited; the range is clamped exactly as the agency
  endpoint clamps it (`clamp_annotation_range`). An unknown place, and an unknown
  or inactive corridor, are 404. A corridor's stops are its resolved places'
  members, read in one snapshot with the corridor row.
- **Operators:** the live operators with a stop at the place, or at any of the
  corridor's places, are each read once through `read_annotations`
  (`pipeline/reports/place_annotations.py`), so their feed outages, timetable
  changes, live-sampled days, heavy-rain days and agency-wide notes and alerts
  are tagged with the operator.
- **Serving routes:** the route-scoped notes and alerts of the routes serving the
  operator's stops are added. The routes come from `agg_stop_routes`, observed
  over all time, so a route that served a stop only outside the period is
  included; the date filter still applies, so this over-includes rather than
  omits. An alert naming several serving routes is one mark carrying them all in
  `routes`; its `scope_id` is the route when exactly one, else null.
- **Holidays** are added once with no operator (`agency_ids` empty).
- **Merging:** marks identical in every field but the operator are one item with
  the sorted `agency_ids`, so two operators sharing a rain day read as one; two
  different values stay two items, each with its operator.
- **Response:** `annotations` (each annotation's fields plus `agency_ids` and
  `routes`), `agencies` (every operator read, by name), `from_date`, `to_date`,
  `thresholds`, `weather_attribution` and `failed`.
- **Failures:** each read has its own savepoint. A failed one is logged and
  named in `failed` as `{agency_id, kind}`; the request still succeeds.
- **Screen:** a plain list in date order, each row the chart's hover sentence.
  An item names its operators only when they are some, not all, of those read,
  and its routes when it has any. A calm line names the missing kinds per
  operator.

## Not in this slice

These are deferred to a later slice:

- notes scoped to a place or a corridor, and alerts naming stops;
- importing public events (city events, home-game schedules).
