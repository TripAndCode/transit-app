# Design palette

English | [日本語](design-palette.ja.md)

`frontend/src/styles/global.css` is the canonical source for every token
below — read it directly for exact values and the invariants
`frontend/src/styles/tokens.test.ts` enforces; this page is an index, not a
copy to keep in sync by hand.

## One accent

The whole product — pre-auth and signed-in — uses a single accent,
signage blue: `--accent` (#3355E0, dark #86A2FF), with `--accent-soft`
(#E6EBFF, dark #1C2847) as its tint and `--accent-strong` (#2238A8, dark
#BCCBFF) as its deepened variant for button/active weight. It is for
interaction and selection only, never for delay magnitude, which has its
own ramp. `tokens.test.ts` asserts that `--accent` is declared only on the
two theme roots, so no scoped redefinition can fork the identity, and that
`--accent-strong` stays in the accent's hue family in both themes.
`--brand`/`--on-brand` are a separate, narrower identity (the operations
route badge and the pre-auth wordmark) — not a second accent.

## Ground and text

The ground is cool paper: `--bg-page` #F6F7FB, `--bg-surface` #FFFFFF and
`--bg-soft` #EDF0F7. Text is ink in three levels: `--text-primary`
#14213D, `--text-secondary` #4A5670 and `--text-tertiary` #5E6982, each
lighter than the one before. The dark theme redefines each. Every text level
clears WCAG AA (4.5:1) on surface, soft, page and the selected state
(`--accent-soft`) in both themes, and `tokens.test.ts` asserts every pair as
well as the primary > secondary > tertiary order.

## Delay ramp

`--d0`…`--d4` fill delay magnitude in five steps, calm to heavy — #90BFBC,
#71B381, #B1870A, #AD5F0F and #9C4438 in the light theme — for < 1.5,
< 2.5, < 3.5, < 5 and ≥ 5 minutes. Each step has a dark counterpart.
Lightness moves one way per theme (darker toward heavy on light, lighter
toward heavy on dark), and `tokens.test.ts` asserts that, the hue running
from teal toward rust, and every step existing in both themes. The calm end
still clears 2:1 against its theme's surface, because most marks on a map
sit in `--d0` and a paler step would vanish into the basemap; adjacent steps
stay apart under protan and deutan simulation. Check a changed step with the
dataviz agent skill's `validate_palette.js --ordinal` and its categorical CVD
row; that skill lives outside this repository.

`DELAY_RAMP_STEPS` in `tokens.ts` is the product's one list of delay cuts.
`delayRampVar()` maps a delay onto it for the DOM; `delayRampResolved()` and
`delayRampStops()` give MapLibre and canvas the theme's resolved hexes, and
`HEAVY_DELAY_MIN` is its heaviest cut for a threshold band or a larger
marker. `delayScaleSteps()` (`delayScale.ts`, which `DelayScaleLegend`
renders) labels the steps for every legend, so a label cannot drift from the
colour it explains. `tokens.test.ts` fails if `tokens.ts` exports any other
list of numbers or if another source module declares a cut-list literal.

Every chart, table, map layer and canvas that colours delay reads this ramp:
the Time page's grids, the forecast, Day types & agencies, Pulse, Live's vehicles,
trip stops, route line, playback and relief, the route analysis map and stop
chart, the trip diagrams, Bus Town, and the Why tab's slow-zone map, which
puts a segment's excess over the timetable on the same steps under its own
legend title. The hourly heatmap and the band grids draw no outline over a
heavy cell; the heat surface keeps its neutral inset ring (`ringFor`) on the
two heaviest steps.

A cell with no observations is never a sixth flat colour: it takes one 45°
hatch, thin `--border-subtle` lines on the surface colour, defined once in
`frontend/src/components/charts/NoDataHatch.tsx` as a CSS gradient for HTML cells and an SVG pattern
for SVG cells, and shown as the legend's no-data swatch.

The welcome page's on-time-rate and freshness tiers sort a rate, not
minutes of delay, so they keep their own fills (`LANDING_BAND_FILL`) and
never read the delay ramp.

## Per-theme severe

`--delay-severe` (the severe tone for text and status, and the route
analysis map's selected stop; delay magnitude itself uses `--d0`…`--d4`) is
deliberately not the alarm-red `--color-danger`: it is the loudest color in
the product and still has to sit in a calm interface. It is split per theme
because no single hex clears WCAG AA (4.5:1) as text on both a light and a
near-black surface;
`tokens.test.ts` asserts each theme's value against its own `--bg-surface`
and asserts the cross-theme pairs fail, so the split can be retired the day
that stops being true. `tokens.ts` reads it via `getComputedStyle` so CSS
and MapLibre style-expression consumers resolve the same source of truth.

## Motion, elevation, and type scales

- `--dur-1`..`--dur-4` (150ms/240ms/600ms/1200ms): UI feedback, panel/menu
  open, a chart or bar drawing in, an ambient loop (skeleton pulse).
  `--ease-out` decelerates for things entering; `--ease-in-out` is
  symmetric, for things that move and settle. All four durations collapse
  to `0ms` under `prefers-reduced-motion`.
- `--el-1`..`--el-3`: three elevation tiers, each themed separately. Light
  pairs a hairline ring with a drop shadow on every tier. Dark gives every
  tier a hairline ring plus a top inset highlight, since a shadow alone
  barely reads on a near-black surface, and adds a drop only on the
  floating tiers, `--el-2` and `--el-3`.
- `--text-xs`..`--text-3xl` (12px/13px/15px/17px/20px/26px/34px/46px):
  the type scale. `--text-xs` (12px) is the floor for any DOM text — below
  it, CJK glyphs stop being legible, so nothing in the product renders
  smaller.

## Type families

- `--font-body` and `--font-display` are both BIZ UDPGothic; display is the
  same family set at 700, so identity comes from weight and size rather
  than a second face.
- `--font-num` is Inter Tight, which `.num` applies (with tabular
  figures) to every HTML figure printed outside a table: hero values, stat
  tiles, HTML chart labels and counters. Table cells get tabular figures
  from `td({ align: "right" })`; ReportTable's bar cells also carry `.num`,
  like the card headline they mirror.
- `--font-mono` is IBM Plex Mono, for identifiers read character by
  character.
- `frontend/index.html` loads BIZ UDPGothic 400/700, Inter Tight
  500/600/700 and IBM Plex Mono 400/500. `tokens.test.ts` asserts those
  weights and that `--font-display` is only set at a weight index.html
  loads.
