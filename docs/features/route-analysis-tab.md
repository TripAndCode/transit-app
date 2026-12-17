# Route analysis tab

English | [日本語](route-analysis-tab.ja.md)

A route's own page answers one question: where along this route does delay build up? This doc covers
what the page shows, where its figures come from, and the i18n trap in its strings.

## What the page shows

The page is `/agencies/:agencyId/routes/:routeCode` (`frontend/src/tabs/RouteDossier.tsx`, lazy-loaded). Its
reader has picked a route from the Routes list, a palette row, a Live trip, a pinned route or a Reports row.
Every such link comes from `routeHref`/`routesHref` in `frontend/src/routes/destinations.ts`.

- **The route is the page, not a filter.** The path's route reaches the screen through `ScopeRouteContext`
  (`frontend/src/api/scope.ts`). Opening the page never writes a `routes` filter that other screens would carry.
  Picking one other route in the scope bar moves to that route's page and keeps the sub-tab and map. Picking
  several opens the Routes list.
- **Scope bar.** The shared bar, described in [analysis-tab.md](analysis-tab.md#the-scope-bar). Its routes token
  names the page's route and is never marked as changed or reset. "Saved views ▾" ends with "Pin to My routes".
  A condition counts as used when the stop delays, the summary card or the performance standard applied it. An
  hour gives way to the time band.
- **Summary card** (`RouteSummaryStrip`). A sentence says where the route stands in its agency. Five figures
  follow: mean delay with its rank, on-time rate, share over 5 minutes late with its count, median delay with
  the 90th percentile, and observations with the period. They come from the agency-wide `ranking`, `on_time`
  and `worst_5min` reports read whole, so the floor and the exclusions match the Routes list. Links open the
  route on Time (`trend`) and Why (`dwell_run`).
  - Under the mean delay, the on-time rate and the over-5-minutes share, the card shows the route's trailing
    90 days with a neutral chip: better, about the same, or worse. The rules and the withheld cases are in
    [analysis-tab.md](analysis-tab.md) ▸ The Routes table ▸ Trailing reference. The thresholds live in
    `frontend/src/components/overview/storySentence.ts`.
- **Observations sentence** (`StopSamplesNote`). It gives the range of observations behind the stops' means,
  and says so when stops fall under the few-data floor (`FEW_DATA_MIN_SAMPLES`).
- **Path picker** (`RouteVariantPicker`). It lists the route's observed GTFS shapes with their share, plus an
  "other direction" button. Shapes, not `direction_id`, tell directions apart, because `direction_id` is
  optional and often empty, and a feed may run each direction under its own route code. The picker is hidden
  for a route with one shape. The choice is `?variant=<shape_id>`.
- **Where delay grows.** A sentence names the two largest stop-to-stop increases.
- **Compare with the previous period** (`?compare=1`). The page fetches the same path for the equal-length
  window that ends the day before `from`, and adds its per-stop mean beside the bars. Stops match by stop id
  and sequence. A stop missing from one window shows "—", never an interpolated value.
- **Export.** The menu offers CSV only, with no print item. CSV is disabled while loading, on error, or while
  a requested comparison is pending or has failed. A comparison refused because its window starts before the
  retention floor is not a failure and leaves CSV enabled. Admins also get "Create snapshot" (`screen: "route_page"`).
- **Other features' panels.** The performance standard's targets ([analysis-tab.md](analysis-tab.md) ▸ The
  Routes table ▸ Targets) and, for admins, the route's report card ([route-report-card.md](route-report-card.md)).

The four sub-tabs are chosen by `sub_tab`. An unknown value opens By stop.

| Sub-tab | `sub_tab` | Shows |
|---|---|---|
| By stop | `stops` (default) | One row per stop in route order: a bar of mean delay from 0 with a line at 5 minutes, the mean to one decimal, the previous window's mean when comparing, and the observation count. A stop with no observations keeps its row and states why. |
| Trips over time | `marey` | A time-distance diagram of each trip on the route's latest observed day. With compare on, the same day a week earlier draws faintly behind. A one-minute scrubber highlights the trips under way and marks them on the stop ribbon and the map. |
| Map | `map` | The route's stops on a small map. While scrubbing, it shows the trips' positions coloured by delay. |
| Timetable fit | `timetableFit` | The observed running time per timetable segment in one time band, beside the timetable's, in route order and unranked. The definition is in [the methodology](../methodology.en.md#main-metrics). |

- **Trips over time ignores the scope's dates.** It reads the route's own latest observed day, because the
  scope's end date is often a day the route did not run.
- **Start-time-only trips.** A trip whose timed stops all carry one scheduled time is one the feed gave only a
  start time for. It is left out of the drawing, the scrub and the map (`plottableTrips` in `mareyLayout.ts`),
  and a note counts it. When no trip of the day has stop-by-stop times, a table of departures and last-stop
  delays replaces the chart.
- **Caveat.** Every sub-tab but Timetable fit says that the bars are per-stop means, that a segment's increase
  pairs the same trips at both stops, that the segment from the first stop is left out, and that none of it
  shows a cause.
- **Selected stop.** A side panel holds a list of every stop, the selected stop's mean delay and observation
  count, and a link to the stop's place screen.

The old URLs `/agencies/:agencyId/route-analysis` and `/agencies/:agencyId/analysis/where` redirect here when
`routes` names exactly one route, and to the Routes list otherwise (`frontend/src/routes/legacyRedirects.tsx`).

## Request path

| Hook | Endpoint | Source |
|---|---|---|
| `useRouteShape` | `GET /api/{agency_id}/route-shape?route=...&shape=...` (`api/routers/map.py`) | `compute_route_shape` in `pipeline/reports/map.py`: a Postgres existence check on `agg_route_daily`, then a live ClickHouse scan of `updates` for each stop's mean departure delay on the route's most frequent shape, or the requested one. Geometry and stop names come from `static_stops` and `static_shapes`. It also returns `variants` and `segments`. No aggregate fast path exists. A second call for the previous window fires only with compare on. |
| `useReport` (`ranking`, `on_time`, `worst_5min`), `useAgencies` | `GET /api/{agency_id}/reports/{type}`, `GET /api/agencies` | The summary card, with `routes` emptied so each list ranks every route. The `on_time` response's `reference` carries the trailing 90 days. |
| `useRouteTrips` | `GET /api/{agency_id}/today/route/{route_code}/trips` (`api/routers/map.py`) | Each trip's per-stop delay for one service day, from ClickHouse, capped at `MAX_ROUTE_TRIPS`. The date defaults to the route's latest observed day. A second call for a week earlier fires only with compare on. |
| `useTimetableFit` (`components/analysis/timetableFitApi.ts`) | `GET /api/{agency_id}/segments/timetable-fit?route=...` (`api/routers/segments.py`) | Running time per timetable segment and time band, with its `definition`. |

## Where the code lives

- `frontend/src/tabs/RouteDossier.tsx`: the route page, the path's route, and the hand-off to the Routes list.
- `frontend/src/tabs/RouteAnalysisTab.tsx`: compare, path, stop selection, sub-tab and scrub state.
- `frontend/src/components/analysis/`: `RouteSummaryStrip.tsx`, `RouteStopDelay.tsx`, `RouteVariantPicker.tsx`,
  `TimetableFit.tsx`, `AnalysisMap.tsx`, `stopSeries.ts` (stop order, previous-window matching, bar scale) and
  `routeDossier.ts` (`previousWindow`).
- `frontend/src/components/charts/`: `MareyDiagram.tsx`, `mareyLayout.ts`, `mareyScrub.ts`, `StopRibbon.tsx`.
- `api/routers/map.py` and `pipeline/reports/map.py`: the route-shape and route-trips endpoints.

## Tests

- Frontend: `frontend/src/tabs/RouteDossier.test.tsx` (the path's route, following a picked route without
  remounting, the hand-off to the list), `frontend/src/components/analysis/workflows.test.tsx`,
  `frontend/src/routes/legacyRedirects.test.tsx`, and the tests beside `StopDelayBars`, `stopSeries`,
  `MareyDiagram`, `mareyLayout`, `mareyScrub` and `TimetableFit`.
- Backend: `tests/api/test_api_map.py`, `tests/clickhouse/test_range_updates_filter_ch.py`, and
  `tests/unit/test_response_schema_ratchet.py`, which lists `/route-shape` among the endpoints without a
  response model.
- By hand: load and analyze an agency's data, run `make serve` and `make frontend-dev`, open Routes and click a
  route name. Check the four sub-tabs, compare, picking another route in the scope bar, and the CSV export.

## i18n

- This screen's own strings live in the `design` namespace (`frontend/src/i18n/design.ts`, read with
  `useTranslation("design")`), not in `locales/{ja,en}.json`. The shared components it hosts, such as the scope
  bar and the reference notes, read the default namespace.
- `design.ts` holds its `ja` and `en` objects in TypeScript. `npm run lint:i18n`'s key-parity check reads only
  the JSON files. `frontend/src/i18n/design.test.ts` checks the parity of `design.ts` instead, under
  `npm run test` and CI's `npm run test:coverage`.
- `npm run lint:i18n`'s glossary check does scan `design.ts`, and `npm run lint:i18n-strings` skips it by name.
