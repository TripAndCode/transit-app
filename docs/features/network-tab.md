# Agencies board

English | [日本語](network-tab.ja.md)

The agencies board compares every agency over one period. It ranks only the agencies whose coverage, data volume
and kind of figures can defend a ranking, and lists the rest by name with the reason they are not ranked.

Every figure the board holds today is a feed's predicted delay, and the gate never ranks those. So the board lists
every agency unranked until a basis built from observed passages exists.

## How a user reaches it

- **Route:** Compare ▸ Agencies, `/agencies/:agencyId/compare?by=agencies`. `frontend/src/tabs/CompareTab.tsx`
  switches on `by`. `by=agencies` renders `frontend/src/tabs/NetworkTab.tsx`, and any other value renders the
  `compare_ranking` report.
- **Old URLs:** the old network and analysis-compare URLs redirect here (`frontend/src/main.tsx`,
  `frontend/src/routes/legacyRedirects.tsx`).
- **Period only:** the endpoint reads only the scope's `from`/`to`, and its `scope_applied` says so. Day of week,
  service, time band, route, stop, direction and tolerance do not change the figures. The scope bar greys them out
  and keeps them in the URL for the screens that use them.

## What the board shows

- **Ranked cards:** one card per agency with an observation in the period. The comparable agencies come first,
  worst average delay first, with agencies whose data stopped placed after the current ones.
- **Not ranked:** under a "Not ranked" divider, the other agencies in name order (the agency picker's Japanese
  collation). Each card gives its reason in words beside the figure and threshold it missed, for example
  "Observation coverage 41.0% (below 70%)". The API returns rows in `agency_id` order, never by delay; the client
  sorts.
- **No data:** an agency with no observation in the period gets no card. One line after the list names them all,
  each linking to its Live view.
- **Basis line:** under the list, the number of agencies with figures, the observations they rest on (the sum of
  their `samples`), the period, and the ranking conditions once.
- **Stopped:** the agency picker's rule (`hasStopped` in `frontend/src/components/agencyDirectory.ts`). A row whose
  `data_to` trails the board's newest `data_to` by three days or more reads "No updates after <date>".
- **Agency link:** a card's name opens that agency's Live view. It carries only the scope parameters the URL states
  outright, so a default period keeps rolling, and never `routes` or `stop`, which name one agency's codes.
- **Highlight:** the agency in the URL is highlighted and tagged "Viewing". There is no per-user agency.

Each card shows:

- average delay, and on-time % with its 95% interval under it. The interval is left out without a trip count, and
  in the ridership-weighted view, which it does not describe;
- observation coverage, such as "Observation coverage 90.0% (900 of 1,000 planned trips)", or "—" where it cannot be
  measured;
