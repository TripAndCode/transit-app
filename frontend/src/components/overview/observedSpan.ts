import type { OverviewServiceSplitDay } from "../../api/types";

export interface ObservedSpan {
  count: number;
  first: string;
  last: string;
}

/** The days the headline window actually has data on: how many, and the
 *  first and last of them. ISO dates order as strings. */
export function observedSpan(daily: readonly OverviewServiceSplitDay[]): ObservedSpan | null {
  if (daily.length === 0) return null;
  const dates = daily.map((row) => row.date).sort();
  return { count: dates.length, first: dates[0], last: dates[dates.length - 1] };
}
