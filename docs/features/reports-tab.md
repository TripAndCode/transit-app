# Reports tab

English | [日本語](reports-tab.ja.md)

Reports is where a reader takes the data away: a printable period summary, saved
analyses, the council report and delay record, and timetable revisions. Read this
before changing one of those documents, its print layout or its exports.

## The four views

Reports lives at `/agencies/:agencyId/reports`. The `doc` parameter picks the view,
and a strip under the heading links to each.

| `doc` | Strip label | What it shows |
|---|---|---|
| none | Period summary / 期間のまとめ | The printable period summary (the default) |
| `saved` | Saved analyses / 保存した分析 | This browser's saved analyses |
| `council` or `certificate` | Council report & delay record / 協議会向け報告・遅延の記録 | The two export documents, `council_summary` and `delay_certificate` |
| `revisions` | Timetable revisions / 時刻表の改正 | Timetable revisions compared stop by stop ([annotations.md](annotations.md)) |

- A `report` parameter naming `council_summary` or `delay_certificate` also opens the
  export documents.
- Old `view` parameters and the `/saved` path redirect here. `savedTarget` in
  `frontend/src/routes/destinations.ts` owns that mapping.
- Every view keeps the one heading, Reports / レポート, and the line under it. Only
  the period summary puts actions beside the title: its Export menu.

## Period summary

The default view, and the page a reader prints. From the top:

- **Export menu** beside the title: a PNG of the chart, one combined CSV, "Create
  share link" (copies the URL with its filters) and "Print / Save as PDF". It is the
  page's only export. The CSV holds the daily trend and every ranked route the API
  returned.
- **Scope bar.** It is the one place the page's conditions are set and stated. A
  condition the trend report did not apply (`scope_applied`) shows greyed once it
  differs from its default.
- **Period block:**
  - Mean delay leads. It is compared with the past 90 days only when the overview's
    `headline.reference` stands.
  - Under it come the on-time rate, the share over 5 minutes late, and observations.
    Mean delay and observations are the overview's `headline` over every route.
  - The two shares pool the Routes table's rows, weighted by observations, because
    no response carries them for the whole agency. So they carry no comparison, and
    read "—" when no route reaches the table's `reliable_min_samples`.
  - One sentence states the basis: agency, period, days observed, and which routes
    the shares pool. When the data covers less of the period, it names the first and
    last day. Under a day-of-week or timetable filter it gives only the count, since
    the page cannot tell a filtered-out day from a gap.
  - **Mean delay by day**, a daily chart. Under it, the day that rose furthest above
    its 7-day moving average (`avg_min_smoothed`), that day's slowest routes, and a
    link to Time's trend for that day. With no such day, one link opens Time's trend
    over the same scope.
- **Routes to check:** the ten slowest routes as the Routes table's own rows
  (`route_table`, sorted by mean delay), so the bars and few-data marks match it.
  - Each row links to its route's page with the same scope.
  - A link under the list opens the Routes table sorted by mean delay. Its first rows
    are this list.
  - Each route's observation count shows only while the reader's statistics setting
    is on (`analysis-tab.md` ▸ The Routes table). The CSV always carries it.
- A collapsed definition block from the trend report's `definition`.

On paper, links and switches drop out: the print stylesheet hides the statistics
switch and the `.print-hide` links, and prints other links as plain text. The chart
and the list stay, because this is the printable period document.

## Saved analyses

- `?doc=saved` lists the analyses this browser saved for the agency
  (`savedAnalyses.ts`). One saved route opens that route's page; any other selection
  opens the Routes list.
- The list only reads and deletes. No screen adds to it.
- An entry is a filter, not a frozen result. Opening one queries today's data under
  that filter.
- A note tells these apart from "Saved views ▾" under the scope bar, which this view
  does not list, and points there for keeping filters. The names are the privacy
  policy's.

## Delay record

`delay_certificate` is shown as 遅延の記録（参考） / "Delay record (for reference)".

- It is the service's reference document, built from the operator's real-time
  feed. It is not a certificate issued by the operator. Its copy, CSV name and
  footnotes never use that word, and the card carries a disclaimer naming the
  operator. `tests/frontend/i18n_glossary.test.mjs` holds the copy to this.
- The type id, `doc=certificate` and the API keep the old name, so links and saved
  views keep working.
- The record's day and route are its whole scope, so it has no scope bar.

A reader works through four steps (`DelayCertificateLookup.tsx`):

1. **Day.** It stops at the agency's last data day; a later day is pulled back to it.
2. **Route.**
3. **Trip.** `GET /api/{agency_id}/delay_record/trips?date=&route=` lists every trip
   with a departure reading that day, late or not.
4. **Boarding stop.** `GET /api/{agency_id}/delay_record/stops?date=&route=&trip=`
   lists the trip's stops with their scheduled times and readings.

The rules behind the record (`pipeline/reports/delay_record.py`):

