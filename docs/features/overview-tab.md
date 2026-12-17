# Overview tab

English | [日本語](overview-tab.ja.md)

Pulse is the agency's period summary: how service ran over the chosen period, and
what changed. Read this before changing the screen, its summary endpoint, or the
90-day reference it shares with Routes. The realtime map is Live (`map-tab.md`).

## What the screen shows

Pulse lives at `/agencies/:agencyId/pulse` and is the default landing. A bare
agency URL and an agency picked from the onboarding list both open it. It is
first in the sidebar and first in the phone tab bar, followed by Routes, Time,
Reports and More. Old URLs that redirect here are listed in
`frontend/src/routes/legacyRedirects.tsx`.

Each figure appears once, in three full-width tiers:

- **Verdict block.** A story sentence judges the headline against the trailing
  reference. A note gives the latest day's standing and names any annotation
  that covers it. A pointer to the on-time rate links to Routes sorted by
  on-time rate.
- **Tier 1.** The figure card holds the average delay through the period's last
  day with data, one comparison line, and a sentence on the figure's definition
  and basis ("Based on N observations on D days."). Beside it, "Average delay by
  day" draws the daily averages with a line at the period's average, and links to
  Time's trend report. With under two days of data there is no line to draw. The
  trend card is then left out and its link moves into the figure card.
- **Tier 2.** Two fact cards: the heaviest hour, which links to Time, and the
  count of routes averaging a set number of minutes late. That count is a button
  that scrolls to Routes to check, not a link. Beside them are "By service day"
  and "Delay concentration".
- **Tier 3.** Routes to check: the first five rows of the Routes table, worst
  average delay first, over the headline's window. Its link opens the Routes
  table with the same scope and sort.

Every link to another screen carries the current scope. Each short answer here
has a full home elsewhere: which routes on Routes, which hours and the trend on
Time, weekday against weekend on Compare.

Rules the layout keeps:

- **The period is stated once,** in the scope bar. The line under the title asks
  the screen's question instead. A card names its window only when the headline's
  last day with data falls short of the period's end. Then the basis sentence,
  the late-routes fact and the Routes to check title say which window they cover.
  Days a scope filter leaves out inside that window are counted in the basis
  sentence, never shown as a range.
- **No feed status on Pulse.** The shell's `DataFreshness` strip is the one place
  the app says how fresh the data is.
- **Calm colours.** Fact values print in ink. The concentration bars use one
  neutral tone because they show a share of the delay, not minutes.
- **Concentration stays here.** The Routes table has no sort by share of the
  period's total delay, so the share appears on this card alone. The card shows
  the top five routes and the routes getting worse or better. Clicking it opens
  the top 20 with a Lorenz curve and the definition, including which routes the
  share leaves out.
- **The previous-window baseline is not shown.** `baseline_avg_min` and
  `delta_*` stay in the payload, but no screen draws them.
- **Unused scope conditions grey out.** A condition the summary reports as
  unused (`scope_applied`) shows greyed once it differs from its default.

Smaller pieces:

- **First-visit tour.** Three steps on meaning, not controls: what one delay is,
  what on time means, and what the screen counts. Pulse applies no on-time
  window, so the second step uses the window its Routes link carries. Finishing,
  ×, or Escape stores `transit.pulseTourSeen`. "Later" closes it for this visit.
  The tour mounts only where the figures render, so its anchors always exist.
- **Inline definitions.** Each fact card and the Routes to check heading has an
  ⓘ popover: one or two sentences that match the user manual, then a link to the
  manual section. `manualAnchors.test.tsx` checks that every link hits a heading.
- **Empty state.** It shows when the range has no headline observations, no
  concentration routes and no day-type split. Movers and the heaviest hour don't
  count; `OverviewTab.tsx` says why. An agency that has never collected data is
  offered another agency. Any other empty range lists why the filters leave
  nothing and how to recover.

## Trailing reference

The trailing reference is the agency's usual level: the headline's own figure
over the 90 days that end the day before the period, under the same scope. It is
the screen's one baseline. The comparison line, the story sentence and a neutral
chip (better, about the same, worse) all come from it.

- A change under 0.1 min or under 5% is about the same (`storySentence.ts`).
- When either average is below 0 min, nothing is judged. Departures then run
  early on average, and a lower figure is no longer a better one.
- A withheld reference shows its reason in the reference line, with no story
  sentence and no chip. A missing one shows no line at all.

The reference is withheld with a reason code:

| Reason | When |
|---|---|
| `insufficient_days` | The feed has data on fewer than four fifths of the window's selected days. Coverage counts days the feed was collected, not days the scope's routes ran. |
| `insufficient_samples` | Fewer than 100 observations. |
| `no_data` | Nothing observed. |
| `not_aggregated` | A time band together with a routes filter. No aggregate holds a route's departures by date and hour, so this is decided before anything is read. |

