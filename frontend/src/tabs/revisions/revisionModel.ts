import type { RevisionDayType, TimetableRevision } from "../../api/types";
import { EM_DASH } from "../../utils/format";
import { DEFAULT_BAND, DEFAULT_GAP_MIN } from "../supply/supplyModel";

/** The day types a revision is compared on, in display order. */
export const REVISION_DAY_TYPES = ["weekday", "saturday", "sunday_holiday"] as const satisfies readonly RevisionDayType[];

/** A departure in seconds after the service day's midnight, written as the
 *  timetable writes it: a departure after midnight reads 24:30, not 0:30. */
export function serviceClock(sec: number | null): string {
  if (sec == null) return EM_DASH;
  const hours = Math.floor(sec / 3600);
  const minutes = Math.floor((sec % 3600) / 60);
  return `${hours}:${String(minutes).padStart(2, "0")}`;
}

/** The revision a page shows: the one `on` names when the list has it, else
 *  the newest, which the list gives first. */
export function pickRevision(revisions: readonly TimetableRevision[], on: string | null): TimetableRevision | null {
  return revisions.find((r) => r.first_day === on) ?? revisions[0] ?? null;
}

/** The band of service-day hours and the threshold the new gaps are read
 *  under, which the tracker's workbook reads them under too. */
export interface RevisionBand {
  fromHour: number;
  toHour: number;
  gapMin: number;
}

export const DEFAULT_REVISION_BAND: RevisionBand = { ...DEFAULT_BAND, gapMin: DEFAULT_GAP_MIN };

/** Why a band asks nothing: one that ends before it starts, or a threshold
 *  the band does not exceed, since no gap outlasts the band. */
export function bandProblem({ fromHour, toHour, gapMin }: RevisionBand): "band_invalid" | "gap_too_long" | null {
  if (toHour <= fromHour) return "band_invalid";
  return gapMin >= (toHour - fromHour) * 60 ? "gap_too_long" : null;
}

/** The tracker's workbook for the revision starting `on`: the stops, the new
 *  gaps under `band` and every day type's routes. A band that asks nothing
 *  leaves the server's own. */
export function revisionWorkbookPath(agencyId: number, on: string, band: RevisionBand): string {
  const params = new URLSearchParams({ on, format: "xlsx" });
  if (bandProblem(band) == null) {
    params.set("from_hour", String(band.fromHour));
    params.set("to_hour", String(band.toHour));
    params.set("gap_min", String(band.gapMin));
  }
  return `/api/${agencyId}/timetable-revisions/diff?${params.toString()}`;
}
