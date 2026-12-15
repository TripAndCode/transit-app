import type { Scope } from "../../api/scope";

/** The time of day the Why screen's report views are fixed at. Those analyses
 *  (dwell and running time, headway regularity, weather) are computed per
 *  service day and cannot be split by band or hour, so the screen queries them
 *  over the whole day and its scope bar shows time as fixed, rather than
 *  greying a band the reader could pick and that would change nothing or
 *  empty the dwell split. Slow segments are found per band and pick their own. */
export const WHOLE_DAY = { time_band: "all", hour: null } as const satisfies Partial<Scope>;

export function wholeDay(scope: Scope): Scope {
  return { ...scope, ...WHOLE_DAY };
}
