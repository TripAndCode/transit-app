# Places

English | [日本語](places.ja.md)

A place is one stop as a rider sees it: every operator's stop there, whatever
stop_id and spelling each operator uses. This page covers how places are built,
served and shown, and the places-to-monitor list built on them. The definition
readers see, including the linking rule, is the methodology's
[Places across operators](../methodology.en.md#places-across-operators).

## Tables

`stop_places (place_id, name_ja, name_en, geom)` holds the places and
`stop_place_members (place_id, agency_id, stop_id)` their stops.
`stop_place_builds` keeps the digest of the inputs the rows were built from.

- **Derived.** `pipeline/stop_places.py` builds them from `static_stops` and
  `agencies.deleted_at` alone. They have no foreign key to either.
- **Read with a LEFT JOIN.** A static load replaces an agency's stops before the
  next rebuild. So a reader joins `static_stops` with a LEFT JOIN, and a removed
  stop reads `in_timetable: false`, with no name or position.
- **Complete.** Every positioned stop of every live agency has exactly one
  member row. A stop that links to no other is a place of its own.
- **Stable ids.** `place_id` is the first 16 hex digits of a SHA-256 of the
  place's lowest member, by `agency_id` then `stop_id` in code-point order. The
  database's collation plays no part. Unchanged members give the same id on
  every rebuild.
- `name_en` is NULL, since no feed's English stop names are loaded.

## The rule

`linked` in `pipeline/stop_places.py` decides whether two stops are one place,
and `build_places` takes the connected components of the links.

- The name key starts from `name_key_sql(across_agencies=True)` in
  `pipeline/stop_clusters.py`. An unnamed stop, or one named only with spaces,
  gets a key unique to it and links to nothing. `place_keys` then folds the name
  for comparison across operators.
- The heatmap keeps its own rule: exact names within one operator.
- PostGIS only narrows the pairs. `_CANDIDATES_SQL` returns every pair inside
  the two radii, and `linked` decides each pair in Python.
- Containment holds one stop's names and bracketed aliases against the other
  stop's names, never alias against alias. A bracketed platform such as
  2番のりば is not an alias.

## When it is rebuilt

`pipeline.analyze.analyze` calls `stop_places.refresh` after its own transaction
commits. So every analyze run, the cron's and `dev_upgrade.py`'s included,
keeps places in step with the stops. The rebuild:

- takes a transaction-scoped advisory lock (`STOP_PLACES_LOCK_KEY`), so two runs
  never interleave;
- compares a digest of the stops and of the module's source and settings
  (`rule_text`) with the last build's. The stops' digest is taken in the
  database, so an unchanged run reads no stops. When the digests match it writes
  nothing. So analyze-all rebuilds at most once, and a rule change rebuilds
  without a migration;
- rewrites both tables in full, in one transaction;
- records a `places` run in `pipeline_runs` when it rebuilds, so the admin board
  shows a rebuild that keeps failing. A refresh with unchanged inputs records
  nothing;
- leaves the last places in place when it fails, and never fails the analyze run
  that has already committed.

`gtfs_pipeline.py rebuild_places [--force]` rebuilds at once, for example after
an agency is deleted.

## API

All four reads are public and outside any agency's scope. The first three live
in `api/routers/places.py`, the annotations read in
`api/routers/scope_annotations.py`.

- `GET /api/places?q=` lists up to 20 places whose name, or any of whose stops'
  names, contains the text. Places served by more operators come first.
  `operators` counts the operators at each place. Its `agencies` names can be
  fewer, when two operators share a name. `truncated` says more places matched.
- `GET /api/places/of-stop?agency_id=&stop_id=` returns an operator's stop's
  place, or 404. The supply map and the route page link stops through it.
- `GET /api/places/{place_id}?date=&day_type=&from=&to=` reads one place
  (`read_place` in `pipeline/reports/places.py`):
  - `operators`, by name. Planned departures come from `agg_stop_supply_hourly`
    and observed figures from `agg_stop_hour_daily`. Each has its planned departures per hour, from its
    timetable version in force on `date` on its typical day of `day_type`, and
    its observed figures over `from`–`to`. Each is gated and stamped on its own.
  - `combined`: the readable operators' planned departures added per hour, the
    average interval, and the longest wait with every operator's times merged
    (`longest_gap_min`). An operator whose departure times cannot be read is
    listed in `gaps_unread` with the reason, and every hour's `longest_gap_min`
    is then null.
  - `members`: each stop with its operator, name, position and `platform_code`.
  - No observed figure is pooled across operators.
- `GET /api/places/{place_id}/annotations?from=&to=` lists the period's
  annotations for the operators at the place ([annotations.md](annotations.md)).

Two contracts hold for every operator:

- An operator whose plan cannot be read on any day of the period has
  `delivered_missing: "unreadable"` and no planned count, never zero. `planned_trips` is the whole period's readable
  plan, beside the coverage plan (`coverage_planned_trips`).
- An operator's figures are withheld (`shown: false`, `reason`) when a
  comparability check on its own data fails (`figures_shown`). The
  predicted-basis check withholds nothing, because nothing here is ranked.

## Screens

`/places` and `/places/:placeId` are lazy pages outside the agency routes,
opened from the sidebar's Places link. The place's map is a separate chunk
(`PlaceMap.tsx`).

- **Search.** Places several operators serve come first, in a table. The rest
  are listed under their one operator. When the search stops at its limit, the
  page asks for a little more text.
- **Scope.** The scope bar uses the period and a day type. The Days chip offers
  weekday, Saturday and Sunday & holiday (`day_type` in the URL) instead of
  free days. Any other condition that differs from its default shows greyed.
- **Planned departures.** The total for the day type leads, then each operator.
  Operators beyond the first three fold into "Other". An operator whose
  timetable could not be read is named and left out of the total.
- **Observed figures.** They cover every day of the period, whatever the day
  type. A withheld operator's row shows a dash, with a note saying why. When
  every operator is withheld, the on-time and delay columns are dropped.
- **Stops.** One operator's stops that read alike share one row, named by their
  platform codes when each has one.
- **Corridors.** A place links the corridors with a point there
  ([corridors.md](corridors.md)). They read each operator's figures through the
  same `observed_at`.

## Places to monitor

`GET /api/network/supply/monitoring` lists the places whose planned departures
fall short over a band of hours (`pipeline/reports/monitoring.py`). Its query is
`date`, `day_type`, `from_hour`, `to_hour`, `max_gap_min`, `min_departures`,
`compare`, `format` (`json`, `csv` or `xlsx`) and `lang`. The
definition is the methodology's
[Places to monitor](../methodology.en.md#places-to-monitor). The supply map
links its Excel and CSV downloads for the map's date, day type and band.

- **One read per day.** `read_supply_day` reads every member stop's hours from
  each operator's version in force, in one query, whatever the band and
  thresholds. A change of band or threshold reads nothing again. The cache is
  also keyed on `stop_place_builds.built_at`, because a places rebuild moves no
  aggregate and may run in another process. A comparison date is a second read
  of the same shape.
- **Stops counted.** Only stops the version departs from on some day type. A
  terminus departs nothing.
- **Combined gap.** Gaps at the band's edges and between hours are exact. So is
  a gap inside an hour where one stop departs, or where no stop departs more
  than twice. Otherwise only a bound under an hour is known. So `max_gap_min` is
  at least 60 (`MIN_GAP_THRESHOLD_MIN`), and a gap the hourly cells cannot pin
  down is `null`.
- **Excluded operators.** An operator not `ok` for the date is named in the
  place's `excluded` and on the workbook's timetables sheet. A place its
  readable operators would list becomes `unknown`, since the excluded
  operator's departures could clear it. A place they already clear stays clear.
- **Bounds.** `max_gap_min` runs from 60 to under the band's length.
  `min_departures` runs from 0, which is off, to 12, with a default of 2.
- **Layout.** `pipeline/reports/monitoring_layout.py` holds the fields, default
  columns and labels. The ministry publishes no column layout for this list, so
  it is the app's own. A monitoring preset such as `kotsu_kuhaku_monitoring` uses its
  own columns instead ([office-exports.md](office-exports.md)). Files go through
  `api/office_files.py` with every read operator's data credit. There is no
  municipality column, because the app holds no administrative boundaries.

## Where the code lives

- `pipeline/stop_places.py`: the linking rule, the build and the refresh.
- `pipeline/reports/places.py`: search and the place read.
- `api/routers/places.py`: the place endpoints.
- `pipeline/reports/monitoring.py` and `monitoring_layout.py`: places to monitor.
- `frontend/src/pages/places/`: the search and place screens.
