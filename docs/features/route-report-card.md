# Route report card

English | [日本語](route-report-card.ja.md)

**Frozen.** The route report card stays in the code and keeps working, but nothing
new is built for it; [Audience and job](audience.md#frozen-features) says why.

Each route gets one grade, A to F, per calendar month, from figures the app
already computes. The card shows the figures behind the grade, their intervals and
what would raise it. The [methodology](../methodology.en.md#route-report-card)
defines it for readers.

## Where it is

- The card is on the route's page (`RouteReportCard.tsx`). The list is under
  Routes → "Report cards" (`by=report_cards`), where admins issue and withdraw months.
- API: `api/routers/report_cards.py`. Grading: `pipeline/reports/report_card.py` and
  `pipeline/route_grade.py`. Issuing: `pipeline/reports/report_card_issue.py`.
- Grades are admin-only.

## Issued months

Issuing a closed month stores its grades, definition and rules, so a later re-analyze
or new method version changes nothing. Any other month is computed on read from
Postgres aggregates. An issue is never edited. Withdrawing needs a reason and keeps
the row, and the month can be issued again.

## The council report's route grades

The live council report shows one issued month's grades under it, to admins only. Print,
snapshots, Excel and PowerPoint carry none. With no issued month in the period, the
screen links to the newest candidate month.

## Thresholds

Every edge is inclusive, and each figure is judged as printed, to a tenth. The B to D
edges are in `pipeline/route_grade.py`.

| Figure | A | F |
|---|---|---|
| Excess waiting time (high-frequency) | ≤ 0.5 min | > 2.0 |
| Bunching (high-frequency) | ≤ 5% | > 20% |
| On-time rate (low-frequency) | ≥ 90% | < 60% |
| Early-departure rate (low-frequency) | ≤ 1% | > 10% |

The sources are the Bus Turnaround report cards and TfL's buses performance data.
Every agency uses the same defaults, so a letter means the same everywhere.
