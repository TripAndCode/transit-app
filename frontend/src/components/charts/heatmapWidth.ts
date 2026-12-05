/** The narrowest a date column may be; a longer period scrolls sideways
 *  rather than squeezing its columns thinner. */
export const MIN_CELL_W = 14;
/** The widest a date column may be, so a few days read as a grid of cells
 *  and not as a few giant blocks. A week still spans about as much as the
 *  fallback plot. */
export const MAX_CELL_W = 48;
/** The plot's width until the container has been measured, and wherever
 *  nothing is laid out (tests, a server render). */
const DEFAULT_INNER_W = 360;

/** One date column's width: the room `available` for the plot split across
 *  `count` dates, held between MIN_CELL_W and MAX_CELL_W. `available` is null
 *  until the container is measured. */
export function heatmapCellWidth(count: number, available: number | null): number {
  if (count <= 0) return MIN_CELL_W;
  const fill = (available ?? DEFAULT_INNER_W) / count;
  return Math.min(MAX_CELL_W, Math.max(MIN_CELL_W, fill));
}

/** The least distance between two date labels' centres, so neighbouring
 *  labels such as "11/14" never run into each other. */
const MIN_DATE_LABEL_GAP = 44;

/** Which date columns carry a label. Every `stride`-th date from the first is
 *  labelled, where the stride keeps labels at least MIN_DATE_LABEL_GAP apart
 *  and a period to at most eight labels. The last date always carries one: it
 *  replaces the final stride label, so it still sits at least a stride after
 *  the label before it, and when only one label fits it is the last date's. */
export function dateLabelIndices(count: number, cellW: number): number[] {
  if (count <= 0) return [];
  const stride = Math.max(1, Math.ceil(count / 8), Math.ceil(MIN_DATE_LABEL_GAP / cellW));
  const shown: number[] = [];
  for (let i = 0; i < count; i += stride) shown.push(i);
  const last = count - 1;
  shown[shown.length - 1] = last;
  return shown;
}
