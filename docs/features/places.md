# Places

English | [日本語](places.ja.md)

Audience job: see one stop as a rider does, across every operator that serves it. A place is every operator's stop at
one spot, whatever stop_id and spelling each uses. The definition, including the linking rule, is the methodology's
[Places across operators](../methodology.en.md#places-across-operators). This page covers building, serving and showing places, and the places-to-monitor list.

## Tables and rebuild

`stop_places`, `stop_place_members (place_id, agency_id, stop_id)` and `stop_place_builds` are derived by
`pipeline/stop_places.py` from `static_stops` and `agencies.deleted_at` alone, with no foreign keys. `linked` decides
each pair and `build_places` takes connected components.

- **Complete.** Every positioned stop of every live agency has exactly one member row.
- **Left join.** Readers LEFT JOIN `static_stops`; a stop removed since the last rebuild reads `in_timetable: false`.
- **Stable ids.** `place_id` is the first 16 hex digits of a SHA-256 of the place's lowest member (`agency_id`, then
  `stop_id`, in code-point order).
- `name_en` is NULL: no English stop names are loaded.
- **Rebuild.** `analyze` calls `stop_places.refresh` after it commits. A digest of the stops and the module's source
  and settings decides whether anything is written; a failure never fails analyze.
  `gtfs_pipeline.py rebuild_places [--force]` rebuilds now.

## API

Public, outside any agency's scope (`api/routers/places.py`):

- `GET /api/places?q=` lists up to 20 places matching the text, most operators first; `truncated` flags more.
- `GET /api/places/of-stop?agency_id=&stop_id=` returns a stop's place, or 404.
- `GET /api/places/{place_id}?date=&day_type=&from=&to=` (`read_place` in `pipeline/reports/places.py`) returns
  `operators`, each with planned departures per hour (typical day of `day_type` in the version in force on `date`) and
  observed figures over `from`–`to`, each gated and stamped on its own. `combined` adds the readable operators'
  planned departures per hour, the average interval and `longest_gap_min` (null while any operator's times are in
  `gaps_unread`). `members` lists the stops. No observed figure is pooled.
- `GET /api/places/{place_id}/annotations?from=&to=` ([annotations.md](annotations.md)), in
  `api/routers/scope_annotations.py`.

Two contracts hold for every operator. A plan that cannot be read on any day gives `delivered_missing: "unreadable"`
and no planned count, never zero. Figures are withheld (`shown: false`, `reason`) when a comparability check on its own
data fails (`figures_shown`); the predicted-basis check withholds nothing, because nothing here is ranked.

## Screens

`/places` and `/places/:placeId` are lazy pages outside the agency routes, opened from the sidebar.

- **Search** lists places several operators serve first.
- **Scope.** The Days chip sets `day_type`: weekday, Saturday, or Sunday & holiday.
- **Observed figures** cover every day of the period; a withheld operator shows a dash and why.
- **Corridors** with a point at the place are linked ([corridors.md](corridors.md)).

## Places to monitor

`GET /api/network/supply/monitoring` lists the places whose planned departures fall short over a band of hours
(`pipeline/reports/monitoring.py`), as `json`, `csv` or `xlsx`. Its query is `date`, `day_type`, `from_hour`,
`to_hour`, `max_gap_min`, `min_departures`, `compare`, `format` and `lang`. The definition is the methodology's
[Places to monitor](../methodology.en.md#places-to-monitor). The supply map links its downloads.

- **One read per day.** `read_supply_day` reads every member stop's hours once, whatever the band and thresholds.
- **Combined gap.** Gaps at the band's edges and between hours are exact, as is a gap inside an hour where one stop
  departs or no stop departs more than twice. Otherwise only a bound under an hour is known, so `max_gap_min` is at
  least 60 (`MIN_GAP_THRESHOLD_MIN`) and an unpinned gap is `null`.
- **Excluded operators** are named in `excluded`. A place its readable operators would list becomes `unknown`.
- **Bounds.** `max_gap_min` 60 to under the band's length; `min_departures` 0 (off) to 12, default 2.
- **Layout.** `pipeline/reports/monitoring_layout.py` holds the app's own columns, since the ministry publishes none. A
  preset such as `kotsu_kuhaku_monitoring` uses its own ([office-exports.md](office-exports.md)).

## Where the code lives

`pipeline/stop_places.py`, `pipeline/reports/places.py`, `pipeline/reports/monitoring.py`, `api/routers/places.py`,
`frontend/src/pages/places/`.
