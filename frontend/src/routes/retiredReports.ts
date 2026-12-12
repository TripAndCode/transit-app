import type { ServiceFilter } from "../api/scope";
import { reportHref, type ReportTypeId } from "./destinations";

/** Retired report ids, each now the route delay list on one timetable. A
 *  retired list read every day of its timetable whatever the day-of-week
 *  filter said, so its link's `dow` goes and the timetable becomes the filter. */
const RETIRED_REPORTS: Record<string, { report: ReportTypeId; service: ServiceFilter }> = {
  dow_weekday: { report: "route_delay", service: "平日" }, // i18n-ignore: query contract
  dow_weekend: { report: "route_delay", service: "土日祝" }, // i18n-ignore: query contract
};

/** The report a retired id now opens, with `params` rewritten for it, or
 *  null for an id that was never retired. */
function retire(reportType: string, params: URLSearchParams): ReportTypeId | null {
  if (!Object.hasOwn(RETIRED_REPORTS, reportType)) return null;
  const { report, service } = RETIRED_REPORTS[reportType];
  params.delete("dow");
  params.set("service", service);
  return report;
}

/** The query a screen's link lands on when its `report` names a retired id,
 *  or null when it names none. */
export function retiredReportSearch(search: string): string | null {
  const params = new URLSearchParams(search);
  const report = retire(params.get("report") ?? "", params);
  if (report == null) return null;
  params.set("report", report);
  return `?${params.toString()}`;
}

/** reportHref, for a report type that may be a retired id. */
export function reportTarget(agencyId: string, reportType: string, search: string): string {
  const params = new URLSearchParams(search);
  const report = retire(reportType, params);
  return report == null ? reportHref(agencyId, reportType, search) : reportHref(agencyId, report, params.toString());
}
