# Places

English | [日本語](places.ja.md)

A place is one stop as a rider sees it: every operator's stop there, whatever
stop_id and spelling each operator gives it. The place screen reads it outside
any agency's scope. The methodology's section on places (事業者をまたぐ停留所（場所）,
[Places across operators](../methodology.en.md#places-across-operators)) is the
definition readers see; this page is how it is built and served.

## Tables

`stop_places (place_id, name_ja, name_en, geom)` and
`stop_place_members (place_id, agency_id, stop_id)`, migration 0117, with
`stop_place_builds` holding the digest of the inputs the rows were built from.

- **Derived.** They are built from `static_stops` and `agencies.deleted_at`
  alone by `pipeline/stop_places.py` and carry no foreign key to either: a
  static load replaces an agency's stops before the next rebuild, so a reader
  joins `static_stops` with a LEFT JOIN and a removed stop reads
  `in_timetable: false`, without a name or position.
- **Complete.** Every positioned stop of every live agency has exactly one
  member row, a single-stop place when it links to no other.
- **Stable ids.** `place_id` is the first 16 hex digits of a SHA-256 of the
  place's lowest member, `agency_id` then `stop_id` in code-point order,
  whatever the database's collation. Unchanged members give the same id on
  every rebuild.
- `name_en` is NULL: no feed's English stop names are loaded.

## The rule

`pipeline.stop_places.linked` decides whether two stops are one place;
`build_places` takes the connected components of the links. The name key
starts from `pipeline.stop_clusters.name_key_sql(across_agencies=True)`, the
heatmap's key with the agency added to an unnamed stop's, so an unnamed stop
links to nothing; a name of nothing but spaces counts as none. `place_keys` then folds the name for comparison across
operators. The heatmap's own rule, exact names within one operator, is
unchanged.

PostGIS only narrows the pairs: `_CANDIDATES_SQL` returns every pair within
the similar-name radius and every pair sharing a primary key within the
same-name radius, indexed on a geography column of a temporary table, and
`linked` decides each in Python. Containment holds one stop's names and
bracketed aliases against the other stop's names, never alias against alias,
and a bracketed platform (2番のりば) is no alias.

## When it is rebuilt

`pipeline.analyze.analyze` calls `stop_places.refresh` after its own
transaction commits, so every analyze run, the cron's and `dev_upgrade.py`'s
included, brings the places to the stops. The rebuild:

- takes a transaction-scoped advisory lock (`STOP_PLACES_LOCK_KEY`), so two
  runs never interleave;
- compares a digest of the stops, taken in the database so an unchanged run
  reads none of them, and of the module's whole source and the values it runs
  with (`rule_text`) with the last build's, and writes nothing when they
  match, so an analyze-all run rebuilds at most once and a rule change
  rebuilds without a migration;
- rewrites both tables in full in one transaction;
- is recorded as a `places` run in `pipeline_runs` whenever it rebuilds, so
  the admin board's timeline shows a rebuild that keeps failing; a refresh
  whose inputs did not move records nothing;
- leaves the last places standing when it fails, without failing the analyze
  run that has already committed.

`gtfs_pipeline.py rebuild_places [--force]` rebuilds them at once, for
example after an agency is deleted.

## API

All three are public reads, outside any agency's scope (`api/routers/places.py`).

- `GET /api/places?q=` lists up to 20 places whose name, or any of whose
  stops' names, holds the text: those served by more operators first.
  `operators` counts the operators serving each place, which its `agencies`
  names can understate when two operators share a name. `truncated` says
  whether more places matched than it lists.
- `GET /api/places/of-stop?agency_id=&stop_id=` gives an operator's stop's
  place, 404 without one. The supply map's opened stop and a route page's
  selected stop link through it.
- `GET /api/places/{place_id}/annotations?from=&to=` lists the period's annotations for the operators at the place ([annotations.md](annotations.md)).
- `GET /api/places/{place_id}?date=&day_type=&from=&to=` reads one place
  (`pipeline.reports.places.read_place`):
  - `operators`, by name: each one's planned departures per hour from its
    version in force on `date`, on its typical day of `day_type`
    (`agg_stop_supply_hourly`, read as the supply map reads it), and its
    observed figures over `from`–`to` (`agg_stop_hour_daily`), gated and
    stamped one by one;
  - `combined`: the readable operators' planned departures added per hour,
    with the average interval, the longest wait between two of the hour's
    departures with every operator's timetable times merged
    (`longest_gap_min`, null with one departure), and the operators left out
    of it. An operator whose departure times cannot be read is listed in
    `gaps_unread` with the reason, and every hour's `longest_gap_min` is then
    null;
  - no observed figure pooled across operators;
  - `members`: each stop of the place with its operator, name, position and
    `platform_code` (null where the feed leaves it empty).

An operator whose plan no day of the period can be read (a version in force
but not built, or one that cannot tell the day type) has `delivered_missing:
"unreadable"` and no planned count, never zero; `planned_trips` is the whole
period's readable plan beside the coverage plan, as on the board.

An operator's figures are withheld (`shown: false`, `reason`) when a check of
`pipeline.reports.comparability.assess` on its own data fails;
`predicted_basis` withholds nothing, as nothing here is ranked
(`pipeline.reports.places.figures_shown`).

## Screens

`/places` (search) and `/places/:placeId` are lazy pages outside the agency
routes, reached from the sidebar's Places link. The search puts the places
several operators serve in a table, their operators and stop count side by
side, and lists the rest under their one operator. A line under the box says
how many places it shows, and asks for a little more text when the search
stopped at its limit. The place's map is its own
chunk (`frontend/src/pages/places/PlaceMap.tsx`). The scope bar uses the
period and, as the day type the departures are counted for, the days: its
Days chip opens weekday / Saturday / Sunday & holiday (`day_type` in the
URL) in place of a free pick of days. Any other condition that differs from
its default shows greyed. The planned section leads, beside the chart, with the day
type's total departures, each operator's departures (operators beyond the
first three folded into "Other", as in the chart) and the date of the
timetables they are counted from, names any operator
whose timetable could not be read and so is left out of the total, and keeps
how they are counted in one closed disclosure. The observed section says its
figures cover every day of the period, whatever the day type. Above its
table, low observation coverage gets one note naming every operator it
applies to, and any other reason one note per wording, saying whose on-time %
and delay are withheld and why; their rows show a dash, and with every
operator withheld the table drops those two columns. The definition stamps
sit in one closed disclosure below it. The screen's list of stops folds one
operator's stops that read alike into one row, named by their platform
codes when each has its own and counted otherwise. A place's screen links the corridors with a point there
([corridors.md](corridors.md)), which read each operator's figures at a place
through `pipeline.reports.places.observed_at`, as this screen does.


## Places to monitor

`GET /api/network/supply/monitoring?date=&day_type=&from_hour=&to_hour=&max_gap_min=&min_departures=&compare=&format=json|csv|xlsx&lang=`
lists the places whose planned departures over a band of hours fall short
(`pipeline/reports/monitoring.py`), the methodology's 要モニタリング地点一覧
([Places to monitor](../methodology.en.md#places-to-monitor)). The supply map (Compare →
Planned departures) links its Excel and CSV downloads for the map's date,
day type and band.

- **Read.** `read_supply_day` reads every member stop's hours on the day type
  from each operator's version in force on the date in one query
  (`_PLACES_SQL`), whatever the band and thresholds, folds each place's
  stops per hour (`fold`), and is cached like the supply map, so a change of
  band or threshold reads nothing again. The cache is also keyed on
  `stop_place_builds.built_at`: a places rebuild moves no aggregate's build
  and may run in another process, so no eviction would reach it. A
  comparison date is a second read of the same shape. The merge and the
  file build run off the event loop.
- **Stops counted.** Only a stop the version departs from on some day type,
  as on the map: a terminus departs nothing on any day.
- **Combined gap.** `fold` merges the stops' hourly cells and `band_of`
  reads a band from them. Gaps at the
  band's edges and between hours are exact; inside an hour where several
  stops depart more than twice, only a bound under an hour is known. Hence
  `max_gap_min` is at least `MIN_GAP_THRESHOLD_MIN` (60), and a gap the
  cells cannot pin down is `null`.
- **Excluded operators.** An operator not `ok` for the date
  (`AgencyStatus`) is named in the place's `excluded` and on the workbook's
  timetables sheet. A place its readable operators would list is `unknown`,
  since the excluded operator's departures could clear it; one they clear
  stays clear. A place every operator of which is excluded is left to that
  sheet.
- **Bounds.** `max_gap_min` from 60 to under the band's length;
  `min_departures` from 0 (off) to 12, default 2.
- **Layout.** `pipeline/reports/monitoring_layout.py` holds the field
  registry, the default columns and the labels: the ministry publishes no
  column layout for this list, so it is the app's own.
  `layout=kotsu_kuhaku_monitoring`, or any monitoring preset, lays the list
  out in that preset's columns instead
  ([office-exports.md](office-exports.md)). The workbook and CSV go through
  `api.office_files` (formula-safe, numbers numeric, unknowns empty) with
  every read operator's data credit. No municipality column: the app holds
  no administrative boundaries.
