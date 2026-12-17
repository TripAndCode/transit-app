# Route report card

English | [日本語](route-report-card.ja.md)

**Frozen.** The route report card stays in the code and keeps working, but nothing
new is built for it; [Audience and job](audience.md#frozen-features) says why.

Each route gets one grade, A to F, per calendar month, from figures the app
already computes. The card shows the figures behind the grade, their intervals
and what would raise it. The rules for readers are in the
[methodology](../methodology.en.md#route-report-card). This page holds the
thresholds, their sources and where each piece lives.

Every grade is for admins only, like the feed-quality grade. The endpoints take
`require_admin`, and the screens check `useIsAdmin`.
`tests/unit/test_agency_feed_quality.py` holds every response that carries a
`grade` to that rule.

## Where it is

- **The card** is on the route's own page (`RouteReportCard.tsx`). It shows one
  closed month (`card_month`, the newest by default) with each figure's letter
  and 95% interval, the last three months and the definition stamp. It also
  says what would raise the grade, and "Print card" prints it alone.
- **The list** is under Routes → "Report cards" (`by=report_cards`): one row per
  route, with a CSV. Admins issue and withdraw months here.
- **The council report's route grades** sit under the live council report
  (below).
- The card and the list read their own month, never the shared scope. Their
  `scope_applied` is false for every field.

The API lives in `api/routers/report_cards.py`:

| Endpoint | Returns |
|---|---|
| `GET /api/{agency_id}/routes/{route}/report-card?month=YYYY-MM` | One route's card and its three-month history |
| `GET /api/{agency_id}/report-cards?month=YYYY-MM[&format=csv]` | Every route's card. The CSV opens with the definition preamble, the grading rules and the data credit. |
| `GET /api/{agency_id}/report-cards/council?from=YYYY-MM-DD&to=YYYY-MM-DD` | The council report's route grades |
| `POST /api/admin/agencies/{agency_id}/report-card-issues` and `.../{issue_id}/withdraw` | Issue a month, or withdraw its issue |

- A month must be closed, meaning all its days have closed. An open month gets
  422 `month_not_closed` with the newest closed month.
- Every read uses Postgres aggregates, never ClickHouse. So a month before the
  retention floor still has a card. Bunching shows as not measured where its
  days were never rebuilt.
- Both reads return `issued`: the month's current issue, or null for a month
  computed on read.

## Issued months

An admin issues a closed month so its grades stay as issued.
`pipeline/reports/report_card_issue.py` stores every route's card in
`route_report_cards`, and the month's definition stamp and rules in
`report_card_issues`. A later re-analyze, rebuilt timetable or new method
version changes none of them.

- Reads serve a month's current issue, re-validated against the response
  models, and compute any other month on read. An issue that no longer validates
  is refused with 422 `issue_unreadable`, which carries its `issue_id`; the screens
  name that issue and offer no retry. Withdrawing it lets the month be computed
  again.
- Issuing is refused for an open month (422 `month_not_closed`), while
  `agg_route_daily` stops short of the month's last day (409
  `aggregates_behind`), and for a month already issued (409 `already_issued`, which returns the existing
  issue).
- The definition is stamped before the cards are computed, so the stamp never
  names a build newer than the cards.
- An issue records `live_sourced_days`, the days whose observations came mostly
  from the live path rather than the archive. Days on or before the retention
  floor are not counted, since they are final. It is shown, never enforced.
- An issue is never edited. Withdrawing needs a reason and keeps the row, and the
  month can be issued anew, with the withdrawn issue kept beside the new one. Both actions are audited and need the admin's
  session and CSRF origin.

## The council report's route grades

A council report covers a period, which seldom matches a calendar month, while a
grade belongs to one month. So the table under the live council report shows one
issued month's grades and says which month.

- `council_month` picks the newest closed month overlapping the period that has
  a current issue. It reads issued months only and never computes one.
- With none issued, the response names the newest candidate (`not_issued`), and
  the screen links to that month in the list. A period inside the open month
  gets `no_closed_month`.
- It is screen-only and admin-only. Print hides it, and the council report's
  snapshots, Excel and PowerPoint files carry no route grades.
  `CouncilSummaryBlock` renders it only when the live screen passes
  `routeGrades`, which `SnapshotPage` never does.

## How it is computed

`pipeline/reports/report_card.py` computes every route of an agency for one month
at read time, from the aggregates. The result is cached per agency and evicted
when analyze rebuilds that agency.

| Figure | Source |
|---|---|
| On-time rate, early-departure rate, observations | `compute_route_table` under `standard_m1_p5` |
| Excess waiting time, bunching | `compute_headway_quality_report`, over the days the route is high-frequency |
| Service delivered, planned trips, trips observed | `compute_service_delivered_by_route`, judged by `delivered_reading` |
| Coverage and on-time interval | `comparability.assess` on the route's own trips |
| Method stamp | `report_definition(..., "route_table", ...)` |

Bunching is stored per route and day in `agg_route_headway_daily`.
`pipeline.headways.count_bunched` counts gaps shorter than 0.25
(`BUNCHING_HEADWAY_FRACTION`) of the day's scheduled median headway. A day with
no median, or before the retention floor, has NULL counts, and a month that
pools one shows bunching as not measured.

The methodology defines the intervals. Excess wait and bunching resample by day,
not by gap, because one late bus bunches the next. Under five pooled days
(`MIN_INTERVAL_DAYS`) there is no interval. Bounds round outward to a tenth, and
an interval never changes a grade.

## Thresholds and sources

All thresholds are in `pipeline/route_grade.py`. Every edge is inclusive, and
each figure is judged as printed, to a tenth.

| Criterion | A | B | C | D | F | Source |
|---|---|---|---|---|---|---|
| Excess waiting time (high-frequency) | ≤ 0.5 min | ≤ 1.0 | ≤ 1.5 | ≤ 2.0 | > 2.0 | A and F: this app's defaults; TfL's high-frequency target of 1.1 min falls in C |
| Bunching (high-frequency) | ≤ 5% | ≤ 10% | ≤ 15% | ≤ 20% | > 20% | A: the Bus Turnaround target of 5% on frequent routes |
| On-time rate, `standard_m1_p5` (low-frequency) | ≥ 90% | ≥ 80% | ≥ 70% | ≥ 60% | < 60% | Bus Turnaround's 75% target falls in C, TfL's 86% in B |
| Early-departure rate (low-frequency) | ≤ 1% | ≤ 2% | ≤ 5% | ≤ 10% | > 10% | this app's own; no public scheme grades it separately |
| Service delivered (any class) | ≥ 95%: no cap | | | < 95%: D at best | < 90% | adapted from Bus Turnaround's dropped-trips ("truancy") fail |

- A route's class comes from `pipeline.headways.is_high_frequency` on the
  timetable in force each day of the month.
- The B, C and D edges split the span between the A and F edges evenly.
- A high-frequency route takes the worse of its excess-wait and bunching
  letters, a low-frequency route the worse of its on-time and early-departure
  letters. Service delivered then caps the letter.
- The observation floor is 100 (`RANKING_MIN_SAMPLES`), the performance
  standards' floor, not the ranking report's 21.
- Comparability is the agencies board's check on the route's own trips: coverage
  of at least 70% of planned trips (`MIN_COVERAGE_PCT`), and an on-time interval
  at most 3.0 points either side (`MAX_CI_HALF_WIDTH_PP`), both in
  `pipeline/reports/comparability.py`. A route with a few hundred trips a month
  can fail it and show N/A.
- The clamp and value-basis checks judge agencies, not routes, so a route on
  predicted delays is still graded.

Sources:

- Bus Turnaround report cards, TransitCenter and the Straphangers Campaign:
  <https://busturnaround.nyc/report-cards>,
  <https://transitcenter.org/nyc-bus-turnaround-report-card/>. Bunching is a
  bus arriving less than 25% of the scheduled headway after the one before. An
  F on any graded figure fails the route, and so do dropped trips over 5%.
- NYC Comptroller, "Life in the Slow Lane" (2025):
  <https://comptroller.nyc.gov/reports/life-in-the-slow-lane>.
- TfL buses performance data, with the excess-wait target on high-frequency
  routes and the on-time target on low-frequency ones:
  <https://tigris.tfl.gov.uk/corporate/publications-and-reports/buses-performance-data>.

## Not built

- Per-agency thresholds, by design. Every agency is graded on the defaults
  above, so a letter means the same in every agency's report. An agency's own
  targets belong to the performance standards
  (`pipeline/reports/performance_standard.py`), shown on the route's page.
- An operator league table built from the cards.
- A QR code on the print that links to the live card.
