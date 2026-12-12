# Route analysis tab

English | [日本語](route-analysis-tab.ja.md)

A route's own page, the single-route segment workspace: a bar of each
stop's mean delay, a small map, an optional previous-period comparison, the
route's timetable fit and filtered CSV export, scoped to exactly one
selected route. Its reader is someone who has
picked a route from a list and asks where along it delay builds up.

## How a user reaches it

- Route: the route dossier, `/agencies/:agencyId/routes/:routeCode`,
  rendered by `frontend/src/tabs/RouteDossier.tsx` (`React.lazy`-loaded),
  which renders `RouteAnalysisTab`. The path's route reaches the screen
  through `ScopeRouteContext` (`frontend/src/api/scope.ts`): with no
  `routes` param, `useScope()` inside the dossier scopes to that route, so
  opening a dossier never writes a route filter that the rail, the palette
  or another screen would then carry. A `routes` param is a route picker's
  request: one different route moves the dossier to that route's path
  (the screen stays mounted, so its sub-tab and map survive), and several
  hand the selection to the Routes list (`/agencies/:agencyId/routes`).
- `/agencies/:agencyId/route-analysis` and `/agencies/:agencyId/analysis/where`
  redirect here when their `routes` names exactly one route, to
  `routes/<route_code>` with `routes` dropped and the rest of the query
  (`sub_tab`, `compare`, the filter) kept; any other selection goes to the
  Routes list. The dossier has one view, and `sub_tab` alone picks its
  panel.
- Reached from the rail's Routes entry (`nav.routes`) and then a route name
  in one of the list's ranking rows (`RouteCell` in
  `frontend/src/components/ReportTable.tsx`, with the active scope), or
  from other links that open a route directly, all built by
  `routeHref`/`routesHref` in `frontend/src/routes/destinations.ts`: the
  command palette's route rows (one per route name, opened with the scope
  the Routes screen last showed; a row of one route opens its dossier, a
  row of several opens the list narrowed to them), the Live trip panel
  (`routes/<route_code>`), the rail's pinned routes, and Reports'
  routes-to-check rows and saved analyses.
- Top-level component: `frontend/src/tabs/RouteAnalysisTab.tsx` — owns the
  compare-with-the-previous-period toggle (`?compare=1` search param), the
  path on screen (`?variant=<shape_id>`), the selected stop, which of the
  four sub-tabs (`stops`, `marey`, `map`, `timetableFit`) is active,
  and the Marey scrub second.

What the user sees/does:

- **Scope bar** — the shared `ScopeBar` (`frontend/src/components/scope/ScopeBar.tsx`;
  see `analysis-tab.md`'s "The scope bar" section), with its saved views:
  "Saved views ▾" saves the page's conditions, the route among them. Its
  popover reads a saved view naming no route as the page's route, and ends
  with "Pin to My routes" (`PinRouteButton`, shown when `PresetMenu` gets a
  `pageRoute`), which pins the page's route to the rail's "My routes".
  Its routes token names the page's route and is never marked as a change or
  cleared by its Reset; picking one route there moves the page to it, and
  picking several hands them to the Routes list (`RouteDossier`).
  Period, days and timetable, time band and the on-time tolerance apply as
  on every other screen. A condition goes unused only when none of
  the stop delays (`route-shape`), the summary card's on-time list
  (`useAgencyOnTime` in `components/analysis/agencyOnTime.ts`) and the performance standard used it, so
  a stop or direction carried over from another screen is not applied, and
  shows greyed once it differs from its default; an hour gives way to the
  time band, since the page bands the day, and the time control notes it as
  not used until 「リセット」 clears it. A section that failed counts as
  using nothing, and while a section reloads the last complete answer stands.
  Inside the dossier the scope always holds the path's one route (see
  `ScopeRouteContext` above), and the empty state offers no "clear the
  route filter" recovery there, since the route is the page rather than a
  filter. `RouteAnalysisTab` itself shows an
  `EmptyState` prompting the user to choose one route whenever
  `ctx.routes.length !== 1`, instead of rendering data.
