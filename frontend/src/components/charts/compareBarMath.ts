import { niceAxis } from "./niceAxis";
import { roundTenth } from "../../utils/format";

export type Period = "weekday" | "weekend";
export const PERIODS: readonly Period[] = ["weekday", "weekend"];

export type CompareRow = {
  route_code: string;
  weekday: number | null;
  weekend: number | null;
  /** The observations each side's mean rests on; null when the response names none. */
  weekday_n: number | null;
  weekend_n: number | null;
};

function cell(v: unknown): number | null {
  if (v == null || v === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

/** `compare_ranking` rows are `[route_code, weekday_avg_min, weekend_avg_min,
 *  abs_delta_min, signed_delta_min, weekday_samples, weekend_samples]`; the
 *  two deltas are recomputed here from the printed figures, so only the
 *  other five columns are read. */
export function parseCompareRows(rows: readonly unknown[][]): CompareRow[] {
  return rows.map((r) => ({
    route_code: String(r[0] ?? ""),
    weekday: cell(r[1]),
    weekend: cell(r[2]),
    weekday_n: cell(r[5]),
    weekend_n: cell(r[6]),
  }));
}

/** Weekday minus weekend as printed (to the tenth), so the gap always matches
 *  the two figures on screen, and is 0 (never -0) when they print the same.
 *  Null when either side has no reading. */
export function deltaFor(row: CompareRow): number | null {
  if (row.weekday == null || row.weekend == null) return null;
  const tenths = Math.round((roundTenth(row.weekday) - roundTenth(row.weekend)) * 10);
  return tenths === 0 ? 0 : tenths / 10;
}

/** Largest printed gap first, so the order matches the figures on screen
 *  rather than the unrounded values behind them; a route missing a side has
 *  no gap and sinks to the bottom; ties break on route_code ascending. */
export function orderRows(rows: readonly CompareRow[]): CompareRow[] {
  const size = (r: CompareRow) => {
    const d = deltaFor(r);
    return d == null ? null : Math.abs(d);
  };
  return [...rows].sort((a, b) => {
    const av = size(a);
    const bv = size(b);
    if (av == null) return bv == null ? a.route_code.localeCompare(b.route_code) : 1;
    if (bv == null) return -1;
    return bv - av || a.route_code.localeCompare(b.route_code);
  });
}

/** Which side runs later and by how much, as printed: `later` is null when
 *  the two print the same. Null when either side has no reading. */
export function gapVerdict(row: CompareRow): { later: Period | null; minutes: number } | null {
  const d = deltaFor(row);
  if (d == null) return null;
  if (d === 0) return { later: null, minutes: 0 };
  return { later: d > 0 ? "weekday" : "weekend", minutes: Math.abs(d) };
}

/** The one minutes axis every row is drawn against. It reaches below zero
 *  only when a route's mean runs early, so an early dot is never pinned to
 *  the zero line. */
export function compareAxis(rows: readonly CompareRow[]) {
  const values = rows.flatMap((r) => [r.weekday, r.weekend]).filter((v): v is number => v != null);
  const low = Math.min(0, ...values);
  const high = Math.max(1, ...values);
  return niceAxis(low, high, 5);
}

/** A reading's place on the axis as a share of its width; no reading is null. */
export function axisShare(min: number | null, axis: { low: number; high: number }): number | null {
  if (min == null) return null;
  return (min - axis.low) / (axis.high - axis.low);
}

/** How many rows are listed before the rest fold behind a disclosure. */
export const COMPARE_ROWS_SHOWN = 15;
