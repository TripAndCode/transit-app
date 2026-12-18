# Annotations

English | [日本語](annotations.ja.md)

The audience job ([audience.md](audience.md)): a reader sees a spike on Time's daily trend and the chart names a
likely cause beside it: holiday, timetable change, heavy rain, feed gap, operator alert or admin note.

## Kinds

One endpoint returns every kind, ordered by start date, then kind. Automatic kinds are computed when asked for
(`pipeline/reports/annotations.py`), so they need no rebuild.

- `note`: An admin's event, for the agency or one route (`annotations`).
- `service_alert`: An operator's GTFS-RT Service Alert (`service_alerts`).
- `holiday`: Japan's public holidays, by Japanese name (`jpholiday`).
- `timetable_version`: The first day a new timetable version is in force (`agg_schedule_revision_daily`).
- `weather_extreme`: Daily rainfall at or over `HEAVY_RAIN_PRECIP_MM` (20 mm) (`weather_daily_observations`).
- `feed_outage`: An archive-sourced day under `FEED_GAP_SHARE` (half) of a usual day of its day type (`agg_daily_trend`, `agg_feed_health`).
- `live_sampled_day`: Most observations came from the live path, not the collector's archive (`agg_feed_health`).

- Only notes and alerts can be route-scoped, and come back only when their route is asked for.
- Rain is the station's daily total from JMA AMeDAS readings. Exactly 20 mm is marked here but counted under
  `5-20mm` in the rain-vs-delay comparison. Snow is never marked, nor is a day with no reading.
- A feed-outage day is judged against the median of the same day type over the range and the
  `FEED_GAP_PEER_DAYS` (28) days before it, with at least `FEED_GAP_MIN_PEERS` (3) peers. A live-sampled day is neither judged nor a peer.

## API

`GET /api/{agency_id}/annotations?from=&to=[&route=CODE]` (`api/routers/annotations.py`). Public and
rate-limited. A range wider than reports allow is clamped at its start; `from` after `to` is a 422.

- Response: `annotations`, `from_date`, `to_date`, `thresholds` (so the chart can state the rules),
  `weather_attribution` (follows `Accept-Language`) and `failed_kinds`.
- Each annotation has `kind`, `start_date`, `end_date` (inclusive), `scope` (`agency` or `route`), `scope_id`,
  `title`, `body`, `value` (mm of rain, or observations as a percent of a usual day), `id` (notes only; the author
  is never returned), and `cause` and `effect` (alert enum names, else null).
- A broken kind is logged, listed in `failed_kinds` and left out.

## Manual notes

