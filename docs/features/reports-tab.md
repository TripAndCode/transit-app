# Reports tab

English | [日本語](reports-tab.ja.md)

Printable period summary: the period's mean delay with three companion
figures and their basis, beside a daily mean-delay chart with its spike
named, the ten slowest routes over the shared filter range, one Export menu
beside the title (chart PNG, combined CSV, share link, browser print/PDF),
and browser-local saved-analysis bookmarks — plus a link out to Time for
deeper reports.

The slowest-routes table shows each route's observation count only while the
reader's statistics setting is on (`analysis-tab.md` ▸ The Routes table); the
combined CSV always carries it.

## How a user reaches it

- Route: Reports at `/agencies/:agencyId/reports`, rendered by
  `frontend/src/tabs/SavedExportTab.tsx` (`React.lazy`-loaded). The `doc`
  search param picks one of four views, and the screen's strip links to
  each:
  - no `doc` — the printable period summary (the default);
  - `doc=saved` — the saved analyses;
  - `doc=council` or `doc=certificate` — the export documents. A `report`
    param naming an export type (`council_summary`, `delay_certificate`)
    also opens this view;
  - `doc=revisions` — the timetable revisions compared stop by stop
    (`RevisionsView`), described in [annotations.md](annotations.md).

  A leftover `view` param on this URL is replaced by its `doc`.
  `/agencies/:agencyId/saved` redirects here the same way (`savedTarget` in
  `frontend/src/routes/destinations.ts`): `view=saved` becomes `doc=saved`,
  `view=reports` becomes `doc=council`, and `report=<export type>` becomes
  its `doc`. `/agencies/:agencyId/reports/:reportType` goes to the screen
  that hosts the type (see `docs/features/analysis-tab.md`), or here with
  `doc=council` / `doc=certificate` for the two export types.
- Rail nav link: the Reports entry, last in
  `frontend/src/components/sidebarNavItems.ts`'s `SIDEBAR_NAV_ITEMS`
  (`nav.reports` — "Reports" / "レポート"). On a phone it sits in the More
  sheet.
- The period summary and `doc=saved` views render
  `frontend/src/tabs/ReportsHomeTab.tsx`, which reads the same `doc` param;
  the export documents render `AnalysisTab` with the two export types,
  opening `delay_certificate` for `doc=certificate` and `council_summary`
  otherwise.
- Every view keeps the one heading, レポート / "Reports", and the one line
  under it (`saved.subtitle`), so switching documents does not change what
  the screen says it is for. Only the period summary puts actions beside the
  title: its Export menu, which `ReportsHomeTab` renders into the header
  through `ReportsActionsSlotContext`
  (`frontend/src/components/reportsActionsSlot.ts`).
- The strip's labels are 期間のまとめ / "Period summary", 保存した分析 /
  "Saved analyses", 協議会向け報告・遅延の記録 / "Council report & delay record"
  and 時刻表の改正 / "Timetable revisions" (`saved.view_*`).
- Users see `delay_certificate` as 「遅延の記録（参考）」 / "Delay record (for
  reference)". It is the service's reference document built from the
  operator's real-time feed, not a certificate issued by the operator, so its
  copy, CSV file name and footnotes never use that word, and the
  printable card carries a disclaimer naming the operator. The type id, the
  `doc=certificate` param and the API keep the old name so links and saved
  views keep working. `tests/frontend/i18n_glossary.test.mjs` holds the copy
  to that name.
