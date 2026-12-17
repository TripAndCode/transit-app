---
name: maplibre-map
description: MapLibre GL map conventions for this repo (GSI and OSM basemaps, style switching, layer re-attach). Use when editing the Map tab, basemap switcher, or map layers.
---

# MapLibre map — transit-app

This repo uses MapLibre GL JS with free basemaps — GSI 淡色 (the default), 標準 and
航空写真, plus OpenStreetMap — NOT Mapbox. Ignore Mapbox style-spec / token / Studio
guidance.

## Conventions
- Keep MapLibre out of the entry chunk: map routes/pages are `React.lazy`.
- React Compiler rules live in `AGENTS.md`. `MapTab` is the reference for
  `useEffectEvent` in stable handlers that need fresh props.

## Known gotchas
- `setStyle` drops custom layers/sources. Re-attach them after a style switch —
  this repo tracks a `styleEpoch` and re-adds on change.
- Adding layers before the style is ready silently no-ops. Do NOT rely on
  `isStyleLoaded()` or a one-shot `once('style.load')` to gate the re-attach —
  `isStyleLoaded()` stays false while raster tiles load, so the one-shot is missed
  and the overlay vanishes (flaky by tile speed). Use the repo's
  `styleReady.ts` helper (waits on `styledata` + an `idle` backstop).

## Data viz
- Encode signal, not volume: marker/heat size should track the metric (delay),
  not sample count.
- `GET /delays/heatmap` (`api/routers/map.py`) is served entirely from precomputed
  aggregates (no live `updates` scan): no route filter → `agg_stop_daily`; a route
  filter → `agg_route_stop_daily`. Both are deduped to one row per trip-stop event,
  so `samples` = observations, not feed polls. Re-run `analyze` after ingest or the
  heatmap goes empty/stale.
