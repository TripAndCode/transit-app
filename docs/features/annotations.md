# Annotations

Dated, scoped context on an agency's trend charts: what happened on a day, so a
spike reads with its likely cause beside it instead of as a mystery. It serves the
persona's question on Pulse and Time ("what changed, and why?"), and the
before/after reading a council paper makes around a dated event.

## Kinds

One endpoint returns every kind, merged and ordered by start date, then by kind:

| Kind | Source | Rule |
|---|---|---|
| `note` | `annotations` table (migration 0119) | An event an admin typed in, for the whole agency or one route. |
| `holiday` | `jpholiday` | Japan's public holidays, substitute and citizens' holidays included, by their Japanese names. |
| `timetable_version` | `agg_schedule_revision_daily` via `ScheduleDays.boundary_versions` | The first day a new timetable version is in force, by the per-day versions analyze stored. |
| `weather_extreme` | `weather_daily_observations` at the agency's `agency_weather_stations` station | Observed daily rainfall at or over `HEAVY_RAIN_PRECIP_MM` (20 mm). |
| `feed_outage` | `agg_daily_trend.samples`, with `agg_feed_health`'s source counts | An archive-sourced day observed at under `FEED_GAP_SHARE` (half) of a usual day of the same day type (the median of the other days, live-sampled days left out). |
| `live_sampled_day` | `agg_feed_health.archive_rows` / `live_rows` | Most of the day's observations came from the live path, not the collector's archive (`pipeline.clickhouse.majority_source`). |

Each automatic kind is read when it is asked for, through one reader in
`pipeline/reports/annotations.py`, and none is stored. A stored copy would have
to be rebuilt whenever its source moved: a reloaded timetable, a revised weather
observation, a rebuilt feed-health day. The `annotations` table has no kind
column, so it cannot hold one.

`timetable_version` reads the versions analyze stored for each day. A live-scan
trend's definition stamp files its days by the versions in force now
(`ScheduleDays.filed_under`), so after a timetable load or a span change the
two can name different versions until analyze reruns.

Every automatic kind covers the whole agency. A route note is returned only when
that route is asked for. The constants are:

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
    dates), `scope` (`agency` | `route`), `scope_id`, `title`, `body`, `value`
    and `id`.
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

1. a route's note before the agency's;
2. then more days overlapped;
3. then the narrower span;
4. then kind order (`note`, `timetable_version`, `holiday`, `weather_extreme`,
   `feed_outage`, `live_sampled_day`);
5. then start date.

At most two names are written, because past two a clause lists the calendar
rather than explaining the day:

- **Trend:** under the daily chart, the worst day's annotations ("On the worst
  day, 8/6: 平和記念式典 交通規制").
- **Pulse:** when the latest-day note appears (the latest day is among the
  period's slowest), it ends with "On that day: …", from the agency's
  annotations of that day. `feed_outage` is left out there: the note ranks a
  day only once it has judged the day fully observed.

The strings are client-side `t()` keys, so no server sentence (`_LOCALES`) is
involved.

## Not in this slice

These are deferred to a later slice:

- Service Alerts (GTFS-RT `alerts.pb`) ingest;
- corridor and place scope;
- notes in the CSV preamble and the council report;
- importing public events (city events, home-game schedules).