- **Delay at the boarding stop.** A trip can leave its first stop on time and a later
  stop late. So the record gives the departure delay at the chosen stop, and names
  the trip by its scheduled departure there, so the sentence adds up:
  「17:42発の便は、紙屋町東を8分遅れて発車しました（17:50）。」
- **Trips come from observations, not the timetable.** Only the loaded timetable is
  kept, so a day before it starts has no plan, yet the feed still recorded that day.
  A trip with no reading has no record and is not offered.
- **Trip labels.** A trip reads as its start and its last stop, without platform
  notes. The feed's `trip_headsign` sits beside it, never in place of the last stop:
  feeds fill it with a via point or a line name as often as a destination. It is
  dropped when it repeats the last stop.
- **The last stop.** Step 4 leaves out the trip's last stop when it has no reading,
  since a feed reports only an arrival there.
- **Times.** The scheduled time is the `scheduled_sec` stored with the reading, the
  schedule the delay was measured against, and the actual time adds the delay.
  - Without one, it is the timetable's departure.
  - Both sit in the service day (`service_day_offset`, `clock_to_sec`), so a feed's
    00:10 follows the evening. Times past 24:00 read as 翌00:12.
  - A reading's `scheduled_time` clock is never used. The aomori_regex ingest writes
    the trip's start time on every stop.
- **Timetable matching.** Stop names and the trip's start come from the loaded
  timetable only when it runs the trip that day (`running_trip_join`). Otherwise the
  trip is named by its earliest recorded time, its stops read 停留所（時刻表と照合できず）,
  and the record says it could not be matched.
- **No reading at the chosen stop.** The record gives no value, says the feed has none,
  and names the nearest recorded stops before and after with their delays.
- Each choice keeps the day and route it was made for, because a trip_id recurs on
  every day the trip runs.
- The response carries no prose. The sentences are the SPA's (`reports.certificate.*`).
- Both endpoints read one agency, day, route and trip from ClickHouse through the
  shared dedup (`build_dedup_ch_sql`). Every filter is a row-level predicate, so
  ClickHouse applies it in PREWHERE, and the day bounds which granules are read.

Under the lookup, 遅れた便の一覧 lists every route's late departures on the record's
day, with a CSV. It loads only when opened. It keeps one row per trip, at the trip's
earliest recorded stop, and says so. Feeds often send nothing for a first stop, so
each row also says whether the timetable starts the trip there (`stop_is_first`).

## Council report