- planned trips for the period (`planned_trips`, never the loaded timetable's `planned_trip_count`). When a
  timetable plans only some of the period's days, the card says "N/M days a timetable plans", and a footnote says
  every plan-based figure counts only those days;
- service delivered % (executed ÷ planned trips). When it is missing, the card shows "—" and the reason from
  `delivered_missing`, never a misleading 100%;
- vehicle-km delivered %, only beside a delivered rate, and "—" when no shapes are loaded;
- a delay bar on one axis shared by every card, and the observation count;
- a dot when `clamp_pct` is over 1%, and a "Behind" badge when the feed has not reported recently (`is_stale`).

`delivered_missing` values:

| Value | Meaning |
|---|---|
| `no_plan` | No timetable plans a trip in the period. |
| `feed_cannot_report` | The ingest strategy cannot report trips not run. |
| `feed_unverified` | No live, complete RT field-coverage verdict confirms the feed. |
| `feed_reports_no_cancellations` | The feed reported no trip not run in the period or the 90 days before its end, so the rate would read 100% whatever ran. The check reads `agg_service_delivered_daily` in Postgres. |
| `unreadable` | The planned figures could not be read. Planned trips read "—", not 0, and the delay figures still show. |

**How this is calculated:** a collapsed `DefinitionMetaBlock` above the list states the on-time window and the
other rules behind every card, from the response's `definition`.

- The board has no tolerance parameter. It always counts by the default preset `standard_m1_p5`
  (`BOARD_ON_TIME_WINDOW` in `pipeline/reports/comparability.py`), stated so it can be checked against a
  per-agency report.
- The block also gives the method version, the newest day any listed agency's aggregates changed, each agency's
  timetables and observation sources over the range, and each agency's feed quality
  (`board_feed_quality` in `pipeline/reports/network.py`).

**Ridership-weighted toggle:** a "Weight by ridership" checkbox under the scope bar.

- Weights are entered by hand in `ridership_weights`, as an agency default or per route. No IC-card or APC source
  feeds the pipeline.
- When checked, an agency with weights shows its weighted on-time %, suffixed "(weighted)". Each route counts by its
  weight, so a quiet route's poor record moves the headline less. An agency without weights keeps its plain figure.
- The checkbox is not rendered at all when no listed agency has a weight, because it could only show the same view.

## Comparability gate

The conditions, their order and their thresholds are defined once in the methodology
([Comparability conditions](../methodology.en.md#comparability-conditions)). This section covers how the code
applies them.

`assess()` in `pipeline/reports/comparability.py` is the gate's one entry. For each agency and period it returns
`comparable`, the first failed check as `comparable_reason`, and the figures it judged. It drops the trip counts of
a strategy outside `COMPARABLE_INGEST_STRATEGIES` before computing anything from them.

| Order | `comparable_reason` | Rule in code |
|---|---|---|
| 1 | `no_data` | no observation in the period |
| 2 | `coverage_unknown` | trips cannot be matched to the timetable, no timetable plans the observed days, or the plan could not be read |
| 3 | `coverage_low` | `coverage_pct` below `MIN_COVERAGE_PCT` |
| 4 | `ci_wide` | interval half-width over `MAX_CI_HALF_WIDTH_PP` |
| 5 | `clamp_high` | `clamp_pct` over `MAX_CLAMP_PCT` |
| 6 | `predicted_basis` | the value basis is in `PREDICTED_VALUE_BASES` |

- **Thresholds in the response:** the summary serves the thresholds as `comparability`, so the UI quotes the values
  the server applied.
- **Predicted basis:** `PREDICTED_VALUE_BASES` lists the bases never ranked, not those ranked. It holds the
  definition stamp's `VALUE_BASIS` (`feed_prediction`). A basis built from observed passages is ranked as soon as
  the earlier checks pass, and a new predicted basis has to be added here. Why predictions are not ranked is in
  [prediction validation](prediction-validation.md).
- **Other readers:** the route report card ([route-report-card.md](route-report-card.md)) reads only the reasons
  about a route's own figures and grades a route whatever its basis. The council report takes its agency's verdict
  from this board's cached `compute_network_summary` row for the same dates, so the two never disagree
  (`docs/features/reports-tab.md`).

**Capability tier:** each row carries `capability_tier` (`pipeline/reports/capability.py`), derived from the same
facts as the gate.

- `basic`: the trips cannot be matched to the timetable, the strategy cannot carry the RT-optional fields, or a live
  RT field-coverage probe found them missing.
- `full`: anything else, including a capable feed whose probe lapsed or never ran.
- A basic row is labelled "Basic data: on-time only". Its service-delivered rate and coverage say they are not part
  of basic data, instead of giving a pipeline reason. `GET /api/agencies` serves the same tier to the picker and
  every agency page.

**Rounded as printed:** how the code rounds each figure before judging it.

- The board prints a share to a tenth, ties away from zero (`roundTo` in `frontend/src/utils/format.ts`,
  `tenth_as_printed` in the gate). `clamp_pct` is computed to two decimals and judged at a tenth: 5.04% prints 5.0%
  and passes, 5.05% prints 5.1% and fails.
- The interval's half-width is rounded up to a tenth (`ci_half_width_as_printed`), so an interval the gate found
  too wide never prints at the limit.

**Observation coverage** (`coverage_pct`) is `observed_trips` ÷ `coverage_planned_trips` × 100, to one decimal.

- It is not capped. Over 100% means the feed reported trips the timetable does not name, and that stays visible.
- `observed_trips` sums `agg_route_daily.trips_observed` over the days a timetable plans, and
  `coverage_planned_trips` sums the plan over the same days (`pipeline/reports/service_delivered.py`).
- Both stop at `coverage_through` (`pipeline/reports/network.py`), served once on the summary beside
  `comparability`. It is the newest day any agency on the board has observations for in the period. A later day is
  one the aggregates have not reached for anyone yet, and counting it would lower every feed's coverage alike.
- A gap inside that span counts against the feed that has it, and so do an agency's own trailing days when it falls
  behind the others. A footnote names `coverage_through` when it is before the period's end.
- `planned_trips` still spans the whole period.
- `observed_trips` and `coverage_planned_trips` are null for a feed whose trips cannot be matched and for a plan
  that could not be read. With no plan through `coverage_through`, `coverage_planned_trips` is 0 and
  `observed_trips` is null. `coverage_pct` is null in each of these cases.

**On-time interval** (`ci_low`/`ci_high`) is the 95% Wilson interval of `on_time_pct`.

- It takes the stop-event share as the proportion and `observed_trips` as the sample size. The stops of one trip run
  late together and are not independent draws, so counting stop events would claim an interval several times too
  narrow.
- The bounds round outward to one decimal.
- Without a trip count there is no interval (null), never one computed from the stop-event count.
- A planned-days trip count against a whole-period share errs wide for an agency whose period a timetable plans only
  in part.

**A missing `clamp_pct`** (no `agg_feed_health` row in range) passes. Analyze writes that table in the same run as
the delay figures, so its absence says nothing about the feed.

### What the board does and does not correct for

For an operator contesting a figure:

- **Counted:** the stop events reported in the period, each at the last value the feed sent
  (`latest_observation_per_stop_event`). Coverage shows how much of the plan those reports cover, and the interval
  how far the on-time share could move by chance.
- **Counted, early departures:** a departure more than 1 minute early is not on time, so an agency that runs early
  does not read better than one that holds to time. The on-time counts come from each day's exact columns
  (`pipeline.histogram.on_time_count_sql`), with no histogram merged.
- **Not corrected, feed density:** how many stops per trip a feed reports, and how often, differs by vendor and by
  whether a day came live or from an archive. The interval counts trips so density does not narrow it, but the
  on-time share is still a share of whatever stop events were reported.
- **Not corrected, slack placement:** a timetable that puts recovery time before the last stop shows lateness
  mid-route and earliness at the terminal. One that spreads it evenly can look on time with the same operation.
- **Not corrected, the value itself:** the figure is the last delay the feed reported for each stop, which can be
  the vendor's prediction rather than a recorded departure. That bias differs feed by feed, which is why the gate
  ranks no agency on these figures (`predicted_basis`).

The gate does not group agencies by vendor platform or frequency. Among comparable agencies, the order is by delay.

## Request path

| Frontend hook (`frontend/src/api/hooks.ts`) | Endpoint | Reads |
|---|---|---|
| `useNetworkSummary(ctx)` | `GET /api/network/summary?from=&to=` | `compute_network_summary()`: delay, on-time and `samples` from `agg_route_daily_dist`; feed health from `agg_feed_health`; planned and executed trips from `compute_service_delivered_by_agency()`; the gate from `assess()`; weighted on-time from `compute_ridership_weighted_on_time_by_agency()`. |
| `useAgencyTotals(enabled)` | `GET /api/network/agency-totals` | `compute_agency_totals()`: each live agency's first and last `agg_route_daily_dist` date and its all-time `samples`, for the agency picker. |

- Both routes are in `api/routers/network.py`. They are not under `/api/{agency_id}`, because the board spans every
  agency.
- **Planned trips:** per day from `planned_trips_daily` where a count was saved, else from the loaded timetable
  (`pipeline/planned_trips.py`). `covered_days`/`window_days` count the days with a plan, the only days the planned,
  executed and coverage figures count.
- **Trips not run** are summed from `agg_service_delivered_daily`, which analyze builds from the ClickHouse
  `updates` scan.
- **Freshness:** `is_stale` compares each agency's newest `agg_route_daily_dist` day with a per-agency ClickHouse
  probe (`newest_filed_date_before_by_agency` in `api/clickhouse.py`). A failed probe reads as not stale and never
  fails the board.
- **Agency totals' definition** is a `DefinitionMeta` with no on-time window. It carries only the dedup and
  exclusion rules that say what one observation is.
- **Caching:** the summary and the totals are cached per process for five minutes. `invalidate_network_summary()`
  clears both after a write to an agency's row or its ridership weights.
- **Ridership weights:** an agency with no `ridership_weights` rows returns `has_ridership_weights` false and
  `weighted_on_time_pct` null.

## Where the code lives

- `frontend/src/tabs/NetworkTab.tsx`: the board.
- `frontend/src/components/comparabilityReason.ts`: an unranked agency's reason in words, shared with the council
  report.
- `api/routers/network.py`: the two endpoints.
- `pipeline/reports/network.py`: `compute_network_summary()`, `compute_agency_totals()` and the cache.
- `pipeline/reports/comparability.py`: the gate, its thresholds, coverage and the trip-counted interval.
- `pipeline/reports/service_delivered.py`: planned and executed trips, and `delivered_missing`.

Strings live under `network.*` in `frontend/src/i18n/locales/{ja,en}.json`; the tier label is `capability.basic.label`.

## How to verify manually

- **Backend tests:** `tests/api/test_network.py`, `tests/unit/test_comparability.py`,
  `tests/pipeline/test_service_delivered.py` (observed trips and the coverage bound).
- **Frontend tests:** `frontend/src/tabs/NetworkTab.test.tsx`, `frontend/src/routes/legacyRedirects.test.tsx`,
  `frontend/src/tabs/destinationTabs.test.tsx` (Compare's `by` switch).
- **By hand** (`make serve` and `make frontend-dev`, with at least two analyzed agencies):
  1. Open Compare, then Agencies. The URL is `/agencies/:agencyId/compare?by=agencies`.
  2. Expect the "Not ranked" divider first, every agency with data below it in name order with its reason, and the
     current agency tagged "Viewing". An agency that passes every check on its own data reads that its figures are
     the feed's predicted delays. A short period usually gives smaller agencies `ci_wide` instead.
  3. Change the period. The list refetches. The other scope filters do not change the figures.
  4. The "Weight by ridership" checkbox appears only when an agency has a `ridership_weights` row. Add one only on a
     throwaway database, never on the dev one.
