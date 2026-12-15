import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useAgencyId } from "../../api/useAgencyId";
import { useRouteNames } from "../../api/useRouteNames";
import { fixedTenth } from "../../utils/format";
import { ReportTable } from "../ReportTable";
import { delayRangeLabel } from "../charts/delayScale";
import { routeDelayGroups, sortByAvgDesc } from "./routeDelayGrouping";
import "./RouteDelayGroups.css";

/** The route delay list folded by how late each route runs on average, one
 *  band of the delay ramp per fold, the slowest band open. The folds rank
 *  their rows as one list, so a route's rank does not depend on which band
 *  holds it. */
export function RouteDelayGroups({
  rows,
  minSamples,
  showStatistics,
}: {
  rows: unknown[][];
  minSamples: number | null;
  showStatistics: boolean;
}) {
  const { t } = useTranslation();
  const names = useRouteNames(useAgencyId());
  const sorted = sortByAvgDesc(rows);
  return (
    <div className="route-delay-groups">
      {routeDelayGroups(sorted).map((group, i) => {
        const first = sorted[group.start];
        const avg = first[2];
        const summary = (
          <>
            <span className="route-delay-group__swatch" aria-hidden="true" style={{ background: group.color }} />
            <span className="route-delay-group__range">{delayRangeLabel(t, group.from, group.to)}</span>{" "}
            <span className="route-delay-group__count">
              {t("reports.route_delay_groups.count", { count: group.end - group.start })}
            </span>{" "}
            {typeof avg === "number" && (
              <span className="route-delay-group__slowest">
                {t("reports.route_delay_groups.slowest", {
                  route: names.format(String(first[0] ?? "")),
                  avg: t("common.minutes_value", { value: fixedTenth(avg) }),
                })}
              </span>
            )}
          </>
        );
        return (
          <Fold key={group.color} initiallyOpen={i === 0} summary={summary}>
            <ReportTable
              reportType="route_delay"
              rows={sorted}
              range={{ start: group.start, end: group.end }}
              minSamples={minSamples}
              names={names}
              showStatistics={showStatistics}
            />
          </Fold>
        );
      })}
    </div>
  );
}

/** A band's rows mount only while it is open. `range` draws a band without
 *  ReportTable's row cap, so a closed band left mounted would put the whole
 *  list on the page at once. */
function Fold({ initiallyOpen, summary, children }: { initiallyOpen: boolean; summary: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(initiallyOpen);
  return (
    <details className="route-delay-group" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{summary}</summary>
      {open && children}
    </details>
  );
}
