import { isoDaysBefore } from "../../api/scope";
import { REPORT_ROWS_MAX } from "../../api/hooks";
import type { ReportFigures, RouteSegment, RouteShapeStop, RouteVariant } from "../../api/types";

const DAY_MS = 86_400_000;

/** How many days `from` through `to` spans, both included. */
export function windowDays(from: string, to: string): number {
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / DAY_MS) + 1;
}

/** The window of the same length that ends the day before `from`, so a
 *  comparison shares no day with the window it is compared with. */
export function previousWindow(from: string, to: string): { from: string; to: string } {
  return { from: isoDaysBefore(from, windowDays(from, to)), to: isoDaysBefore(from, 1) };
}

/** The smallest increase, in minutes, that still reads as one at the page's
 *  one decimal. */
const MIN_RISE_MIN = 0.05;

export type SegmentRise = { from: RouteShapeStop; to: RouteShapeStop; increaseMin: number };

/** The `n` segments where delay grows most, largest first and ties in stop
 *  order, among those whose two stops `stops` lists. */
export function largestRises(segments: RouteSegment[] | undefined, stops: RouteShapeStop[], n = 2): SegmentRise[] {
  const bySequence = new Map(stops.map((s) => [s.stop_sequence, s]));
  const rises: SegmentRise[] = [];
  for (const segment of segments ?? []) {
    const from = bySequence.get(segment.from_sequence);
    const to = bySequence.get(segment.to_sequence);
    if (from && to && segment.increase_min >= MIN_RISE_MIN) rises.push({ from, to, increaseMin: segment.increase_min });
  }
  rises.sort((a, b) => b.increaseMin - a.increaseMin || a.from.stop_sequence - b.from.stop_sequence);
  return rises.slice(0, n);
}

/** The most observed variant that runs between `current`'s end stops the
 *  other way, or null. A loop, which starts where it ends, has none. */
export function reverseVariant(variants: RouteVariant[], current: string | null): RouteVariant | null {
  const shown = variants.find((v) => v.shape_id === current);
  if (!shown || shown.first_stop_name === shown.last_stop_name) return null;
  return (
    variants.find(
      (v) => v.shape_id !== shown.shape_id && v.first_stop_name === shown.last_stop_name && v.last_stop_name === shown.first_stop_name,
    ) ?? null
  );
}

/** The variants a reader can pick from: the observed ones, plus the one on
 *  screen when the window never observed it. A pinned variant stays the
 *  reader's choice across a date change, so it stays in the list with no
 *  share, named by the stops the page lists for it. */
export function pickableVariants(observed: RouteVariant[], shown: string | null, stops: RouteShapeStop[]): RouteVariant[] {
  if (shown == null || stops.length === 0 || observed.some((v) => v.shape_id === shown)) return observed;
  const pinned: RouteVariant = {
    shape_id: shown,
    first_stop_name: stops[0].stop_name,
    last_stop_name: stops[stops.length - 1].stop_name,
    stop_count: stops.length,
    samples: 0,
    share_pct: 0,
  };
  return [...observed, pinned];
}

/** The word for a stop with no departure observed: the last stop is the
 *  last stop, since nothing departs it; any other is missing. */
export function missingStopKey(stop: RouteShapeStop, stops: RouteShapeStop[]): "terminus" | "missing" {
  return stop.stop_sequence === stops.at(-1)?.stop_sequence ? "terminus" : "missing";
}

/** The stop the page opens on: the one with the largest delay, since most
 *  feeds read a trip's first stop as exactly on time. */
export function initialStop(stops: RouteShapeStop[]): RouteShapeStop | undefined {
  let best: RouteShapeStop | undefined;
  for (const s of stops) {
    if (s.avg_min != null && (best?.avg_min == null || s.avg_min > best.avg_min)) best = s;
  }
  return best ?? stops[0];
}