- The delay record is four numbered steps
  (`frontend/src/components/analysis/DelayCertificateLookup.tsx`): the day,
  which stops at the agency's last data day (a typed later day is pulled back
  to it), the route, the trip, then the stop the passenger boarded at. A trip
  that leaves its first stop on time can still leave a later stop late, so the
  record gives the departure delay at the chosen stop and names the trip by its
  scheduled departure from that stop, so the sentence's figures add up:
  「17:42発の便は、紙屋町東を8分遅れて発車しました（17:50）。」, with 定刻に / 早く for
  a departure on time or early. The trip's start and where it runs to are the
  record's 「便」 line. Two endpoints serve the last two steps
  (`pipeline/reports/delay_record.py`):
  - `GET /api/{agency_id}/delay_record/trips?date=&route=` lists every trip
    of the route with a departure reading that day, late or not, ordered by
    departure, each as 「17:42発 広島駅行き（旧道・八丁堀経由）」: its start, its last
    stop without platform notes (`normalize_stop_name`), and the feed's
    `trip_headsign` beside it. Feeds fill the headsign with a via point, a line
    name or a route code as often as a destination, so it never stands in for
    the last stop, and it is dropped when it only repeats it. The list comes from the day's observations, not the timetable:
    only the loaded timetable is kept, so a day before it starts has no plan,
    while the feed still recorded that day's trips. A trip with no reading has
    no record and is not offered (「一覧にない便は、この日のリアルタイムデータに記録が
    ありません。」).
  - `GET /api/{agency_id}/delay_record/stops?date=&route=&trip=` lists the
    trip's stops in order, each with its scheduled time and its departure
    reading or none. Step 4 marks the recorded ones 「（記録あり）」 and leaves out
    the trip's last stop when it has no reading, since a feed reports only an
    arrival there.

  Both read one agency, one service day, one route (and one trip) from
  ClickHouse through the shared dedup (`build_dedup_ch_sql`: the latest
  plausible poll per stop event, inside the delay clamp), with every filter a
  row-level predicate, so ClickHouse applies it in PREWHERE before any
  aggregation. `updates` sorts by `captured_at` ahead of `route_code` and
  `trip_id`, so the day bounds which granules are read and the route and trip
  filter rows within them. A stop's scheduled time is the `scheduled_sec`
  the static join stored with its reading, the schedule the delay was measured
  against, so the actual time is that plus the delay; without one it is the
  timetable's departure there. Both are placed in the service day the same
  way (`service_day_offset` / `clock_to_sec`), so a feed's un-extended
  「00:10」 sits after the evening, beside a timetable 「24:15」. A reading's `scheduled_time` clock is never
  used: the aomori_regex ingest writes the trip's start time (from its
  trip_id) on every stop. Times past 24:00 read as the next day's
  (「翌00:12」).

  Stop names, the trip's start and where it runs to come from the loaded
  timetable only when it runs the trip on the record's day (`pipeline.planned_trips.running_trip_join`, the running rule
  planned trips count by). Otherwise step 3 names the trip by its earliest
  recorded time 「最初の記録 18:04（時刻表と照合できず）」, never as its start; its
  stops read 「停留所（時刻表と照合できず）」 with their scheduled times; and the
  record says the trip could not be matched. A chosen stop with no departure
  reading gets no value: the record says the real-time data has none and names
  the nearest recorded stops before and after it with their delays. Each
  choice keeps the day and route it was made for, because a trip_id recurs on
  every day the trip runs. The response carries no server text; the record's
  sentences are the SPA's (`reports.certificate.*`).
- Staff open 「遅れた便の一覧（各便の最初に記録された停留所での遅れ）」 under the
  lookup: every route's late departures (the report's default threshold) on the
  day the lookup shows, fetched only once the section is opened, with that
  day's CSV. It is `delay_certificate`, which keeps one row per trip at its
  earliest recorded stop (`argMin(…, stop_sequence)`), and the list says so in
  its heading and a note. A feed often sends nothing for a trip's first stop,
  so each row also says whether the loaded timetable starts the trip there
  (`compute_delay_certificate`'s `stop_name`/`stop_is_first`, named only when
  the loaded timetable runs the trip that day, as above); the CSV keeps both
  columns. The record's day and route are its whole scope, so this document has
  no scope bar.
- The council document's planned trips, executed trips and service-delivered
  rate count only the days a timetable plans: a day's count saved in
  `planned_trips_daily` while its timetable was loaded, or else the loaded
  timetable's plan for it (`pipeline/planned_trips.py`). When those days fall
  short of the period, the planned-trips tile says 「※時刻表に計画がある16/30日分」
  from the response's `covered_days`/`window_days`, the same wording as the
  agencies board, and a footnote repeats it. Days from before the first save
  stay uncounted: the reload that replaced their timetable had already erased
  their plan.
