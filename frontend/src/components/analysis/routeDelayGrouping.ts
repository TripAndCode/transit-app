import { DELAY_RAMP_STEPS, delayStep } from "../../styles/tokens";
import { roundTenth } from "../../utils/format";

/** The route delay list's average delay, as `reportTableSchemas` reads it. */
const AVG = 2;

/** One band of the route delay list: the rows [start, end) of the sorted
 *  list whose average falls from `from` up to `to` minutes. */
export type RouteDelayGroup = { color: string; from: number | null; to: number | null; start: number; end: number };

function avgOf(row: unknown[]): number | null {
  const v = row[AVG];
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

/** The rows, latest average first; a row without one goes last. */
export function sortByAvgDesc(rows: unknown[][]): unknown[][] {
  const key = (row: unknown[]) => avgOf(row) ?? -Infinity;
  return [...rows].sort((a, b) => Math.sign(key(b) - key(a)) || 0);
}

/** The delay ramp's steps below 2.5 minutes make one group: a route under
 *  it is not what someone opening this list is looking for, and two light
 *  groups would only lengthen it. */
const LIGHTEST_STEP = 1;

/** The ramp step a row's average prints as: by its one-decimal figure, so a
 *  row reading "5.0" sits with the 5-minute group, and a row with no average
 *  in the lightest. */
function stepOf(row: unknown[]): number {
  const avg = avgOf(row);
  return Math.max(LIGHTEST_STEP, avg == null ? 0 : delayStep(roundTenth(avg)));
}

function groupOf(step: number, start: number, end: number): RouteDelayGroup {
  const below = DELAY_RAMP_STEPS[step].below;
  return {
    color: DELAY_RAMP_STEPS[step].color,
    from: step === LIGHTEST_STEP ? null : DELAY_RAMP_STEPS[step - 1].below,
    to: Number.isFinite(below) ? below : null,
    start,
    end,
  };
}

/** The groups of rows `sortByAvgDesc` ordered, heaviest first, each by the
 *  same cuts the delay ramp colours with; a group no row falls in is left
 *  out. */
export function routeDelayGroups(sorted: unknown[][]): RouteDelayGroup[] {
  const groups: RouteDelayGroup[] = [];
  let start = 0;
  for (let i = 1; i <= sorted.length; i++) {
    if (i === sorted.length || stepOf(sorted[i]) !== stepOf(sorted[start])) {
      groups.push(groupOf(stepOf(sorted[start]), start, i));
      start = i;
    }
  }
  return groups;
}
