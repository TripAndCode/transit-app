import { isoDaysBefore, type Scope } from "../../api/scope";
import type { Band } from "../../api/timeBands";
import type { ScopeApplied } from "../../components/scope/scopePhrases";
import type { SlowZoneDayType } from "./slowZonesApi";

const WEEKEND_DAYS: readonly string[] = ["sat", "sun"];

/** The day type the scope's days ask for. The slow zones are found per day
 *  type, so a pick of weekend days reads as weekends and holidays, and any
 *  other pick, every day included, as weekdays. */
export function slowZoneDayType(dow: Scope["dow"]): SlowZoneDayType {
  if (dow === "weekend") return "weekend_holiday";
  if (dow === "all" || dow === "weekday") return "weekday";
  return dow.split(",").every((d) => WEEKEND_DAYS.includes(d)) ? "weekend_holiday" : "weekday";
}

/** The band the scope's time asks for. The slow zones are found per band,
 *  with no whole day, so the whole day reads as the morning peak. */
export function slowZoneBand(scope: Pick<Scope, "time_band">): Band {
  return scope.time_band === "all" ? "morning" : scope.time_band;
}

/** The days and band are the only conditions the slow zones read; every other
 *  field is named so the bar greys it rather than counting it as used. */
export const SLOW_ZONE_APPLIED: ScopeApplied = {
  dow: true,
  time_band: true,
  hour: false,
  service: false,
  from: false,
  to: false,
  routes: false,
  stop: false,
  dir: false,
  late: false,
  early: false,
};

/** The scope the slow zones answer for, as the bar shows it: the day type and
 *  band they were found for, every route, and the weeks they were found over
 *  once those are known. */
export function slowZoneScope(dayType: SlowZoneDayType, band: Band, weeks: readonly string[]): Partial<Scope> {
  const shown: Partial<Scope> = { dow: dayType === "weekend_holiday" ? "weekend" : "weekday", time_band: band, hour: null, routes: [] };
  if (weeks.length === 0) return shown;
  return { ...shown, from: weeks[0], to: isoDaysBefore(weeks[weeks.length - 1], -6) };
}
