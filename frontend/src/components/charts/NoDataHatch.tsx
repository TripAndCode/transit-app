/** The one fill for a cell or swatch with no observations: thin 45° lines in
 *  --border-subtle on the surface colour. A hatch rather than a sixth flat
 *  colour, so "nothing measured" never reads as the palest step of the delay
 *  ramp. HTML takes the CSS gradient; an SVG mark takes the pattern, drawn
 *  from the same geometry so the two cannot drift apart. Both read the
 *  theme's tokens through the cascade, so neither needs a repaint on a
 *  theme change. */
const ANGLE_DEG = 45;
const LINE_PX = 1;
const PERIOD_PX = 4;
const LINE = "var(--border-subtle)";
const GROUND = "var(--bg-surface)";

export const NO_DATA_FILL = `repeating-linear-gradient(${ANGLE_DEG}deg, ${LINE} 0 ${LINE_PX}px, ${GROUND} ${LINE_PX}px ${PERIOD_PX}px)`;

/** The hatch as an SVG paint server, for `fill="url(#id)"`. `id` must be
 *  usable inside `url(#…)`: strip the colons `useId` returns. */
export function NoDataPattern({ id }: { id: string }) {
  return (
    <pattern
      id={id}
      data-testid="no-data-pattern"
      patternUnits="userSpaceOnUse"
      width={PERIOD_PX}
      height={PERIOD_PX}
      patternTransform={`rotate(${ANGLE_DEG})`}
    >
      <rect width={PERIOD_PX} height={PERIOD_PX} style={{ fill: GROUND }} />
      <rect width={PERIOD_PX} height={LINE_PX} style={{ fill: LINE }} />
    </pattern>
  );
}