A note has a scope (`agency`, or `route` with its code in `scope_id`), start and end dates, a `title` (1–120
characters) and a `body` (up to 2,000); CHECK constraints enforce them. Admins write
through `/api/admin/annotations` ([admin-control-room.md](admin-control-room.md#annotations)). Readers are
anonymous, so a note is for any reader, never internal-only.

## Service Alerts

An agency's `alerts_url` (set by an admin, empty by default) feed is read into `service_alerts`
(`pipeline/service_alerts.py`).

- **Fetch:** the standalone poller reads each feed every `ALERTS_INTERVAL_SEC` (5 minutes) in its own thread; a
  full ingest sweep and `gtfs_pipeline.py ingest_alerts` read once. It goes through
  `pipeline.url_guard.safe_urlopen`. A non-FeedMessage body is a failed fetch and changes nothing.
- **Scope:** an alert naming routes or trips is route-scoped; trips resolve through the loaded timetable. An
  unresolved trip leaves it route-scoped with no route, drawn nowhere, never widened to the agency. An alert
  naming only the agency, a route type or a stop, or more than `MAX_ROUTE_CODES` routes, covers the agency. Text
  is taken in Japanese, else English.
- **Identity:** `alert_key` is a digest of text, cause, effect, periods and informed routes and trips, not the
  entity id, because some feeds reissue one alert under a new id every fetch. An edited alert is a new row. A
  sighting moves `last_seen`, adds its day to `seen_days` and merges routes. Rows are never deleted.
- **Gone:** a complete poll marks alerts it did not carry gone (`gone_at`); a later sighting clears it. An empty
  feed is complete. A failed fetch, or a poll cut short at `MAX_ALERTS`, marks nothing.
- **Bounds:** text is untrusted and public. It is stored as plain NFC text, the header cut at 200 characters and
  the description at 2,000, and rendered as React text nodes, never markup. Alerts, periods and routes per feed
  are capped (`MAX_ALERTS`, `MAX_PERIODS`, `MAX_ROUTE_CODES`).
- **Span** (`alert_spans`, clamped to the range): with no period, each run of consecutive days a poll carried it
  is one mark. A period is drawn on the Japan civil clock with an exclusive end, so a midnight-to-midnight period
  is one day. Once gone, no period runs past the day of `gone_at`. Identical marks collapse.

## Charts

`frontend/src/components/charts/DailyChart.tsx` draws the marks on Time's daily trend, with the route's own notes
and alerts when exactly one route is in scope.

- `timetable_version` is a full-height dotted "Schedule change" rule. Other kinds are short bars in their own lane
  below the plot, a note in the accent tone and the rest in the tertiary text tone. No alarm colours.
- A mark on a day with no plotted point is not drawn.
- The tooltip lists a day's annotations, most explanatory first. An alert shows the first 120 characters of its
  description, with cause and effect in words.
- A checkbox per kind hides it (`localStorage` `transit.annotationKindsHidden`).
- A failed read shows a calm line naming the missing marks.
- An admin who clicks a day, or presses Enter or Space on it, opens that day's notes to edit, delete or add.

## Naming the anomaly day

Under the trend's worst day and in Pulse's latest-day note, `explainingAnnotations`
(`frontend/src/components/charts/chartAnnotations.ts`) names at most two annotations overlapping the day, ranked:
route before agency, more days overlapped, narrower span, kind order (`note`, `service_alert`,
`timetable_version`, `holiday`, `weather_extreme`, `feed_outage`, `live_sampled_day`), then start date. Past two,
the clause lists the calendar.

- Pulse leaves out `feed_outage`: it ranks a day only once judged fully observed.
- An alert is named by its header, or by the first 60 characters of its description when the header is missing or
  it states neither cause nor effect (`UNKNOWN_*`/`OTHER_*`).

## In a report CSV

A report CSV (`GET /api/{agency_id}/reports/{report_type}?format=csv`) lists the period's annotations in its
preamble, before the source credit (`_csv_annotation_rows`, `api/routers/reports.py`).

- A lead row gives the count and says the figures neither leave these days out nor adjust for them. It adds that
  annotations are chosen by date alone when the request narrows day of week, hours, service, stop or direction.
- Rows are in date order in the tooltip's wording, in Japanese, with ISO dates (`format_annotation_footnotes`,
  `pipeline/query/formatter.py`), then each kind's rule, the weather source and the kinds that failed.
- Past `ANNOTATION_ROWS_MAX` (50) rows, notes and alerts stay; one row counts the rest by kind.
- Slow zones (`.../segments/slow-zones?format=csv`) carry the agency's annotations over the eight weeks read, with
  no route-scoped ones. A transfer pair's reliability CSV carries one block per operator. No other CSV does.

## At a place and along a corridor

Places (`/places/:placeId`) and Corridors (`/corridors/:id`) list the period's annotations under their figures.
`GET /api/places/{place_id}/annotations` and `GET /api/corridors/{id}/annotations`
(`api/routers/scope_annotations.py`) are public and clamp like the agency endpoint; an unknown place or
corridor is a 404.

- Each live operator with a stop there is read once (`pipeline/reports/place_annotations.py`), plus the
  route-scoped marks of routes serving those stops (`agg_stop_routes`, all time: it over-includes, never omits).
  Holidays are added once.
- Marks identical but for operator merge, with sorted `agency_ids`.
- The response adds `agencies` and `failed` (`{agency_id, kind}`); a failed read is not fatal.

Not built: notes scoped to a place or corridor, alerts naming stops, importing public events.
