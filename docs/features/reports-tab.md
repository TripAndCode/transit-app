# Reports tab

English | [日本語](reports-tab.ja.md)

Reports is where a reader takes the data away: a printable period summary, saved
analyses, the council report and delay record, and timetable revisions.

## The four views

Reports lives at `/agencies/:agencyId/reports`. The `doc` parameter picks the view,
and a strip under the heading links to each. Old `view` parameters and `/saved`
redirect here (`savedTarget` in `frontend/src/routes/destinations.ts`).

| `doc` | Strip label | What it shows |
|---|---|---|
| none | Period summary / 期間のまとめ | The printable period summary (the default) |
| `saved` | Saved analyses / 保存した分析 | This browser's saved analyses |
| `council` or `certificate` | Council report & delay record / 協議会向け報告・遅延の記録 | `council_summary` and `delay_certificate` |
| `revisions` | Timetable revisions / 時刻表の改正 | Revisions compared stop by stop |

## Period summary

The page a reader prints. It has an Export menu (a chart PNG, one combined CSV,
"Create share link", "Print / Save as PDF"), the scope bar, a period block, and
"Routes to check".

- Mean delay and observations are the overview's `headline`. Mean delay is compared
  with the past 90 days only when `headline.reference` stands.
- The on-time rate and the share over 5 minutes late pool the Routes table's rows,
  weighted by observations, since no response carries them for the whole agency. They
  carry no comparison, and read "—" when no route reaches `reliable_min_samples`.
- One basis sentence names the agency, period and days observed. Under a day-of-week
  or timetable filter it gives only a count, since a filtered-out day looks like a gap.
- Under the "Mean delay by day" chart, the day furthest above its 7-day moving
  average links to Time's trend for that day.
- "Routes to check" is the ten slowest routes as the Routes table's own rows
  (`route_table`, sorted by mean delay), each linking to its route page with the same
  scope.

## Saved analyses

`?doc=saved` lists this browser's saved analyses (`savedAnalyses.ts`). It only reads
and deletes. An entry is a filter, not a frozen result: opening one queries today's
data. "Saved views ▾" under the scope bar is a separate feature.

## Delay record

`delay_certificate` is shown as 遅延の記録（参考） / "Delay record (for reference)".
It is a reference document built from the operator's real-time feed, not a
certificate issued by the operator. Its copy never uses that word and the card carries a
disclaimer (`tests/frontend/i18n_glossary.test.mjs`). The type id, `doc=certificate`
and the API keep the old name. Day and route are its whole
scope, so it has no scope bar.

A reader picks a day (capped at the last data day), a route, a trip
(`GET /api/{agency_id}/delay_record/trips`) and a boarding stop (`.../stops`). Rules (`pipeline/reports/delay_record.py`):

- It gives the departure delay at the chosen stop, naming the trip by its scheduled
  departure there.
- Trips come from observations, not the timetable. A trip with no reading is not
  offered, and neither is a last stop with no reading.
- The scheduled time is the `scheduled_sec` stored with the reading; the actual time
  adds the delay. Times past 24:00 read as 翌00:12. A reading's `scheduled_time`
  clock is never used.
- Stop names come from the loaded timetable only when it runs the trip that day.
  Otherwise the record says it could not be matched.
- With no reading at the chosen stop, the record gives no value and names the nearest
  recorded stops.

遅れた便の一覧 lists the day's late departures on every route, one row per trip at
its earliest recorded stop, with a CSV.

## Council report

**Frozen,** with its print layout and files ([Audience and job](audience.md#frozen-features)). Named 協議会向け報告 / "Council report"
everywhere. `CouncilSummaryBlock.tsx` shows the on-time and early-departure rates,
mean delay, observations, planned trips, the service-delivered rate and the
comparison with other operators.

- Planned trips and the delivered rate count only days a timetable plans
  (`planned_trips_daily`, else the loaded timetable, `pipeline/planned_trips.py`). A
  shortfall against the period shows from `covered_days` and `window_days`.
- A missing delivered rate shows "—" with its `delivered_missing` reason. A feed with
  no cancellation in the period or the 90 days before reads as not reporting
  cancellations, never as 100%.
- The comparability verdict is the agencies board's cached row for the same dates
  ([Comparability gate](network-tab.md#comparability-gate)), so the two cannot
  disagree. It is the whole-agency, default-preset verdict; filters change the
  on-time figures, never the verdict. When the board lacks the agency,
  `comparability` is null and the tile, footnote and CSV columns stay blank.
- Corridors follow the figures ([corridors.md](corridors.md#council-report)). An
  admin also sees route grades on screen only
  ([route-report-card.md](route-report-card.md#the-council-reports-route-grades)).
- An admin's print takes a frozen snapshot first and prints its link in the foot
  ([snapshots.md](snapshots.md#on-paper)).

## Excel and PowerPoint

**Frozen,** like the report. [office-exports.md](office-exports.md) holds the rules
every office file shares.

- `GET /api/{agency_id}/reports/council_summary?format=xlsx|pptx` takes the report's
  usual query, from the Export menu. A snapshot's files come from
  `GET /api/snapshots/{id}/export` ([snapshots.md](snapshots.md#office-files)),
  through the same code (`pipeline/reports/council_layout.py`).
- Workbook sheets, with stable ASCII names: `summary`, `corridors` (absent for an old
  snapshot), `definitions`, `comparability`. Three slides, on
  `pipeline/reports/templates/council.pptx`.
- A text cell holds at most 4,000 characters (`api/office_files.py`), and a corridor
  table at most 5,000 rows.

## Print credit

Every printout of an agency page ends with the credit for its open data
(`PrintCredit` in `PrintFrame.tsx`). Each linked name is followed by its URL. The council and delay-record CSVs end their preamble with the
same credit; the period summary's combined CSV has none, to keep its shape for
importers. `frontend/src/components/dataSources.json` is the one source list, read by
the SPA and the server (`pipeline/data_sources.py`).

## Where the code lives

- `frontend/src/tabs/SavedExportTab.tsx` (the strip) and `ReportsHomeTab.tsx`.
- `frontend/src/components/analysis/DelayCertificateLookup.tsx` and
  `CouncilSummaryBlock.tsx`; `frontend/src/components/PrintFrame.tsx`.
- `pipeline/reports/council.py` and `delay_record.py`.
- Endpoints under `/api/{agency_id}/reports/`: `trend`, `route_table?sort=avg`,
  `ranking`, `council_summary`, `delay_certificate`; and `/overview/summary`. Reports
  read `agg_*` tables by default and scan ClickHouse live when a filter, such as a
  time band, needs it.

## How to verify

Frontend: `ReportsHomeTab.test.tsx` and `SavedExportTab.test.tsx`. Backend:
`tests/api/test_reports.py`. By hand, use a database you own (`AGENTS.md` ▸ Hard
rules).