- **Summary card** — `frontend/src/components/analysis/RouteSummaryStrip.tsx`:
  one card that opens with a sentence saying where the route stands in its
  agency (named from `useAgencies`): its mean delay and place among the
  ranked routes, its on-time rate and place counted from the lowest, and its
  share of departures over 5 minutes late. Five figures follow: mean delay
  with its rank, on-time rate (with the on-time rule), share over 5 minutes
  late with how many departures that is, median delay with the delay one
  departure in ten reaches, and observations with the period's dates. All
  are read from the agency-wide `ranking`, `on_time` and `worst_5min`
  reports (whole lists, so the left-out rule and the ranking floor are the
  Routes lists' own). The mean delay's place is stated whenever the ranking
  names the route, since that list runs most delayed first and so holds
  every route above it; the on-time place only when the ranking and the
  on-time list were both read whole. Links open the route on the Time (`trend`) and Why
  (`dwell_run`) pages.
  - Under the mean delay, the on-time rate and the over-5-minutes share, the
    route's own trailing 90 days from the `on_time` report's `reference`
    (`RouteReferenceNote` in
    `frontend/src/components/analysis/RouteReference.tsx`; computed and
    withheld as [analysis-tab.md](analysis-tab.md) ▸ The Routes table ▸
    Trailing reference states): the reference's figure and a neutral chip,
    "Better than the past 90 days", "About the same as the past 90 days" or
    "Worse than the past 90 days". The mean delay is judged as Pulse judges
    its headline (`avgDelayReferenceJudgement`: under 0.1 min or under 5% is
    about the same), the on-time rate as the Routes table judges it
    (`onTimeReferenceJudgement`: under 1 point), and the over-5-minutes
    share by the same tolerance (`late5ReferenceJudgement`). A withheld
    reference states its reason once, under the on-time rate, which also
    holds the rules' ⓘ.
- **How much each stop rests on** — a sentence under the heading, on every
  sub-tab, gives the range of observations behind the stops' means
  (`StopSamplesNote`). When even the most observed stop has fewer than the
  few-data floor (`FEW_DATA_MIN_SAMPLES`, 100), it says one stop is too few
  to read alone; when only some do, it names the floor.
- **Path picker** — `frontend/src/components/analysis/RouteVariantPicker.tsx`:
  the route's observed variants (GTFS shapes) with their share of the
  route's observations, and an "other direction" button for the most
  observed variant between the same end stops the other way. The variant,
  not `direction_id`, tells directions apart: `direction_id` is optional and
  often empty, and a feed may run each direction under its own route code.
  Hidden for a route with one variant.
- **Where delay grows** — the two largest `segments` increases in a
  sentence above the sub-tabs.
- **Header action** — the Export menu alone, whose "CSV (.csv)" item is
  greyed out (`aria-disabled`) while loading, on error, or while a requested
  comparison is still fetching or has failed (one refused for starting before
  the retention floor does not block it). Saving and pinning live in the
  scope bar's "Saved views ▾", not here. The menu has no
  print item (`showPrint={false}`); an admin also gets "Create snapshot"
  there, which freezes the route page's figures (`screen: "route_page"`).
  Above the header a breadcrumb links back to the Routes list, and a line
  under the page names the route's `route_id`, which a list does not show.
- **Compare checkbox** ("Compare with the previous period") — when checked, fetches the same route's stop shape
  for the window of equal length ending the day before `ctx.from`
  (`previousWindow` in `components/analysis/routeDossier.ts`), on the variant
  on screen, and adds its mean at each stop as a column beside the bars;
  matching is by stop id and sequence, so a stop missing from either window
  shows "—", not an interpolated value.
- **Four sub-tabs**: "By stop" (`stops`, the default; `StopDelayBars` in
  `frontend/src/components/analysis/RouteStopDelay.tsx` — one row per stop in
  route order, every stop named: its place in the order, a one-colour bar of
  its mean delay on a scale from 0 that ends at 10 minutes or the next round
  step above the largest mean, a line at 5 minutes, the mean to one decimal,
  the previous window's mean when compare is on, and the observation count;
  a stop without observations keeps its row with the reason where the bar
  would be, a negative mean draws no bar and keeps its signed figure, and a
  stop's name selects it), "Trips over
  time" (`marey`; `frontend/src/components/charts/MareyDiagram.tsx` — a time-distance
  diagram: each trip on the route's latest observed day is one polyline
  across stop sequence (y) vs. time (x); when compare is on, the same day one
  week earlier draws behind it at reduced opacity as ghost context, not a
  second reading; a one-minute scrubber over the diagram's window keeps the
  trips under way at that second bright, recedes the rest, and marks each
  one's position on the stop ribbon; a trip whose three or more timed stops
  all carry one scheduled time is one the feed gave only a start time for,
  so it is left out of the drawing, the scrub and the map's positions
  (`plottableTrips` in `mareyLayout.ts`) and a note counts it; when no trip
  of the day has stop-by-stop times, the note takes the chart's place, even
  if last week's lines could be drawn, and the trips' table, departures and
  last-stop delays, shows instead; the ribbon and the worst hour still count
  every trip that ran, since they read departures and per-stop delays, which
  such a feed does carry; two stops at one time are left drawn, since a
  short timetable leg schedules both alike), Map
  (`frontend/src/components/analysis/AnalysisMap.tsx`, mounted only after
  first visited, hidden rather than unmounted afterward; while a scrub is
  set it draws the same trips' positions, interpolated between stops and
  coloured by delay) and
  "Timetable fit" (`timetableFit`; `frontend/src/components/analysis/TimetableFit.tsx`:
  the route's observed running time per timetable segment in one time band,
  beside the timetable's, in the route's order with nothing ranked; the
  definition is in [the methodology](../methodology.en.md#main-metrics), and
  the tab carries its own caveat). The Marey tab reads for the
  route's own latest observed day regardless of the shared date-range filter
  — the filter's end date is routinely a day the route did not run, and a
  diagram of nothing teaches nothing. An address naming a sub-tab the page
  no longer has (`trend`, `byStop`) opens "By stop".
- **Selected-stop aside** — a `<select>` of every stop plus the selected
  stop's mean delay and observation count, and a link to the stop's place
  screen.
- A caveat line, on every sub-tab but Timetable fit, states the bars are
  per-stop means, that a segment's increase pairs the same trips at both
  stops, that the segment from the first stop is left out, and that none of
  it shows a cause.
- Two panels above the sub-tabs are other features' own: the performance
  standard's targets (`PerformanceStandardPanel`; see [analysis-tab.md](analysis-tab.md)'s
  Targets), and, for an admin only, the route's report card
  ([route-report-card.md](route-report-card.md)).

## Request path

| Frontend hook | Endpoint | Data source |
|---|---|---|
| `useRouteShape(agencyId, route, ctx, shape)` (current window; a second call for the previous window on the same `shape_id` fires only when the compare checkbox is on) | `GET /api/{agency_id}/route-shape?route=...&shape=...` (`api/routers/map.py: route_shape`) | `pipeline/reports/map.py: compute_route_shape()` — a cheap Postgres `agg_route_daily` existence precheck, then a live ClickHouse dedup scan of `updates` to vote the route's most-frequent `shape_id` (or pin the requested one when it is the route's) and compute per-stop mean departure delay, joined to Postgres `static_stops`/`static_shapes` for geometry and stop labels. It also returns `variants` (each observed shape's end stops and share) and `segments` (per consecutive stop pair, the mean increase over the trip-days seen at both, leaving out the segment from the first stop). No precomputed-aggregate fast path exists for this endpoint — every request scans ClickHouse live. |
| `useReport(agencyId, "ranking" \| "on_time" \| "worst_5min", agencyCtx, WHOLE_LIST)`, `useAgencies()` | `GET /api/{agency_id}/reports/{type}`, `GET /api/agencies` | The summary card's figures and the agency's name in its sentence, with the scope's `routes` emptied so each list ranks every route. The `on_time` response's `reference` holds the route's trailing 90 days, so the references need no request of their own. |
| `useRouteTrips(agencyId, route, { timeBand })` (current day; a second call for the same day one week earlier fires only when compare is on, once the current day's date is known) | `GET /api/{agency_id}/today/route/{route}/trips` (`api/routers/map.py: route_trips`) | Per-trip, per-stop delay for one route on one service day, feeding the Marey diagram's polylines. Read-only ClickHouse dedup query, capped at `MAX_ROUTE_TRIPS`; date defaults to the route's own latest observed day, independent of the shared filter's date range. |
| `useTimetableFit(agencyId, ctx, route)` (`components/analysis/timetableFitApi.ts`) | `GET /api/{agency_id}/segments/timetable-fit?route=...` (`api/routers/segments.py`) | The Timetable fit tab's running time per timetable segment and time band, with the method's `definition`. |

## Key files

**Frontend**

| File | Role |
|---|---|
| `frontend/src/tabs/RouteDossier.tsx` | Dossier route: provides the path's route through `ScopeRouteContext`, follows a different single route, hands several to the Routes list |
| `frontend/src/tabs/RouteAnalysisTab.tsx` | Tab shell: compare toggle, stop selection, sub-tab state, scrub second |
| `frontend/src/components/analysis/RouteStopDelay.tsx` | The stop bars, the observations sentence and the selected-stop pieces the tab shell composes (`StopDelayBars`, `StopSamplesNote`, `SelectedStopAside`, `RiseHeadline`) |
| `frontend/src/components/analysis/TimetableFit.tsx` | The Timetable fit sub-tab |
| `frontend/src/components/charts/MareyDiagram.tsx` | Time-distance diagram of one day's trips, with optional ghost trips from one week earlier |
| `frontend/src/components/charts/mareyLayout.ts` | Pure layout/geometry math (axes, time windows, trip polylines) behind the Marey diagram |
| `frontend/src/components/charts/StopRibbon.tsx` | Stop-axis labels alongside the Marey diagram, with the scrubbed trips' position markers |
| `frontend/src/components/charts/mareyScrub.ts` | Pure scrub math: which trips are under way at a second, where each is on the stop axis and on the map |
| `frontend/src/styles/scrubber.css` | Slider chrome shared by the Marey scrubber and Live's day-playback rail |
| `frontend/src/components/analysis/AnalysisMap.tsx` | Small map view of the selected route's stops, and the scrubbed trips' positions |
| `frontend/src/components/analysis/stopSeries.ts` | `orderedStops()` / `matchedPrevious()` — stop ordering and matching against the previous window; `stopBarScale()` / `barShare()` / `stopSamplesRange()` — the bars' scale and the observations range |
| `frontend/src/components/PresetMenu.tsx` | The scope bar's "Saved views ▾"; on this page it ends with the pin to "My routes" |
| `frontend/src/components/analysis/csv.ts` | `downloadCsv()` shared by every analysis/report screen |
| `frontend/src/api/hooks.ts` | `useRouteShape`, `useRouteTrips` |
| `frontend/src/routes/destinations.ts` | `routeHref` / `routesHref`, the links into this page and its list |

**Backend**

| File | Role |
|---|---|
| `api/routers/map.py` | `GET /route-shape`, `GET /today/route/{route_code}/trips` |
| `pipeline/reports/map.py` | `compute_route_shape()`, `route_exists()` |

## How to verify manually

**Automated tests:**

- Frontend: `frontend/src/components/analysis/workflows.test.tsx` (renders
  `RouteAnalysisTab` and `ReportsHomeTab` together on their real routes),
  `frontend/src/tabs/RouteDossier.test.tsx` (the path's route without a
  `routes` param, following a picked route without remounting, and the
  hand-off to the Routes list), `frontend/src/tabs/RoutesIndex.test.tsx`
  (the ranking reports it hosts, with no separate route picker),
  `frontend/src/routes/legacyRedirects.test.tsx` (the `route-analysis` and
  `analysis/where` redirects),
  `frontend/src/components/analysis/StopDelayBars.test.tsx`,
  `frontend/src/components/analysis/stopSeries.test.ts`,
  `frontend/src/components/charts/MareyDiagram.test.tsx`,
  `frontend/src/components/charts/mareyLayout.test.ts`,
  `frontend/src/components/charts/mareyScrub.test.ts`,
  `frontend/src/components/analysis/TimetableFit.test.tsx`,
  `frontend/src/styles/focusedAnalysis.css.test.ts`.
- Backend: `tests/api/test_api_map.py` (exercises `/route-shape` alongside the
  Map tab's other endpoints in `api/routers/map.py`),
  `tests/clickhouse/test_range_updates_filter_ch.py` (the
  `build_updates_filter_ch` filter `compute_route_shape()` scans through,
  by way of `updates_filter_ch`), and
  `tests/unit/test_response_schema_ratchet.py` (lists `/route-shape` among the
  endpoints still without a response model).

**Manual click-through** (`make serve` + `make frontend-dev`):

1. `make bootstrap && make serve` (+ `make frontend-dev`). Load and analyze
   data first: `make fetch-ingest` (or `make load_static` before `ingest_live`),
   then `make analyze` for the agency.
2. Click "Routes" in the rail → URL `/agencies/:agencyId/routes`; click a
   route name in the ranking → URL `/agencies/:agencyId/routes/<route_code>`.
3. Expect the stop bars, Marey diagram, map and timetable fit to
   populate; switch between the four sub-tabs. Pick one different route in
   the scope bar's routes control and press Apply — expect the path to
   move to that route; pick several — expect the Routes list.
4. Toggle "Compare with the previous period" — expect a column beside the
   stop bars for the equal-length window before the selected one, and ghost
   trips behind the Marey diagram, or a "no comparison data" message where
   the previous window has none.
5. Click a stop's name in the bars or the aside's dropdown — expect the
   selection to sync across the bars and the aside's delay/sample readout.
6. Open the scope bar's "Saved views ▾" — expect "Pin to My routes" at its
   foot; press it and expect the route in the rail's "My routes". Save a
   view with a name — expect it listed in the menu, and opening it to come
   back to this route with the same conditions.
7. Open "Export" and, under "Download", choose "CSV (.csv)" — expect a file
   with per-stop rows plus a comparison-window footer when compare is on.

## i18n

- This screen's own strings come from the `design` i18n namespace
  (`frontend/src/i18n/design.ts`, loaded via `useTranslation("design")`), not
  the default `translation` namespace's `frontend/src/i18n/locales/{ja,en}.json`
  files, which the shared components it hosts (the scope bar, the reference
  notes) read. `design.ts` holds its own `ja`/`en` objects directly in the TS
  module. `npm run lint:i18n`'s key-parity check reads only the two
  `locales/*.json` files; the `ja`/`en` key parity of `design.ts` is asserted
  instead by `frontend/src/i18n/design.test.ts`, which `npm run test` and
  CI's `npm run test:coverage` run. `npm run lint:i18n`'s glossary check
  does scan `design.ts` for variant wording, and `npm run lint:i18n-strings`
  skips `src/i18n/design.ts` by name.