- The council document's tiles are 定時率, 早発率 (naming the threshold it counts
  past, the definition's `early_departure_sec`), 平均遅延, 観測数（停留所単位）
  (one observation per trip per stop, so far larger than the planned trips), 計画便数,
  運行率 and 他事業者との比較 (`frontend/src/components/analysis/CouncilSummaryBlock.tsx`). A
  missing 運行率 shows 「—」 with the response's `delivered_missing` reason in
  the agencies board's words (`network.delivered_missing.*`), and the server's
  footnote (`format_council_summary_footnotes`) gives the same reason. A feed
  that sent no cancellation in the period or the 90 days up to its end reads
  「運行率：—（この配信は運休を伝えていません）」, never a 100% that measures
  nothing. The
  on-time definition footnote states the tolerance in words and a preset by
  its reader's name, never its identifier: by default 「定時の定義（業界標準）：
  定刻から5分以内の遅れと、1分以内の早発」, and under `legacy_60s`
  「定時の定義（従来の基準）：定刻から1分以内の遅れ（早発も定時として数えます）」.
  The CSV preamble keeps the identifier for comparing exports, with the same
  name beside it (`プリセット=standard_m1_p5（業界標準）`). A window is named
  as its preset however the request spelt it, so the scope's `early=any&late=60`
  reads as `legacy_60s`.
  The next footnote defines the early-departure rate,
  「早発率：定刻より1分を超えて早く発車した割合」; the CSV puts 早発率(%) after
  運行実績率(%), and its preamble names the threshold
  (早発率=60秒を超える早発の割合). Each figure keeps to one
  line (`white-space: nowrap`), so a phone never breaks a number in two.
