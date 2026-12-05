/** The narrowest a date column may be; a longer period scrolls sideways
 *  rather than squeezing its columns thinner. */
export const MIN_CELL_W = 14;
/** The widest a date column may be, so a few days read as a grid of cells
 *  and not as a few giant blocks. */
export const MAX_CELL_W = 32;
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