- A service filter is resolved over the reference window alone. If the agency
  changed its weekend timetables between the window and the period, a filter
  such as 土曜 can pick different day types in each.
- The fact cards and the concentration card take no reference. Their route
  populations and the concentration's spread change with the window's length,
  so a 90-day value is a different statistic.
- The window and the withholding rules live in `pipeline/reports/reference.py`.
  Each route's own reference on Routes and on the route page reads the same
  module.
- The reference reads Postgres only and never scans raw updates. It survives
  when the rest of the summary degrades.

## Day types

"By service day" compares the period's day types, slowest against fastest, and
links to Compare (`compare?by=periods`) for the route-by-route answer.

- Each date is filed under the timetable its agency's calendar runs that day,
  never under the observation's own `service_type`. `pipeline/day_types.py`
  decides by a majority of trips. Where the calendar is silent, Sunday or a public holiday is 日祝, Saturday is
  土曜, and any other day is 平日 (土日祝 and 平日 for a feed with one
  Saturday-and-Sunday timetable).
- A feed with one Saturday-and-Sunday timetable splits into 平日 and 土日祝.
  Every other feed splits into 平日, 土曜 and 日祝.
- A day type with under 3 days or 1,000 observations is `insufficient` and left
  out of the comparison.
- Day types are resolved once per payload, over the range plus the earlier days
  the baseline and the movers' sparkline read. The service filter uses the same
  resolution. The 90-day reference resolves its own window, so it never moves
  the period's split.

## Route labels

`frontend/src/api/routeDisplayName.ts`, `useRouteNames.ts` and `RouteLabel` are
the only code that names a route.

- A short public code is the plate: one to six characters with a digit, or one
  to three capital letters.
- Routes that nothing else tells apart carry their route code as 「（ID {{code}}）」.
- A route missing from the static routes reads 「名称未登録の系統」 with its ID.
  A list sorted by name puts such routes after the named ones.

## Request path

Pulse makes two requests.

- `GET /api/{agency_id}/overview/summary` returns every module in one payload
  (`compute_overview_summary` in `pipeline/reports/overview.py`).
  - By default it reads `agg_daily_trend` and `agg_hour_daily`. A time band reads
    `agg_route_band_daily` and `agg_hour_daily`, and gives the figures a scan
    would.
  - It scans ClickHouse `updates` only for the heaviest hour under a routes
    filter, for a band whose edges fall inside an hour, or for an agency whose
    `agg_route_band_daily` analyze has not built yet.
  - When a scan fails or hits its row or time limit, the fields that depend on
    it come back null and the rest still answer. The module docstring has the
    details.
  - The payload carries no server-worded text, so the endpoint takes no locale.
- Routes to check calls `GET /api/{agency_id}/reports/route_table?sort=avg&limit=5`
  after the summary answers, since the window comes from the summary. It is the
  Routes table's own request, so both list the same routes with the same figures.
  The hero's late-route count leaves out the same routes the table does, so
  "N / M routes" and "Covers M routes" are one population.

## Where the code lives

- `frontend/src/tabs/OverviewTab.tsx`: the screen, its empty state and its scoped
  links.
- `frontend/src/components/OverviewHeroRow.tsx`: the verdict block, figure card,
  trend card and fact cards.
- `frontend/src/components/overview/HeadlineReference.tsx` and `storySentence.ts`:
  the reference line, its chip and the story sentence.
- `pipeline/reports/overview.py`: the summary and its aggregate-or-scan choice.
- `pipeline/reports/reference.py`: the 90-day window and its withholding rules.
- `pipeline/day_types.py`: the day type of each service date.

Strings live under `overview.*`, with `nav.pulse` and the shared `scope.*`.

## How to verify

Tests:

- Frontend: `OverviewTab.test.tsx`, `OverviewHeroRow.test.tsx`,
  `HeadlineReference.test.tsx`, `storySentence.test.ts`, `ServiceSplit.test.tsx`.
- Backend: `tests/api/test_overview.py`, `tests/api/test_overview_reference.py`,
  `tests/unit/test_day_types.py`.

By hand:

1. Load data first, since `make bootstrap` leaves the database empty. Run
   `make fetch-ingest`, then `make analyze` for the agency. Start `make serve`,
   and `make frontend-dev` for hot reload.
2. Open the app. Expect Pulse with the three tiers, or the empty state if there
   is no data.
3. Follow each link: the routes preview, the heaviest hour, the trend and the
   day-type card. Each destination shows the same period and filters. The
   Routes table opens with the preview's routes at its top.
4. Change the scope bar's period, days, time or routes. Every module refetches.
