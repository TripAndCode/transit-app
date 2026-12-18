# Agencies board

English | [日本語](network-tab.ja.md)

Audience job: compare feeds nationwide. The board puts every agency side by side over one period. It ranks only
the agencies whose coverage, data volume and kind of figures can defend a ranking, and lists the rest by name with
the reason they are not ranked. Every figure it holds today is a feed's predicted delay, which the gate never
ranks, so every agency is listed unranked until a basis built from observed passages exists.

## Route and scope

- **Route:** Compare ▸ Agencies, `/agencies/:agencyId/compare?by=agencies`. `CompareTab.tsx` renders `NetworkTab.tsx`
  for `by=agencies` and the `compare_ranking` report otherwise. Old network URLs redirect here.
- **Period only:** the endpoint reads only `from`/`to`; the other scope filters do not change the figures and show
  greyed.

## What the board shows

- **Ranked cards:** one per agency with an observation in the period, comparable agencies first, worst average
  delay first, stopped agencies after current ones. A row whose `data_to` trails the newest by three days or more
  reads "No updates after <date>" (`hasStopped`).
- **Not ranked:** under a divider, the other agencies in name order, each with its reason and the figure and
  threshold it missed, for example "Observation coverage 41.0% (below 70%)". The client sorts; the API returns
  `agency_id` order.
- **No data:** agencies with no observation get no card, only a line naming them with links to their Live view.
- **Highlight:** the agency in the URL is tagged "Viewing". A card's name opens its Live view.

Each card shows:

- average delay, and on-time % with its 95% interval (not in the weighted view or without a trip count);
- observation coverage, and planned trips ("N/M days a timetable plans" when a timetable covers part of the period);
- service delivered % (executed ÷ planned trips), or "—" with the `delivered_missing` reason, never a false 100%;
- vehicle-km delivered %, a delay bar on one shared axis, the observation count, a dot when `clamp_pct` is over 1%,
  and a "Behind" badge when the feed is stale (`is_stale`).

`delivered_missing` values:

| Value | Meaning |
|---|---|
| `no_plan` | No timetable plans a trip in the period. |
| `feed_cannot_report` | The ingest strategy cannot report trips not run. |
| `feed_unverified` | No live, complete RT field-coverage verdict confirms the feed. |
| `feed_reports_no_cancellations` | The feed reported no trip not run in the period or the 90 days before its end, so the rate would read 100% whatever ran. |
| `unreadable` | The planned figures could not be read. Planned trips read "—", not 0. |

A collapsed `DefinitionMetaBlock` states the rules behind every card. The board always counts by `standard_m1_p5`
(`BOARD_ON_TIME_WINDOW`).

**Weight by ridership** shows a weighted on-time %, suffixed "(weighted)". Weights are entered by hand in
`ridership_weights`; no IC-card or APC source exists. An agency without weights keeps its plain figure, and the
checkbox is hidden when no agency has any.

## Comparability gate

The conditions, order and thresholds are defined once in the methodology
([Comparability conditions](../methodology.en.md#comparability-conditions)). `assess()` in
`pipeline/reports/comparability.py` is the one entry. It returns `comparable`, the first failed check as
`comparable_reason`, and the figures it judged. It drops the trip counts of an ingest strategy outside
`COMPARABLE_INGEST_STRATEGIES` first. The summary serves its thresholds as `comparability`, so the UI
quotes what the server applied.

The reasons, in order: `no_data`, `coverage_unknown`, `coverage_low` (below `MIN_COVERAGE_PCT`), `ci_wide` (over
`MAX_CI_HALF_WIDTH_PP`), `clamp_high` (over `MAX_CLAMP_PCT`), `predicted_basis`.

- **Predicted basis:** `PREDICTED_VALUE_BASES` lists the bases never ranked (today `feed_prediction`). A basis built
  from observed passages ranks as soon as the earlier checks pass; a new predicted basis must be added there. Why:
  [prediction validation](prediction-validation.md).
- **Other readers:** the route report card ([route-report-card.md](route-report-card.md)) reads only the reasons
  about a route's own figures. The council report ([reports-tab.md](reports-tab.md)) takes its verdict from this
  board's cached summary.
- **Capability tier:** each row carries `capability_tier` (`pipeline/reports/capability.py`). `basic` means trips
  cannot be matched to the timetable, the strategy cannot carry the RT-optional fields, or a live probe found them
  missing; a basic row reads "Basic data: on-time only". `full` is anything else.
- **Rounded as printed:** the gate judges shares as printed to a tenth, ties away from zero: `clamp_pct` 5.04%
  prints 5.0% and passes, 5.05% prints 5.1% and fails. The interval half-width rounds up.
- **Coverage** (`coverage_pct`) is `observed_trips` ÷ `coverage_planned_trips` × 100, uncapped: over 100% means the
  feed reported trips the timetable does not name. Both stop at `coverage_through`, the newest day any agency on the
  board has aggregates for. A gap inside that span counts against its feed. Both counts and the share are null when
  trips cannot be matched or the plan cannot be read. With no plan through `coverage_through`,
  `coverage_planned_trips` is 0 and the other two are null.
- **On-time interval** is the 95% Wilson interval with trips as the sample size, because stops of one trip run late
  together. Without a trip count there is no interval, never one from the stop-event count.
- **Missing `clamp_pct`** passes.

### What the board does not correct for

Not corrected, for an operator contesting a figure:

- **Feed density:** stops per trip and report frequency differ by vendor and by live versus archive.
- **Slack placement:** timetable recovery time before the last stop shifts lateness mid-route.
- **The value itself:** the last reported delay can be a prediction, whose bias differs by feed. That is why the gate
  ranks no agency on these figures.

## Request path

`GET /api/network/summary?from=&to=` (the board) and `GET /api/network/agency-totals` (for the picker), both in
`api/routers/network.py` and outside `/api/{agency_id}` because the board spans every agency.

- **Freshness:** `is_stale` compares each agency's newest aggregate day with a ClickHouse probe; a failed probe reads
  as not stale.
- **Caching:** five minutes per process, cleared by `invalidate_network_summary()` after a write to an agency's row
  or its weights.

## Where the code lives

- `frontend/src/tabs/NetworkTab.tsx`, `frontend/src/components/comparabilityReason.ts` (the reason in words, shared with
  the council report).
- `pipeline/reports/network.py`: the summary, agency totals and cache.
- `pipeline/reports/comparability.py`: the gate, thresholds, coverage and interval.
- `pipeline/reports/service_delivered.py`: planned and executed trips, `delivered_missing`.
- Strings: `network.*` in the locale files. Tests: `tests/api/test_network.py`, `tests/unit/test_comparability.py`,
  `frontend/src/tabs/NetworkTab.test.tsx`. Add a `ridership_weights` row only on a throwaway database.
