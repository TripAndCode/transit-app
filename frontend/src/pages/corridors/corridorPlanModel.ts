import type { ChartSource } from "../places/placeChartModel";
import type { CorridorResponse, PairDirection } from "./corridorsApi";

/** The corridor's trips per hour in the shape the place chart draws, a trip
 *  read as one departure from the corridor's first place it reaches. */
export function corridorChartSource(corridor: CorridorResponse): ChartSource {
  return {
    operators: corridor.operators.map((o) => ({
      agency_id: o.agency_id,
      agency_name: o.agency_name,
      planned: { hours: o.planned.hours?.map((h) => ({ hour: h.hour, departures: h.trips })) ?? null },
    })),
    combined: { hours: corridor.combined.hours.map((h) => ({ hour: h.hour, departures: h.trips })) },
  };
}

export interface PairSummary {
  firstHour: number;
  lastHour: number;
  minPerHour: number;
  maxPerHour: number;
  /** Hours between the first and the last with no departure. */
  quietHours: number;
  /** The longest wait within an hour, at the earliest hour it occurs. */
  longest: { minutes: number; hour: number } | null;
}

/** What one direction of a stretch offers through the day, or null when no
 *  departure on it has a time. */
export function pairSummary(plan: PairDirection): PairSummary | null {
  if (!plan.departures || plan.hours.length === 0) return null;
  const counts = plan.hours.map((h) => h.departures);
  const firstHour = plan.hours[0].hour;
  const lastHour = plan.hours[plan.hours.length - 1].hour;
  let longest: PairSummary["longest"] = null;
  for (const h of plan.hours) {
    if (h.longest_gap_min != null && (longest == null || h.longest_gap_min > longest.minutes)) {
      longest = { minutes: h.longest_gap_min, hour: h.hour };
    }
  }
  return {
    firstHour,
    lastHour,
    minPerHour: Math.min(...counts),
    maxPerHour: Math.max(...counts),
    quietHours: lastHour - firstHour + 1 - plan.hours.length,
    longest,
  };
}
