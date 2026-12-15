import type { TrendPayload } from "../../api/types";
import { bandOf, type Band } from "../../api/timeBands";
import { isoDow } from "./trendFocus";

/** The trend's headline: the weekday × time band with the highest average
 *  delay, and how much data that average rests on. */
export type TrendAnswer = {
  dow: number;
  band: Band;
  avgMin: number;
  samples: number;
  days: number;
};

/** Calendar days from `from` to `to`, both ends included, never under 1. */
export function rangeDaysOf(from: string, to: string): number {
  return Math.max(1, Math.round((new Date(to).getTime() - new Date(from).getTime()) / 86400000) + 1);
}

type HourlyCell = TrendPayload["hourly"][number];

/** A cell counts only when it holds an average, the same cells the server
 *  pools into its weekday × band grid. */
function observed(cell: HourlyCell): boolean {
  return cell.avg_min != null && cell.samples > 0;
}

/** The answer the trend opens with. Over a single day there is no weekday
 *  pattern to name, and a range whose every bucket is too thin has no worst.
 *  A worst that none of the hourly cells backs has no basis to state. */
export function trendAnswer(payload: TrendPayload | undefined, rangeDays: number): TrendAnswer | null {
  const worst = payload?.dow_band.worst;
  if (!payload || !worst || rangeDays < 2) return null;
  const dates = new Set<string>();
  for (const cell of payload.hourly) {
    if (observed(cell) && isoDow(cell.date) === worst.dow && bandOf(cell.hour) === worst.band) dates.add(cell.date);
  }
  if (dates.size === 0) return null;
  return { dow: worst.dow, band: worst.band, avgMin: worst.expected_avg_min, samples: worst.samples, days: dates.size };
}

/** How many days in the range had observations, and how many observations. */
export function trendBasis(hourly: TrendPayload["hourly"]): { days: number; samples: number } {
  const dates = new Set<string>();
  let samples = 0;
  for (const cell of hourly) {
    if (!observed(cell)) continue;
    dates.add(cell.date);
    samples += cell.samples;
  }
  return { days: dates.size, samples };
}
