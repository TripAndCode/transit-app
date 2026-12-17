# Design palette

English | [日本語](design-palette.ja.md)

Why the palette looks the way it does, and the rules a colour change has to keep. Read it before you change a
colour or add a token. Exact values live in `frontend/src/styles/global.css`, and
`frontend/src/styles/tokens.test.ts` enforces the rules below.

## How the tokens are built

- `global.css` opens with a primitive palette, `--p-*`, named by hue and lightness, never by use. Every semantic
  token, such as `--accent` or `--d0`, points at a primitive through `var(--p-...)`. A theme block repoints
  semantic names and never declares a primitive.
- DOM code uses the `var(--x)` string. MapLibre and canvas cannot read `var()`, so they call a `*Resolved()`
  function in `frontend/src/styles/tokens.ts` for a real hex.
- `tokens.ts` mirrors some light-theme hexes by hand, as fallbacks for when no stylesheet applies, as under jsdom.
  Nothing links them at build time. A changed primitive needs the matching edit there, and `tokens.test.ts` fails
  until the two agree.
- `npm run check:css-tokens`, run from `frontend/`, fails on a `var(--x)` that `global.css` never declares, and
  on a `z-index` that is not a `var(--z-*)`.

## One accent

- The whole product, signed in or not, uses one accent: signage blue, `--accent`, with `--accent-soft` and
  `--accent-strong`. It marks interaction and selection only, never delay.
- `--accent` is declared only on the two theme roots, so no scoped block can fork it.
- `--brand` and `--on-brand` are a narrower identity for the route badge and the wordmark. They are not a second
  accent.

## Ground and text

The ground is cool paper. Text comes in three ink levels, each lighter than the one before. Every level clears
WCAG AA (4.5:1) on every surface and on the selected state, in both themes.

## Delay ramp

`--d0`…`--d4` colour delay magnitude in five steps, from teal toward rust. The cuts live in `DELAY_RAMP_STEPS` in
`tokens.ts`, the product's one list of delay cuts. The test fails if any other module declares its own.

- The scale is fixed. The same delay gets the same colour, whatever else the view holds.
- Lightness moves one way in each theme, so the order still reads without hue. Neighbouring steps stay apart
  under protan and deutan simulation.
- `--d0` clears 2:1 against the surface. Most map marks sit in it, and a paler step vanishes into the basemap.
- The ramp shows magnitude, never alarm. Its heaviest step is rust, not red.
- A cell with no observations gets one 45° hatch (`NoDataHatch.tsx`), never a sixth flat colour.
- Ramp fills fail AA as text. Text about a delay uses `--delay-text-ok`, `--delay-text-mild` and
  `--delay-text-moderate` instead.
- Legends label the steps through `delayScaleSteps()`, so a label cannot drift from its colour.

Check a changed step with the dataviz agent skill's `validate_palette.js --ordinal` and its colour-vision row.
That skill lives outside this repository.

## Per-theme severe

`--delay-severe` is the loudest colour in the product, used for severe text and status. It is deliberately not
the alarm-red `--color-danger`, because it still has to sit in a calm interface.

It is split per theme because no single hex clears AA as text on both a light and a near-black surface. The test
checks each theme's value against its own surface, and checks that the cross-theme pairs fail. When that stops
being true, the split can go.

## Type, motion and elevation

- `--text-xs` (12px) is the floor for any DOM text. Below it, CJK glyphs stop being legible.
- Body and display text are both BIZ UDPGothic; display is the same face at 700. Inter Tight sets figures
  (`.num`, with tabular figures), and IBM Plex Mono sets identifiers. The test checks the weights
  `frontend/index.html` loads, and that display text uses one of them.
- Every duration collapses to `0ms` under `prefers-reduced-motion`.
- In the dark theme, each elevation tier adds a hairline ring and a top highlight, because a shadow alone barely
  shows on a near-black surface.