**Frozen,** with its print layout and files: it keeps working, but nothing new is
built for it ([Audience and job](audience.md#frozen-features)). It is named
協議会向け報告 / "Council report" everywhere: its tab, subtitle, report row and printed
header.

- **Tiles** (`CouncilSummaryBlock.tsx`): on-time rate, early-departure rate, mean
  delay, observations (one per trip per stop), planned trips, service-delivered rate,
  and the comparison with other operators.
- **Planned days.** Planned trips, executed trips and the delivered rate count only
  the days a timetable plans: a count saved in `planned_trips_daily`, or else the
  loaded timetable's plan (`pipeline/planned_trips.py`).
  - When those days fall short of the period, the tile says so from `covered_days`
    and `window_days`, in the agencies board's words, and a footnote repeats it.
  - Days before the first save stay uncounted, because the reload that replaced
    their timetable erased their plan.
- **Missing rate.** A missing delivered rate shows "—" with its `delivered_missing`
  reason. A feed that sent no cancellation in the period or the 90 days before its
  end reads as not reporting cancellations, never as 100%.
- **On-time definition.** Footnotes name the tolerance in words and the preset by its
  reader name, never its identifier. The CSV preamble keeps the identifier beside
  the name, for comparing exports.
- **Comparability.** The report says whether the agency meets the agencies board's
  conditions ([Comparability gate](network-tab.md#comparability-gate)).
  - `compute_council_summary` takes the agency's row from the board's own cached
    `compute_network_summary` for the same dates. The report and the board read one
    result and cannot disagree, even before the board's cache expires.
  - So coverage stops at the board's `coverage_through`, not the agency's own last
    day, and the staleness and quality notes come from the same row.
  - The verdict uses the board's figures: whole agency, every day, the default
    preset. A route, day or time-band filter, or another tolerance, changes the
    on-time figures but never the verdict.
  - While the cached board does not list the agency, or cannot be built,
    `comparability` is null. The tile, footnote and CSV columns are left blank
    rather than guessed.
  - The tile reads Comparable or Not comparable, with the board's reason
    (`comparabilityReason.ts`). The server footnote
    (`format_council_summary_footnotes`) states the same verdict, and the CSV adds
    the verdict, reason code, coverage and interval columns.
- **Corridors.** After the figures, the report lists the corridors the agency runs
  along, with every operator's planned trips and the agency's share
  ([corridors.md](corridors.md#council-report)).
- **Route grades.** On screen, an admin also sees each route's grade for the newest
  issued month in the period
  ([route-report-card.md](route-report-card.md#the-council-reports-route-grades)).
  The grades stay out of the print, snapshots and files.
- **Printing.** An admin's print takes a frozen snapshot first and prints its link
  in the foot ([snapshots.md](snapshots.md#on-paper)).

## Excel and PowerPoint

**Frozen,** like the report they come from. [office-exports.md](office-exports.md)
holds the rules every office file shares: the header block, numeric and empty
cells, inert text, and `lang`.

- `GET /api/{agency_id}/reports/council_summary?format=xlsx` or `format=pptx` takes
  the report's usual query. Every reader gets both from the Export menu.
- The server writes both from the report's own JSON, the shape a snapshot freezes.
  A snapshot's files come from `GET /api/snapshots/{id}/export`
  ([snapshots.md](snapshots.md#office-files)), so live and frozen files share one
  code path.
- `pipeline/reports/council_layout.py` maps the report onto cells and slides. A
  council's own layout changes there.
- **Workbook sheets**, with stable ASCII names a formula can refer to:
  - `summary`: the headline, the figures, and every note but the corridor section's;
  - `corridors`: the corridor tables and notes, absent for a snapshot taken before
    the section existed;
  - `definitions`: the `DefinitionMeta` stamp, the timetables in force and the
    source mix;
  - `comparability`: the board's verdict, figures and thresholds, or a line saying
    there is none.
- **Slides**, three on the tracked template `pipeline/reports/templates/council.pptx`:
  the headline and its tiles, the corridor places, then the definitions and caveats
  with the comparison verdict first. Each footer carries the method version and the
  data credit.
- Under a filter that narrows the on-time figures but not the planned ones, those
  figures and the verdict are labelled "whole agency", as on screen.
- A text cell holds at most 4,000 characters (`api/office_files.py`), and a corridor
  table at most 5,000 rows (`council_layout.py`).

## Print credit

Every printout of an agency page ends with the credit for the open data behind it:
the period summary, the council report, the delay record, and any other screen sent
to print.

- `PrintCredit` (`frontend/src/components/PrintFrame.tsx`) credits only the source
  the agency's `feed_url` falls under (`dataSourceOf`).
- Paper keeps no link, so each linked name is followed by its URL in parentheses
  (`creditText`). A credit sentence keeps its linked names out of other parentheses,
  where a URL would read as part of the text.
- The council and delay-record CSVs end their preamble with the same credit. The
  period summary's combined CSV starts at its header row and has none, so importers
  keep reading the same shape.
- `frontend/src/components/dataSources.json` is the one source list. The help page,
  the welcome footer, the print credit and the server's CSVs
  (`pipeline/data_sources.py`) all read it, and the server reads the same `credits.*`
  locale keys. `tests/fixtures/data_source_credit_lines.json` pins both renderers.

## Request path

| What | Endpoint | Source |
|---|---|---|
| Daily chart | `GET /api/{agency_id}/reports/trend` | `compute_trend_series` |
| Ten slowest routes, pooled shares | `GET /api/{agency_id}/reports/route_table?sort=avg` | `compute_route_table` |
| Combined CSV's route rows | `GET /api/{agency_id}/reports/ranking` | `compute_ranking` |
| Mean delay and observations | `GET /api/{agency_id}/overview/summary` | the overview's `headline` |
| Agency name in the basis sentence | `GET /api/agencies` | Postgres |
| Delay record steps | `GET /api/{agency_id}/delay_record/trips`, `/stops` | `pipeline/reports/delay_record.py` |
| Council report and delay record | `GET /api/{agency_id}/reports/council_summary`, `/delay_certificate` | `pipeline/reports/council.py` |

The trend and route reports read precomputed `agg_*` tables by default and scan
ClickHouse live when a filter needs it, such as a time band. The CSV, PNG, share link
and print work on data already in the browser.

## Where the code lives

- `frontend/src/tabs/SavedExportTab.tsx`: the shell, the `doc` strip and which screen
  each view renders.
- `frontend/src/tabs/ReportsHomeTab.tsx`: the period summary and saved analyses.
- `frontend/src/components/analysis/DelayCertificateLookup.tsx` and
  `CouncilSummaryBlock.tsx`: the delay record and the council report on screen.
- `pipeline/reports/council.py` and `pipeline/reports/delay_record.py`: the two
  documents' figures.
- `frontend/src/components/PrintFrame.tsx`: the print header, footer and credit.

The period summary's strings are in the `design` namespace
(`frontend/src/i18n/design.ts`); the heading and strip use `saved.*`.

## How to verify

- Frontend: `ReportsHomeTab.test.tsx`, `SavedExportTab.test.tsx`, and
  `components/analysis/workflows.test.tsx`.
- Backend: `tests/api/test_reports.py` and `tests/unit/test_reports_rounding.py`.
- By hand, run `make serve` and `make frontend-dev` against a database you own, not
  the shared dev one (`AGENTS.md` ▸ Hard rules). Open Reports, change the scope, then
  follow the route and Time links. Try each Export item, and open `?doc=saved`.
