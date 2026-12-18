# Route analysis tab

English | [日本語](route-analysis-tab.ja.md)

Serves the reader who picked one route and asks where along it delay builds up. The page is
`/agencies/:agencyId/routes/:routeCode` (`frontend/src/tabs/RouteDossier.tsx`, lazy-loaded), reached
through `routeHref` (`frontend/src/routes/destinations.ts`).

## What the page shows

- **The route is the page, not a filter.** The path's route reaches the screen through
  `ScopeRouteContext`, so opening the page never writes a `routes` filter. Picking one other route in
  the scope bar moves to its page; picking several opens the Routes list.
- **Scope bar.** The shared bar ([analysis-tab.md](analysis-tab.md#the-scope-bar)). Its routes token is
  never marked as changed or reset, and the menu ends with "Pin to My routes".
- **Summary card** (`RouteSummaryStrip`). A sentence places the route in its agency, then five figures:
  mean delay with rank, on-time rate, share over 5 minutes late, median with the 90th percentile, and
  observations. They come from the agency-wide `ranking`, `on_time` and `worst_5min` reports, so floors
  and exclusions match the Routes list. The first three carry the trailing 90 days with a neutral chip
  ([analysis-tab.md](analysis-tab.md) ▸ The Routes table ▸ Trailing reference).
- **Path picker** (`RouteVariantPicker`). It lists the route's observed GTFS shapes (`?variant=<shape_id>`),
  since `direction_id` is optional and often empty.
- **Compare with the previous period** (`?compare=1`). It adds the per-stop mean of the equal-length
  window ending the day before `from`. A stop missing from one window shows "—".
- **Export.** CSV only. Admins also get "Create snapshot". The page also hosts the performance
  standard's targets ([analysis-tab.md](analysis-tab.md) ▸ The Routes table ▸ Targets) and, for admins,
  the [report card](route-report-card.md).

The four sub-tabs are chosen by `sub_tab`; an unknown value opens By stop.

| Sub-tab | `sub_tab` | Shows |
|---|---|---|
| By stop | `stops` (default) | Per stop in route order: mean delay bar with a line at 5 minutes, the mean, the previous window's mean, and the observation count. |
| Trips over time | `marey` | A time-distance diagram of each trip on the route's latest observed day, with a scrubber that marks trips under way on the ribbon and the map. |
| Map | `map` | The route's stops, with trip positions coloured by delay while scrubbing. |
| Timetable fit | `timetableFit` | Observed running time per timetable segment in one time band beside the timetable's ([methodology](../methodology.en.md#main-metrics)). |

- Trips over time ignores the scope's dates and reads the route's latest observed day.
- A trip whose timed stops all share one scheduled time had only a start time. It is left out of the
  drawing and counted in a note (`plottableTrips`, `mareyLayout.ts`).
- Every sub-tab but Timetable fit says the bars are per-stop means and show no cause.

## Request path

| Endpoint | Source |
|---|---|
| `GET /api/{agency_id}/route-shape?route=...&shape=...` | `compute_route_shape` (`pipeline/reports/map.py`): a live ClickHouse scan of each stop's mean departure delay on the route's most frequent or requested shape, with `variants` and `segments`. No aggregate fast path. |
| `GET /api/{agency_id}/reports/{ranking,on_time,worst_5min}` | The summary card, with `routes` emptied. `on_time`'s `reference` carries the trailing 90 days. |
| `GET /api/{agency_id}/today/route/{route_code}/trips` | Per-stop delay of each trip for one service day (default the route's latest observed day), capped at `MAX_ROUTE_TRIPS`. |
| `GET /api/{agency_id}/segments/timetable-fit?route=...` | Running time per timetable segment and band (`api/routers/segments.py`). |

Code: `frontend/src/tabs/RouteDossier.tsx`, `RouteAnalysisTab.tsx`, `frontend/src/components/analysis/`,
`components/charts/` (Marey diagram), `api/routers/map.py`.

## i18n

This screen's strings live in the `design` namespace (`frontend/src/i18n/design.ts`), not in
`locales/{ja,en}.json`. `npm run lint:i18n`'s key-parity check reads only the JSON files, so
`frontend/src/i18n/design.test.ts` checks `design.ts` parity instead.
