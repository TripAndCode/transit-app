import { applyScopePatch, type DowFilter, type ScopePatch } from "../../api/scope";
import type { SupplyDayType } from "../../tabs/supply/supplyApi";

/** The scope's days that stand for a day type on the scope bar. Weekdays are
 *  the default timetable of the screens that count from one day type (a place,
 *  a corridor), so they read as the scope's default and the bar counts only
 *  Saturday or Sunday as a change. */
export function placeDow(dayType: SupplyDayType): DowFilter {
  if (dayType === "saturday") return "sat";
  if (dayType === "sunday_holiday") return "sun";
  return "all";
}

export function dayTypeOfDow(dow: DowFilter | null | undefined): SupplyDayType {
  if (dow === "sat") return "saturday";
  if (dow === "sun") return "sunday_holiday";
  return "weekday";
}

/** A scope bar patch, applied to the URL. A place or a corridor counts its
 *  planned service from one day type's timetable rather than filtering by the
 *  scope's days, so the days are written as `day_type` and the shared `dow` is
 *  left as the other screens set it. One write carries both, because two
 *  setters fired from one handler each start from the same URL and drop each
 *  other's keys. */
export function placeScopePatch(prev: URLSearchParams, patch: ScopePatch): URLSearchParams {
  const { dow, ...rest } = patch;
  const next = applyScopePatch(prev, rest);
  if ("dow" in patch) {
    const dayType = dayTypeOfDow(dow);
    if (dayType === "weekday") next.delete("day_type");
    else next.set("day_type", dayType);
  }
  return next;
}
