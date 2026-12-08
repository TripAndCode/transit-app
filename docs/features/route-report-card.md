# Route report card

**Frozen.** The route report card stays in the code and keeps working, but nothing
new is built for it; [Audience and job](audience.md#frozen-features) says why.

One grade, A to F, per route per calendar month, from figures the app already
computes, with the figures behind it, their intervals and what would raise it.
The methodology states the rules for readers
([en](../methodology.en.md#route-report-card), [ja](../methodology.md#系統の成績表));
this page holds the thresholds, their sources and where each piece lives.

The card, the list and every endpoint are for admins only (`require_admin`,
and `useIsAdmin` on screen): a grade waits, as the feed-quality grade does, for
the methodology's publication process, operators' advance notice and right of
reply. `tests/unit/test_agency_feed_quality.py` holds every response carrying a
`grade` to that.

## Where it is

- The card: the route's own page (`frontend/src/components/reportCard/RouteReportCard.tsx`,
  rendered by `RouteAnalysisTab`). It picks a closed month (`card_month`, the
  newest closed month when unset), shows the grade, every figure with its
  letter and its 95% interval (excess wait and bunching need at least five pooled days), the last three months, what would raise the grade and
  the definition stamp. "Print card" prints the card alone on one page.
- The list: **Routes** → "Report cards" (`by=report_cards`, the lazy
  `frontend/src/tabs/reportCards/ReportCardsView.tsx`), one row per route with
  its grade or why it has none, and a CSV.
- The council report's route grades: under the live council report's figures
  on the Analysis tab, the lazy
  `frontend/src/components/reportCard/CouncilReportCardsTable.tsx` lists each
  route's grade, or why it has none, for one issued month (below).
- The card and the list read their own month and none of the shared scope: the
  responses' `scope_applied` is false for every field, so the route page's
  scope bar offers nothing on the card's account, and the list, like the other
  views with their own controls, shows no scope bar.
- API (`api/routers/report_cards.py`):
  - `GET /api/{agency_id}/routes/{route}/report-card?month=YYYY-MM`: the card
    and its three-month history;
  - `GET /api/{agency_id}/report-cards?month=YYYY-MM[&format=csv]`: every
    route's card. The CSV opens with the reports' definition preamble (value
    basis, methodology URL, 算出方法=), a line stating the grading rules, and
    the data-source credit.
  - A month must be closed: every one of its days has closed. An open month
    answers 422 `month_not_closed` with the newest closed month.
  - Every read is of the Postgres aggregates, none of ClickHouse, so a month
    before the retention floor still has a card from the aggregates kept for
    it, with bunching not measured where its days were never rebuilt.
  - Both answer `issued`: the month's current issue (below), or null for a
    month computed on read. The CSV preamble states the same in one line.
  - `GET /api/{agency_id}/report-cards/council?from=YYYY-MM-DD&to=YYYY-MM-DD`:
    the council report's route grades (below);
  - `POST /api/admin/agencies/{agency_id}/report-card-issues` and
    `POST .../report-card-issues/{issue_id}/withdraw`: issue a month, or
    withdraw its issue. The list offers both to an admin.

## Issued months

An admin issues a closed month so its grades stay as they were issued. The
issue (`pipeline/reports/report_card_issue.py`, migration 0122) stores every
route's card in `route_report_cards`, and the month's definition stamp and
grading rules in `report_card_issues`, so a later re-analyze, a rebuilt
timetable or a new method version changes none of them.

- Both reads serve a month's current issue whenever it has one, its stored
  cards, definition and rules re-validated against the response models; a
  month without one is computed on read and says so. The card's three-month
  history follows the same rule month by month.
- A stored issue that no longer validates is refused rather than served:
  both reads answer 422 `issue_unreadable` with its `issue_id`, and the
  screens name that issue without offering a retry. Withdrawing it lets the
  month read as computed again.
- Issuing is refused for an open month (422 `month_not_closed`), while
  `agg_route_daily` is not yet built through the month's last day (409
  `aggregates_behind`), and for a month that already has a current issue (409
  `already_issued`, with that issue). The definition is stamped before the
  cards are computed, so the stamp never names a build newer than the cards.
- An issue records `live_sourced_days`: the month's days whose observations
  came mostly from the live path rather than the archive, not counting days
  on or before the retention floor: those are final, and no archive ingest can
  replace them. It is shown beside the issue date and never refuses an issue.
- An issue is never changed in place. Withdrawing it needs a reason and keeps
  the row and its cards; the month then reads as computed again and can be
  issued anew, with the withdrawn issue kept beside the new one.
- Both actions are audited in `admin_audit` (`report_card.issue`,
  `report_card.withdraw`) and need the admin's session and CSRF origin.

## The council report's route grades

The council report names a period, which seldom holds a whole calendar month,
while a grade is a calendar month's. The table under the live council report
therefore shows one issued month's grades and says which.

- The month (`council_month` in `pipeline/reports/report_card_issue.py`): the
  period resolves as the council report's does (`clamp_range_ctx`). Every
  closed month it overlaps is a candidate, and the newest candidate with a
  current issue is shown. With none issued, the response names the newest
  candidate (`not_issued`) and the screen links to that month under
  **Routes** → "Report cards", where an admin can issue it. A period inside
  the open month answers `no_closed_month`.
- It reads issued months only and never computes one: the stored cards,
  definition and rules, re-validated as the other reads do, so a stored issue
  that no longer validates is refused with 422 `issue_unreadable`.
- The table lists the route, its frequency class and its grade or why it has
  none (the list's leading columns, `CardRow.tsx`), each route linking to its
  card for that month. Under them: the month's issue line and definition stamp.
  A report narrowed to routes lists only those and says so.
- It is screen-only. It is hidden in print (`print-hide`), and the council
  report's snapshots, Excel and PowerPoint files carry no route grades:
  `CouncilSummaryBlock` renders it only when the live Analysis tab passes the
  resolved period (`routeGrades`), which `SnapshotPage` never does.
- Admins only, like every grade: the endpoint takes `require_admin`, and
  `CouncilReportCards.tsx` renders nothing for anyone else, who never loads the
  table or asks for it. That component is the one gate the publication process
  lifts on screen; the endpoint's `require_admin` lifts with it. The on-screen
  note says the table is admin-only until publication and left out of print,
  snapshots and files.

## How it is computed

`pipeline/reports/report_card.py` computes every route of an agency for one
month at read time, from the aggregates, cached per agency and evicted when
analyze rebuilds that agency. The card's earlier months are the same
computation for those months. It reuses:

| Figure | Source |
|---|---|
| On-time rate, early-departure rate, observations | `compute_route_table` under `standard_m1_p5` |
| Excess waiting time, bunching | `compute_headway_quality_report`, over the days the route is high-frequency on |
| Service delivered, planned trips, trips observed | `compute_service_delivered_by_route`, judged by `delivered_reading` |
| Coverage and on-time interval | `comparability.assess` on the route's own trips |
| Method stamp | `report_definition(..., "route_table", ...)` |

Bunching is stored per route-day in `agg_route_headway_daily`
(`bunched_count`, `bunching_judged`, migration 0112) by
`pipeline.headways.count_bunched`: gaps strictly shorter than
`BUNCHING_HEADWAY_FRACTION` (0.25) of the day's own timetable's scheduled
median. A day without that median, a row built before the columns, and a day
before the retention floor (never rebuilt) keep NULL counts, and a month with
one such pooled day shows bunching as not measured.

Excess wait and bunching take the days they pool as the resampling unit, not
the gaps or the month's trips: one late bus bunches the next within a day, so
counting gaps would claim far more precision than the days give. The clusters
are exactly the pooled days (after the day-type filter) the figure is read from,
read at the Student t quantile on `k - 1` degrees of freedom
(`pipeline.stats.t_quantile_95`: a table through 30, the Cornish-Fisher
expansion beyond).

- **Excess wait**: a delete-one-day jackknife of the route's excess wait in
  seconds, the same formula over the days without one day. No interval when the
  figure or any leave-one-out figure is unknown. It may be negative and is not
  clamped.
- **Bunching**: the clusters are the pooled days with gaps judged. The
  jackknife variance of the bunched share, over its binomial variance
  `p(1-p)/J`, is the design effect (at least 1). A Wilson interval at the
  effective size `J / deff` keeps the bounds within 0 to 100, handles a month
  with no bunched gap, and is never narrower than a Wilson interval on the gap
  count. No interval when a day lacks counts or one day holds every gap judged.
- Under five pooled days (`MIN_INTERVAL_DAYS`) neither has an interval: the
  day-to-day spread of fewer days cannot bound the figure. The card shows none.
- Bounds round outward to a tenth, so the printed interval never reads
  narrower than the computed one and always holds the printed figure.

The intervals are display-only: no interval's width gates or changes a grade.

## Thresholds and sources

All in `pipeline/route_grade.py`. Every edge is inclusive, and each figure is
judged as printed, to a tenth.

| Criterion | A | B | C | D | F | Source |
|---|---|---|---|---|---|---|
| Excess waiting time (high-frequency) | ≤ 0.5 min | ≤ 1.0 | ≤ 1.5 | ≤ 2.0 | > 2.0 | A and F: this app's defaults; TfL's high-frequency target of 1.1 min falls in C |
| Bunching (high-frequency) | ≤ 5% | ≤ 10% | ≤ 15% | ≤ 20% | > 20% | A: the Bus Turnaround target of 5% on frequent routes |
| On-time rate, `standard_m1_p5` (low-frequency) | ≥ 90% | ≥ 80% | ≥ 70% | ≥ 60% | < 60% | Bus Turnaround's 75% target falls in C, TfL's 86% in B |
| Early-departure rate (low-frequency) | ≤ 1% | ≤ 2% | ≤ 5% | ≤ 10% | > 10% | this app's own; no public scheme grades it separately |
| Service delivered (any class) | ≥ 95%: no cap | | | < 95%: D at best | < 90% | adapted from Bus Turnaround's dropped-trips ("truancy") fail |

A route's class is the high-frequency rule, `pipeline.headways.is_high_frequency`
(the methodology's "Headway metrics" states it, with its trunk-and-branch
limit), on the timetable in force each day of the month.

The B, C and D edges of excess wait, bunching and on-time split the span
between the A and F edges evenly. A high-frequency route takes the worse of its
excess wait and bunching letters, a low-frequency route the worse of its
on-time and early-departure letters, and service delivered then caps it.

Sources:

- Bus Turnaround report cards, TransitCenter and the Straphangers Campaign:
  <https://busturnaround.nyc/report-cards>,
  <https://transitcenter.org/nyc-bus-turnaround-report-card/>. Bunching is a
  bus arriving less than 25% of the scheduled headway after the one before; an
  F on any graded figure fails the route; dropped trips over 5% fail it.
- NYC Comptroller, "Life in the Slow Lane" (2025):
  <https://comptroller.nyc.gov/reports/life-in-the-slow-lane>.
- TfL buses performance data (excess wait target on high-frequency routes,
  on-time target on low-frequency routes):
  <https://tigris.tfl.gov.uk/corporate/publications-and-reports/buses-performance-data>.

The observation floor is the Routes table's ranking floor (100,
`RANKING_MIN_SAMPLES`), the floor the performance standards judge a route's
on-time and service-delivered figures at, rather than the ranking report's
21 (`MIN_GROUP_SAMPLES`), which only orders percentiles.

The comparability check is the agencies board's (`comparability.assess`), read
on the route's own trips: coverage of at least 70% of planned trips, and an
on-time interval no wider than 3.0 points either side, counting trips. A route
with a few hundred trips a month can fail the interval check and show N/A. The
clamp check reads an agency-wide figure, so it does not decide a route. Nor
does the value-basis check (`predicted_basis`): it judges whether agencies may
be ordered against one another, not whether a route meets the standards, so
a route on the feed's predicted delays is still graded.

## Not in this slice

- Per-agency thresholds, by design. Every agency is graded on the defaults
  above, so a letter means the same thing in every agency's report. An
  agency's own targets belong to the performance standards
  (`pipeline/reports/performance_standard.py`), which judge a route
  against them on the route's page.
- An operator league table built from the cards.
- A QR code to the live card on the print.