export type RouteStanding = {
  avgMin: number | null;
  /** Competition ranks among the agency's ranked routes: the mean most
   *  delayed first, the on-time rate lowest first. */
  rank: number | null;
  ranked: number | null;
  rankingComplete: boolean;
  onTimePct: number | null;
  onTimeRank: number | null;
  late5Pct: number | null;
  late5Count: number | null;
  p50Min: number | null;
  p90Min: number | null;
  samples: number | null;
  /** No list names the route and every list was read whole, so none could
   *  name it further down. */
  unlisted: boolean;
};

export type StandingSources = {
  ranking?: ReportFigures;
  onTime?: ReportFigures;
  worst?: ReportFigures;
};

function rowsOf(report: ReportFigures | undefined): unknown[][] {
  return (report?.rows ?? []) as unknown[][];
}

function rowOf(report: ReportFigures | undefined, route: string): unknown[] | null {
  return rowsOf(report).find((r) => r[0] === route) ?? null;
}

/** A list without a total is cut exactly when it fills the page limit. */
function isComplete(report: ReportFigures | undefined): boolean {
  if (!report) return false;
  const total = report.rows_total;
  return total != null ? report.rows.length >= total : report.rows.length < REPORT_ROWS_MAX;
}

function numberOr(value: unknown): number | null {
  return value == null ? null : Number(value);
}

/** One route's figures as the agency's own route lists state them, so the
 *  route's page and the Routes lists state the same figures. Its places are
 *  competition ranks among the ranked routes, so they can differ from a
 *  list's row number where routes tie or fall below the floor. A list leaves out a
 *  route it does not rank (too few observations, a retired code, a feed that
 *  never reports delay), and the route then has no figure from it.
 *
 *  A route tied with others shares their place, so every route at the
 *  extreme reads first. The ranking list is sorted most delayed first, so a
 *  cut list still holds every route above a route it names. The on-time rank
 *  needs the whole of both lists and the same set of routes, or it would
 *  count places out of a different N than the delay rank. */
export function routeStanding(route: string, sources: StandingSources): RouteStanding {
  const rankingRow = rowOf(sources.ranking, route);
  const onTimeRow = rowOf(sources.onTime, route);
  const worstRow = rowOf(sources.worst, route);
  const rankingRows = rowsOf(sources.ranking);
  const ranks = (rows: unknown[][], worse: (other: number) => boolean) =>
    1 + rows.filter((r) => worse(Number(r[2]))).length;
  const avg = rankingRow ? Number(rankingRow[2]) : null;
  const rank = avg == null ? null : ranks(rankingRows, (other) => other > avg);
  const rankedCount = rankingRow ? (sources.ranking?.rows_total ?? rankingRows.length) : null;

  const rankedRoutes = new Set(rankingRows.map((r) => r[0]));
  const onTimeAmongRanked = rowsOf(sources.onTime).filter((r) => rankedRoutes.has(r[0]));
  const onTimePct = onTimeRow ? Number(onTimeRow[2]) : null;
  const sameRoutes =
    isComplete(sources.ranking) && isComplete(sources.onTime) && onTimeAmongRanked.length === rankedCount;
  const onTimeRank =
    onTimePct != null && rankingRow && sameRoutes ? ranks(onTimeAmongRanked, (other) => other < onTimePct) : null;

  const late5Fallback = (rankingRow || onTimeRow) && isComplete(sources.worst);
  return {
    avgMin: numberOr(rankingRow?.[2] ?? onTimeRow?.[3] ?? worstRow?.[3]),
    rank,
    ranked: rankedCount,
    rankingComplete: isComplete(sources.ranking),
    onTimePct,
    onTimeRank,
    late5Pct: worstRow ? (Number(worstRow[2]) / Number(worstRow[4])) * 100 : late5Fallback ? 0 : null,
    late5Count: worstRow ? Number(worstRow[2]) : late5Fallback ? 0 : null,
    p50Min: numberOr(rankingRow?.[3]),
    p90Min: numberOr(rankingRow?.[4]),
    samples: numberOr(onTimeRow?.[4] ?? rankingRow?.[5] ?? worstRow?.[4]),
    unlisted:
      !(rankingRow || onTimeRow || worstRow) &&
      isComplete(sources.ranking) &&
      isComplete(sources.onTime) &&
      isComplete(sources.worst),
  };
}
