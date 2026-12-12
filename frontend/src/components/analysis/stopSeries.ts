import type { RouteShapeResponse, RouteShapeStop } from "../../api/types";

export function orderedStops(data: RouteShapeResponse): RouteShapeStop[] {
  return [...data.stops, ...(data.unobserved_stops ?? []).map((s) => ({ ...s, avg_min: null, samples: 0 }))]
    .sort((a, b) => a.stop_sequence - b.stop_sequence);
}

/** Match actual stop ids AND sequence, never a different stop at the same index. */
export function matchedPrevious(stop: RouteShapeStop, previous: RouteShapeStop[]): number | null {
  if (!stop.stop_id) return null;
  return previous.find((s) => s.stop_id === stop.stop_id && s.stop_sequence === stop.stop_sequence)?.avg_min ?? null;
}

/** The bars share one minute scale. It never ends below ten minutes, so the
 * five-minute reference line always sits inside it, and its ticks always
 * include five. */
export function stopBarScale(stops: RouteShapeStop[]): { max: number; ticks: number[] } {
  const top = Math.max(0, ...stops.map((s) => s.avg_min ?? 0));
  const step = top > 20 ? 10 : 5;
  const max = Math.max(10, Math.ceil(top / step) * step);
  const ticks = [0, 5];
  for (let tick = 10; tick <= max; tick += step) ticks.push(tick);
  return { max, ticks };
}

/** A bar's length as a share of the scale. A stop that left early on average
 * (a negative mean) draws no bar; its value still shows in the number column. */
export function barShare(avg: number | null, max: number): number {
  if (avg == null || avg <= 0) return 0;
  return Math.min(avg, max) / max;
}

export function stopSamplesRange(stops: RouteShapeStop[]): { min: number; max: number } | null {
  const counts = stops.map((s) => s.samples).filter((n) => n > 0);
  if (counts.length === 0) return null;
  return { min: Math.min(...counts), max: Math.max(...counts) };
}