- The council document says whether the agency's figures meet the agencies
  board's comparability conditions, as defined in
  [network-tab.md's Comparability gate](network-tab.md#comparability-gate).
  - `compute_council_summary` takes its agency's row from the board's own
    cached `compute_network_summary` for the same dates, so the council
    report and the board read one result and cannot disagree, even in the
    minutes after an analyze run before the board's cache expires. Coverage
    therefore stops at the board's `coverage_through` (see network-tab.md),
    never at this agency's own last day. The staleness note and the
    data-quality share come from the same row, so the quality note and a
    `clamp_high` verdict print one share.
  - While the cached board does not list the agency yet (one added without
    the agencies API, which invalidates the board), or the board cannot be
    built (a failure reading any agency's figures), `comparability` is null.
    The tile, the footnote and the CSV columns are then left out or blank
    rather than guessed, and the report reads its staleness and quality share
    for its own agency.
  - The verdict reads the board's figures: the whole agency, every day of the
    period and the board's on-time definition, the default preset
    (`standard_m1_p5`). A route, day, service or
    time-band filter, or another tolerance, changes the on-time figures but
    never the verdict. The agency-wide footnote lists the comparison among the
    whole-agency figures, and under another tolerance a footnote says the
    comparison keeps the definition shared by every operator.
  - The response carries it as `comparability`: `comparable`, `reason` (the
    board's `comparable_reason` codes), `coverage_pct` with its
    `observed_trips`/`coverage_planned_trips`, `ci_low`/`ci_high`,
    `clamp_pct`, the board row's `planned_trips`/`delivered_missing` (which
    say why coverage could not be measured, so the reason comes from the
    same read as the verdict) and the gate's `thresholds`.
  - The tile 他事業者との比較 / "Comparison with other operators" reads
    比較できます / "Comparable" or 比較できません / "Not comparable". Under
    "Not comparable" it gives the reason in the board's words
    (`unrankedReason` in `frontend/src/components/comparabilityReason.ts`,
    shared with the board).
  - The server footnote states the same verdict
    (`format_council_summary_footnotes`): 「※他事業者との比較: 比較の条件を満たします
    （観測カバー率 90.0%、定時率の95%信頼区間 87.8–91.8%）」. When the agency
    fails a check, it reads 「…条件を満たしません。観測カバー率 41.0%（70%未満）。
    この事業者の数字を他事業者と順位付けて比べないでください。」. The reasons use
    the board's words and its printed rounding. While every figure is the
    feed's predicted delays, an agency whose data passes every check reads
    「…条件を満たしません。値はフィードの予測遅延（観測した通過時刻とのずれが事業者ごとに異なる）。…」
    (`predicted_basis`).
  - The CSV appends 他事業者と比較できる (はい/いいえ), 比較できない理由 (the reason
    code), 観測カバー率(%) and the interval's 下限/上限 after the six on-time and
    delivery columns (定時率 through 運行実績率). The Japanese footnote rows put
    the reason in words.
- After its figures and prose, the council document lists the corridors the
  agency runs along, by name, with every operator's planned trips, the
  agency's share and its own figures per place
  ([corridors.md](corridors.md#council-report)).
- On the live screen, an admin also sees each route's grade for the newest
  issued month the period reaches
  ([route-report-card.md](route-report-card.md#the-council-reports-route-grades)).
  It is admin-only, and stays out of the print, snapshots and the Excel
  and PowerPoint files.
- The document is called 協議会向け報告 / "Council report" wherever it is
  named: its tab, its subtitle, the report row and the printed header.
- An admin's print of the council report takes a frozen snapshot of it and
  prints the snapshot's link in the foot ([snapshots.md](snapshots.md#on-paper)).
- The council report's Export menu, for every reader, also downloads it as an
  Excel workbook and as three PowerPoint slides
  ([Excel and PowerPoint](#excel-and-powerpoint)).
- Every printout of an agency page ends with the credit for the open data
  behind it. That covers the period summary, the council report, the delay
  record and any other screen sent to the browser's print. The credit is
  `PrintCredit` (`frontend/src/components/PrintFrame.tsx`), placed at the end
  of `<main>` in `App.tsx` and hidden on screen like the print header.
  - It credits only the source the agency's `feed_url` is published under
    (`dataSourceOf`): Aomori City Bus's CC BY credit with its modification
    note, or the Hiroshima Bus Association's CC0 courtesy credit.
  - Paper keeps no link, so each linked name is followed by its URL
    (`creditText`, in the `credits.link_with_url` pattern). That URL sits in
    parentheses, so a credit sentence keeps its linked names out of any
    other parentheses; a URL nested inside them would read as part of the
    text around it. Both renderers' tests check it.
  - The council and delay-record CSVs carry the same credit as their last
    preamble row (see `docs/features/analysis-tab.md`).
  - The period summary's combined CSV starts at its header row and gets no
    credit, so whatever imports it keeps reading the same shape.
  - `frontend/src/components/dataSources.json` is the one source list. The
    help page, the welcome footer, the print credit, the feed-host guard
    test and the server's CSVs (`pipeline/data_sources.py`) all read it. The
    server reads the credit sentences from the same `credits.*` locale keys,
    and both renderers are pinned to
    `tests/fixtures/data_source_credit_lines.json`.

What the user sees/does:

- **Summary view** (default):
  - An **Export menu** beside the Reports title
    (`frontend/src/components/ExportMenu.tsx`) holding the page-level
    actions: a PNG of the trend chart, a combined CSV (trend + ranking rows),
    a "Create share link" item that copies the current URL with its filter
    query string, and "Print / Save as PDF" (`window.print()`).
  - **Scope bar** — `frontend/src/components/scope/ScopeBar.tsx`, the one
    place the page's conditions are set and stated; a condition the trend
    report's `scope_applied` did not use shows greyed once it differs from
    its default.
  - **Period block** — one block holding the period's figures beside the
    chart they sum up:
    - **Mean delay** leads, larger than the rest, compared with the past 90
      days by the overview's `headline.reference` and a `ReferenceChip`,
      only when the reference stands.
    - Under it, three figures: on-time rate, share over 5 minutes late and
      observations. Mean delay and observations are the overview summary's
      `headline` (every route); the two shares pool every route of the
      Routes table (`route_table`, observed at least `reliable_min_samples`
      times) weighted by observations, since no response carries them for
      the whole agency. The shares carry no comparison because no response
      holds an agency-wide reference for them. When no route reaches the
      floor, the two shares show "—".
    - Then one sentence on their basis: the agency and the selected period,
      the number of days observed, and which routes the shares pool (or why
      none). When the days with data cover less of the period, the sentence
      also names the first and last of those days. Under a day-of-week or
      timetable filter it gives only the count, because the filter itself
      leaves out whole days and the page has no calendar to tell those from
      a gap in the data.
    - Beside them, **Mean delay by day**: a daily line chart
      (`frontend/src/components/analysis/PeriodChart.tsx`). Under it, a
      heading names the day whose mean rose furthest above its 7-day moving
      average (`avg_min_smoothed`): the spike a reader of the chart asks
      about. A short list of that day's `top_offenders` follows, each route
      with its mean delay, then one link, "See <date> on Time", that opens
      Time's `trend` report (`time?report=trend`) for that day alone. When
      no day rose above its average, there is no heading or list, and the
      one link opens Time's `trend` report over the same scope.
  - **Routes-to-check section** — the ten slowest routes as the Routes
    table's own rows (`ReportTable` over `route_table`, sorted by mean
    delay), so the bars, labels and few-data marks match it. The route cell
    links to the route's dossier
    (`/agencies/:agencyId/routes/<route_code>`) with the active scope's query
    string, and the row highlights as one; there is no per-row button. When
    there are more, a line says how many of how many are shown. A link under
    it opens the Routes table over the same scope and sorted by mean delay
    (`routes?sort=avg`), so its first rows are this list.
  - Links and switches do not print: the print stylesheet (`global.css`'s
    `@media print`) hides the statistics switch, the `.print-hide` links and
    the route cell's chevron, and drops the links' colour and underline while
    keeping their text. The chart and the list are part of the printable
    period document; each points to its home instead.
  - The Export menu is the page's only export; its CSV still holds every
    ranked route the API returned.
  - A `DefinitionMetaBlock`, the page's one collapsed disclosure (on-time/late
    tolerance, measurement point, dedup rule, exclusion threshold) from the
    trend report's `definition` field. The period and routes are in the
    print header and the scope bar.
- **Saved view** (`?doc=saved`) — lists this browser's saved analyses for
  the current agency (`frontend/src/components/analysis/savedAnalyses.ts`),
  each opening with its saved filter query through `routesHref`: one saved
  route opens that route's dossier, any other selection the Routes list.
  The list only reads and deletes: nothing adds to it any more. An
  `EmptyState` ("No saved analyses in this browser") shows when none exist
  for this agency. A note under the local-only one tells these
  「保存した分析」 apart from 「保存したビュー」, the browser-local views kept
  under the scope bar's "Saved views ▾", which this tab does not list, and
  points there for keeping filters from now on; the names are the privacy
  policy's. Bookmarks are
  browser-local filter snapshots, not immutable historical results —
  opening one re-queries the API with today's data under that filter.

## Excel and PowerPoint

**Frozen,** with the council report it writes from: both stay in the code and keep
working, but nothing new is built for them; [Audience and job](audience.md#frozen-features)
says why.

The server writes both files from the council report's own JSON response,
the shape a snapshot freezes, so a live file and a snapshot's file come from
one code path. `GET /api/{agency_id}/reports/council_summary?format=xlsx` or
`format=pptx` takes the report's usual query. The whole file is Japanese
unless `lang=en` asks for English; the menu passes the UI's language. The
route table also answers `format=xlsx`, and takes a 様式 preset as `layout=`
([office-exports.md](office-exports.md)); any other report answers 400 to
either format. A council snapshot's files come
from `GET /api/snapshots/{id}/export?format=xlsx|pptx&lang=`
([snapshots.md](snapshots.md#office-files)). Both routes build the file off
the event loop.

`pipeline/reports/council_layout.py` is the one place the report is mapped
onto cells and slides, with every heading in Japanese and English; a council's
own layout (様式) changes there.

- **Workbook** (XlsxWriter). Every sheet opens with a header block: the
  document, agency, period, filter, method version, the snapshot's id and
  time when it is one, when the figures were computed, and the data credit.
  The sheets, by stable ASCII names a spreadsheet formula can refer to:
  - `summary`: the headline sentence, the figures (label, value, unit), and
    every note of the report text but the corridor section's;
  - `corridors`: the corridor section's two tables, from
    `formatter.council_corridor_tables`, the source the CSV's are written from
    too, and the section's notes. Left out for a snapshot taken before the
    section existed;
  - `definitions`: the `DefinitionMeta` stamp: method version, build time,
    source, value basis, the on-time window under its reader name and its
    code, then the timetables in force and the source mix as tables;
  - `comparability`: the agencies board's verdict, its figures and its
    thresholds, or a line saying there is none.

  There is no `routes` or `by_hour` sheet: the council document has no route
  table and no hourly figures. The route grades the live screen shows an
  admin stay out of the files.
- **Numbers.** A figure is a numeric cell. A figure that is unknown or
  withheld (a plan that could not be read, a rate the feed cannot measure, a
  corridor figure the gate withholds) is an empty cell, never 0, and the
  sheets say so.
- **Whole agency.** Under a filter that narrows the on-time figures but not
  the planned and delivered ones (the screen's `plannedIsWider`), those
  figures and the verdict are labelled 事業者全体 / "whole agency", as on the
  screen.
- **Reasons.** A verdict's or a corridor place's reason quotes the thresholds
  the response carries, so a snapshot's file states the thresholds it was
  judged by.
- **Slides** (python-pptx, on the tracked template
  `pipeline/reports/templates/council.pptx`, 16:9 in neutral greys;
  [office-exports.md](office-exports.md#slide-template)):
  - the headline, its figures as tiles, and the comparison verdict as a tile;
  - the operator's figures at each corridor place (the first 10, labelled)
    with the section's notes under them, or the section's own words (the
    first 14 lines, then a pointer to the `corridors` sheet);
  - the definitions and caveats, the comparison verdict first so the cap
    never drops it (the first 14 notes, then a pointer to the `summary`
    sheet).

  Each slide's footer carries the method version, the snapshot's id when it
  is one, and the whole data credit with its licence.
- **Safety** (`api/office_files.py`). Agency, corridor, place and timetable
  names come from feeds and admins. Every workbook text cell gets the CSV's
  `inert` rule and is written as a string with XlsxWriter's formula and URL
  detection off, so none becomes a formula, an external reference or a
  hyperlink. Identifiers the server mints (method version, snapshot id) are
  written as they are, as strings. Characters XML cannot hold are dropped, a
  cell keeps at most 4,000 characters, and a corridor table at most 5,000
  rows.

## Request path

| Frontend hook (`frontend/src/api/hooks.ts`) | Endpoint | Data source |
|---|---|---|
| `useReport(agencyId, "trend", ctx)` | `GET /api/{agency_id}/reports/trend` (`api/routers/reports.py: get_report`) | `pipeline/reports/rankings.py: compute_trend_series()` — precomputed `agg_daily_trend` by default, falling back to a live ClickHouse scan for a `time_band`-narrowed request. Same function the Analysis tab's `trend` report and the Ask tab's `trend` tool call. |
| `useReport(agencyId, "ranking", ctx)` | `GET /api/{agency_id}/reports/ranking` (`api/routers/reports.py: get_report`) | `pipeline/reports/rankings.py: compute_ranking()` — same `agg_*`-fast-path-with-live-fallback pattern as `trend`. Takes the endpoint's default observation floor (`reliable_min_samples` in the response), which the section states under its table; the Routes screen's ranking is where thinly observed routes can be included. |
| `useAgencies()` (only used for the current agency's display name in the section heading) | `GET /api/agencies` (`api/routers/agencies.py`, not scoped under `/api/{agency_id}`) | Static agency metadata from Postgres. |

Saved-analysis reads/deletes and the CSV/PNG/share-link/print actions are
entirely client-side — they read `trend`/`ranking` data already in memory rather
than issuing their own requests.

## Key files

**Frontend**

| File | Role |
|---|---|
| `frontend/src/tabs/SavedExportTab.tsx` | Reports shell: the one heading, the `doc` strip, the `view` → `doc` replacement, and which screen each document renders |
| `frontend/src/tabs/ReportsHomeTab.tsx` | Period summary and saved views: the period block (mean delay, three figures, their basis, the daily chart and its spike), the ten slowest routes, saved-analysis list |
| `frontend/src/components/reportsActionsSlot.ts` | `ReportsActionsSlotContext`: the place beside the Reports title where the period summary renders its Export menu |
| `frontend/src/components/ExportMenu.tsx` | The header Export menu: chart PNG, combined CSV, the server's Excel and PowerPoint files where a screen names an endpoint for them, share link, print, and an admin's frozen snapshot where a screen offers one ([snapshots.md](snapshots.md)) |
| `frontend/src/components/PrintFrame.tsx` | What a printout adds: `PrintFrame`'s header (agency and scope) and footer (print time, and the slot for a screen's own line: an admin's council report print puts its snapshot link there, [snapshots.md](snapshots.md#on-paper)), and `PrintCredit`'s data-source credit at the end |
| `frontend/src/components/dataSources.ts`, `dataSources.json` | The open-data source list, `dataSourceOf` (feed URL → source) and `creditText` (a credit as plain text with its URLs) |
| `frontend/src/routes/destinations.ts` | `savedTarget` (`view` → `doc`), and the `routeHref`/`routesHref`/`reportHref` links out of this screen |
| `frontend/src/components/analysis/PeriodChart.tsx` | Daily mean-delay trend chart |
| `frontend/src/components/analysis/savedAnalyses.ts` | Browser-local saved-analysis read/delete |
| `frontend/src/components/analysis/csv.ts` | `downloadCsv()`, the browser-side CSV download this screen shares with the route dossier, Live and Ask (the `AnalysisTab` screens link to the API's `?format=csv` instead) |
| `frontend/src/components/DefinitionMetaBlock.tsx` | Renders the on-time/late definition metadata block |
| `frontend/src/components/scope/ScopeBar.tsx` | The scope bar and its popovers |
| `frontend/src/api/hooks.ts` | `useReport`, `useAgencies` |

**Backend**

| File | Role |
|---|---|
| `api/routers/reports.py` | `GET /reports/{report_type}` (shared with the Analysis tab) |
| `pipeline/reports/rankings.py` | `compute_trend_series()`, `compute_ranking()` |
| `pipeline/reports/definition.py` | Definition metadata resolved into every report's `definition` field |
| `pipeline/data_sources.py` | `credit_line` — the data-source credit a report CSV's preamble ends with |
| `pipeline/analyze.py` | Builds `agg_daily_trend` and the ranking aggregates this tab reads |

## How to verify manually

**Automated tests:**

- Frontend: `frontend/src/components/analysis/workflows.test.tsx` (renders
  `ReportsHomeTab` and `RouteAnalysisTab` together on their real routes,
  including a saved analysis opening its route's dossier),
  `frontend/src/tabs/ReportsHomeTab.test.tsx` (the routes-to-check →
  dossier link, and the scoped links to the Routes table and Time's trend),
  `frontend/src/tabs/SavedExportTab.test.tsx` (the `doc` views, the one
  heading, the actions beside it on the period summary only, and the
  `view` → `doc` replacement).
- Backend: `tests/api/test_reports.py`, `tests/unit/test_reports_rounding.py`
  (both shared with the Analysis tab, since both read the same
  `/reports/{report_type}` endpoint).

**Manual click-through** (`make serve` + `make frontend-dev`):

1. `make bootstrap && make serve` (+ `make frontend-dev`). Load and analyze
   data first: `make fetch-ingest` (or `make load_static` before `ingest_live`),
   then `make analyze` for the agency. These write; run them against a
   database you own, not the shared dev database (see `AGENTS.md` ▸ Hard
   rules).
2. Click "Reports" in the rail → URL `/agencies/:agencyId/reports`;
   expect the trend chart and routes-to-check table to populate (or the
   empty state with no data).
3. Change the scope bar's period / days / time / routes —
   expect both sections to refetch.
4. Click a route in the routes-to-check table —
   expect navigation to that route's dossier,
   `/agencies/:agencyId/routes/<route_code>`, carrying the same filter.
5. Click "See <date> on Time" under the chart (or "The trend by day and hour
   on Time" when no day is named) — expect
   navigation to `/agencies/:agencyId/time?report=trend` carrying the same
   filter, its period narrowed to the named day; click "Every route on the Routes table" — expect the Routes table
   with the same filter, its first rows this list.
6. Confirm the sections carry no download buttons of their own; open the
   "Export" menu beside the Reports title and, under "Download", choose "CSV (.csv)" —
   expect one combined file holding every ranked route, and "PNG image" —
   expect an image of
   the trend chart.
7. In the "Export" menu, choose "Create share link" — expect a
   clipboard-copy confirmation; paste the URL in a new tab and confirm the
   same filter loads.
8. In the "Export" menu, choose "Print / Save as PDF" — expect the browser
   print dialog.
9. Switch to the "Saved analyses" view → URL
   `/agencies/:agencyId/reports?doc=saved`; expect any bookmarks this
   browser saved earlier for this agency to appear, each linking back to
   its route's dossier with its saved filter, and the note to point at
   "Saved views ▾" for keeping filters; delete one and confirm it
   disappears.

## i18n

- The period summary's and saved view's strings come from the `design` i18n
  namespace (`frontend/src/i18n/design.ts`, loaded via
  `useTranslation("design")`); the screen's heading and `doc` strip use
  `saved.*` in `frontend/src/i18n/locales/{ja,en}.json`.
  `docs/features/route-analysis-tab.md`'s i18n section describes how its
  `ja`/`en` key parity and wording are checked.
- Every report response carries the same `definition` block described in
  `docs/features/analysis-tab.md`'s "The definition stamp" section; this tab renders it through
  the shared `DefinitionMetaBlock` component rather than duplicating that
  logic.
