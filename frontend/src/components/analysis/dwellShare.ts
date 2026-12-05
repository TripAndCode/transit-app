import type { DwellRunPayload } from "../../api/types";

type DwellRunRoute = DwellRunPayload["routes"][number];

/** Dwell's share of dwell plus running time, from the two averages. A route
 *  with either average missing, or nothing to divide, has no share to draw. */
export function dwellShare(r: Pick<DwellRunRoute, "dwell_avg_sec" | "run_avg_sec">): number | null {
  const { dwell_avg_sec: dwell, run_avg_sec: run } = r;
  if (dwell == null || run == null) return null;
  const total = dwell + run;
  return total > 0 ? dwell / total : null;
}

/** Largest dwell share first. Ties break on route_code ascending, since the
 *  pipeline's order carries no promise; routes without a share follow in the
 *  same code order. */
export function orderByDwellShare(routes: readonly DwellRunRoute[]): DwellRunRoute[] {
  const keyed = routes.map((r) => ({ r, share: dwellShare(r) }));
  keyed.sort((a, b) => {
    if ((a.share == null) !== (b.share == null)) return a.share == null ? 1 : -1;
    if (a.share != null && b.share != null && a.share !== b.share) return b.share - a.share;
    return a.r.route_code < b.r.route_code ? -1 : a.r.route_code > b.r.route_code ? 1 : 0;
  });
  return keyed.map((k) => k.r);
}
