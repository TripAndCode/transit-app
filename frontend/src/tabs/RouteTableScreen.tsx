import { useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { REPORT_ROWS_MAX, reportQueryString, useHeadwayQuality, useReport, type ReportOptions } from "../api/hooks";
import { apiUrl } from "../api/client";
import { useJumpToLatestDataRange } from "../api/latestDataWindow";
import { useScope } from "../api/scope";
import { useAgencyId } from "../api/useAgencyId";
import { useRouteNames } from "../api/useRouteNames";
import { ScopeBar } from "../components/scope/ScopeBar";
import { EmptyState } from "../components/EmptyState";
import { buildFilterCtxRecoveries, buildFilterCtxReasons } from "../components/emptyStateRecoveries";
import { ErrorBanner } from "../components/ErrorBanner";
import { ExportMenu } from "../components/ExportMenu";
import { SkeletonTable } from "../components/Skeleton";
import { StillWorking } from "../components/StillWorking";
import { ReportTable } from "../components/ReportTable";
import { DefinitionMetaBlock, OnTimeDefinition } from "../components/DefinitionMetaBlock";
import { HeadwayQualityPanel } from "../components/HeadwayQualityPanel";
import { PerformanceStandardPanel } from "../components/PerformanceStandardPanel";
import { StatisticsToggle } from "../components/analysis/StatisticsToggle";
import { useShowStatistics } from "../api/statisticsPref";
import { LeftOutLine, RowsShown, SparseToggle } from "../components/analysis/RankingCoverage";
import { TablePager } from "../components/analysis/TablePager";
import { RouteReferenceLegend } from "../components/analysis/RouteReference";
import { onTimeReferenceMark } from "../components/analysis/routeReferenceText";
import {
  ROUTE_TABLE_SORTS,
  ROUTE_TABLE_SORT_LABELS,
  routeTableSortDirection,
  routeTableView,
  type RouteTableOrder,
  type RouteTableView,
} from "../routes/destinations";
import { formatDateRange, formatDuration, formatNumber } from "../utils/format";
import "./analysisTab.css";
import "./routeTable.css";

/** How many routes one page of the table lists. Up to `REPORT_ROWS_MAX`
 *  routes arrive at once; pages only divide what is drawn. */
const PAGE_ROWS = 20;

const ORDERS = [
  ["worst", "routeTable.order.worst"],
  ["best", "routeTable.order.best"],
] as const satisfies readonly (readonly [RouteTableOrder, string])[];

/** The days a window covers, both ends included. */
function windowDays(from: string, to: string): number {
  return Math.round((Date.parse(to) - Date.parse(from)) / 86_400_000) + 1;
}

/** The Routes screen: every route in one table, sorted by the figure the
 *  reader picks, each row opening its route. The sort and order live in the
 *  URL (`sort`, `order`), and a link naming one of the route lists the table
 *  replaced opens it sorted the way that list was (`routeTableView`). */
export function RouteTableScreen() {
  const { t } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const id = useAgencyId();
  const routeNames = useRouteNames(id);
  const [ctx, update] = useScope();
  const [showStatistics] = useShowStatistics();
  const jumpToLatestData = useJumpToLatestDataRange(id);
  const view = routeTableView(searchParams);
  const includeSparse = searchParams.get("sparse") === "1";
  const kept = { retired: searchParams.get("retired") === "1", zero_delay: searchParams.get("zero_delay") === "1" };
  // Showing every route outlasts a new sort, filter or window, for as long as
  // the screen stays mounted.
  const [showAll, setShowAll] = useState(false);
  const options: ReportOptions = {
    sort: view.sort,
    order: view.order === "best" ? "best" : undefined,
    includeSparse,
    includeRetired: kept.retired,
    includeZeroDelay: kept.zero_delay,
    limit: REPORT_ROWS_MAX,
  };
  const report = useReport(id, "route_table", ctx, options);
  const data = report.data?.report_type === "route_table" ? report.data : undefined;
  // A page belongs to the table it was turned in: any other sort, filter or
  // window opens on the first page.
  const pageKey = `${id}?${reportQueryString(ctx, options)}`;
  const [paging, setPaging] = useState({ key: pageKey, page: 0 });
  if (paging.key !== pageKey) setPaging({ key: pageKey, page: 0 });
  const tableTop = useRef<HTMLDivElement>(null);
  const allRows = data?.rows ?? [];
  const lastPage = Math.max(0, Math.ceil(allRows.length / PAGE_ROWS) - 1);
  const page = paging.key === pageKey ? Math.min(paging.page, lastPage) : 0;
  const range = showAll ? { start: 0, end: allRows.length } : { start: page * PAGE_ROWS, end: (page + 1) * PAGE_ROWS };

  /** Turns to `next`, bringing the table's head back into view when the
   *  reader has scrolled past it, so the new page reads from its first rank. */
  function turnTo(next: number) {
    setPaging({ key: pageKey, page: next });
    const top = tableTop.current;
    if (top && top.getBoundingClientRect().top < 0) top.scrollIntoView?.({ block: "start" }); // jsdom has no scrollIntoView
  }
  // The table's sort marks follow the rows on screen: while another sort
  // loads, the rows held are still in the order they arrived in.
  const shown: RouteTableView = data?.sort ? { sort: data.sort, order: data.order ?? "worst" } : view;
  const reference = data?.reference ?? null;
  // The toggle only where a table it changes is drawn: the routes, or
  // headway quality under the on-time sort (the panel's own query, shared).
  const headway = useHeadwayQuality(id, ctx, view.sort === "on_time" && id != null);
  const headwayTable = view.sort === "on_time" && (headway.data?.rows.length ?? 0) > 0;

  /** Writes the table's params. The current sort and order go into `sort`
   *  and `order` first, in place of a former list's `report`, so changing one
   *  thing keeps the rest of what the reader sees. */
  function setTableParams(patch: Record<string, string | null>) {
    setSearchParams((prev) => {
      const current = routeTableView(prev);
      const next = new URLSearchParams(prev);
      next.delete("report");
      next.set("sort", current.sort);
      if (current.order === "best") next.set("order", "best");
      else next.delete("order");
      for (const [key, value] of Object.entries(patch)) {
        if (value == null) next.delete(key);
        else next.set(key, value);
      }
      return next;
    });
  }

  return (
    <div className="analysis-tab route-table-screen">
      <ScopeBar applied={data?.scope_applied} />
      <div className="route-table-screen__body">
        <div className="route-table__head">
          <h2>{t("routeTable.title")}</h2>
          {/* The table has no print view; its files come from the server, which
              writes the same rows with the definitions the screen leaves out. */}
          {id != null && (
            <ExportMenu
              csv={null}
              showPrint={false}
              fileLinks={
                data
                  ? {
                      csv: apiUrl(`/api/${id}/reports/route_table?${reportQueryString(ctx, options)}&format=csv`),
                      xlsx: apiUrl(`/api/${id}/reports/route_table?${reportQueryString(ctx, options)}&format=xlsx`),
                    }
                  : null
              }
              snapshot={{ screen: "route_table", agencyId: id, query: reportQueryString(ctx, options) }}
            />
          )}
        </div>
        {data?.ctx && (
          <p className="route-table__window">
            {t("routeTable.window", {
              count: windowDays(data.ctx.from, data.ctx.to),
              range: formatDateRange(data.ctx.from, data.ctx.to, { year: false }),
            })}
            {data.reliable_min_samples != null && t("definitionMeta.sentence_separator") + t("routeTable.floor", { floor: formatNumber(data.reliable_min_samples) })}
          </p>
        )}
        {data?.definition && (
          <DefinitionMetaBlock definition={data.definition}>
            {reference && data.rows.length > 0 && (
              <RouteReferenceLegend refs={reference} timeBand={data.ctx?.time_band ?? ctx.time_band} />
            )}
          </DefinitionMetaBlock>
        )}
        <div className="route-table__controls">
          <div className="route-table__seg" role="group" aria-label={t("routeTable.sort.label")}>
            {ROUTE_TABLE_SORTS.map((sort) => (
              <button key={sort} type="button" aria-pressed={view.sort === sort} onClick={() => setTableParams({ sort })}>
                {t(ROUTE_TABLE_SORT_LABELS[sort])}
              </button>
            ))}
          </div>
          <div className="route-table__seg" role="group" aria-label={t("routeTable.order.label")}>
            {ORDERS.map(([order, labelKey]) => (
              <button
                key={order}
                type="button"
                aria-pressed={view.order === order}
                onClick={() => setTableParams({ order: order === "best" ? "best" : null })}
              >
                {t(labelKey)}
              </button>
            ))}
          </div>
        </div>
        {data && (
          <div className="route-table__coverage">
            {data.reliable_min_samples != null && (
              <SparseToggle
                checked={includeSparse}
                floor={data.reliable_min_samples}
                onChange={(on) => setTableParams({ sparse: on ? "1" : null })}
              />
            )}
            <LeftOutLine
              counts={{ retired: data.retired_rows, zero_delay: data.zero_delay_rows }}
              kept={kept}
              onChange={(reason, on) => setTableParams({ [reason]: on ? "1" : null })}
            />
            {(data.rows.length > 0 || headwayTable) && <StatisticsToggle />}
          </div>
        )}
        {report.error && <ErrorBanner error={report.error} onRetry={() => report.refetch()} />}
        {report.isFetching && (
          <>
            {!data && <SkeletonTable rows={10} rowHeight={40} />}
            <StillWorking scope={ctx} update={update} />
          </>
        )}
        {data &&
          (data.rows.length > 0 ? (
            <div ref={tableTop} className="route-table__body" aria-busy={report.isFetching || undefined}>
              <ReportTable
                reportType="route_table"
                rows={allRows}
                range={range}
                minSamples={data.reliable_min_samples}
                sortBy={shown.sort}
                sortDirection={routeTableSortDirection(shown)}
                earlyDepartureSec={data.definition.early_departure_sec}
                cellMarks={reference ? { 2: (row) => onTimeReferenceMark(reference, row, t) } : undefined}
                showStatistics={showStatistics}
              />
              {data.rows.length > PAGE_ROWS && (
                <TablePager
                  page={page}
                  pageSize={PAGE_ROWS}
                  count={data.rows.length}
                  total={data.rows_total ?? data.rows.length}
                  showAll={showAll}
                  onPage={turnTo}
                  onShowAll={(on) => {
                    setShowAll(on);
                    if (!on) turnTo(0);
                  }}
                />
              )}
              {(showAll || data.rows.length <= PAGE_ROWS) && data.rows_total != null && data.rows_total > data.rows.length && (
                <RowsShown shown={data.rows.length} total={data.rows_total} />
              )}
              <div className="route-table__notes">
                <OnTimeDefinition definition={data.definition} />
                {showStatistics && data.definition.early_departure_sec != null && (
                  <p>{t("routeTable.early_note", { early: formatDuration(data.definition.early_departure_sec) })}</p>
                )}
                <p>{t("routeTable.late5_note")}</p>
              </div>
            </div>
          ) : (
            <EmptyState
              title={t("reports.no_data.title")}
              hint={t("reports.no_data.hint")}
              reasons={buildFilterCtxReasons(ctx, t, routeNames.format)}
              recoveries={buildFilterCtxRecoveries({
                ctx,
                onClearRoutes: () => update({ routes: null }),
                onResetService: () => update({ service: "all" }),
                jumpToLatestData,
                t,
              })}
            />
          ))}
        {/* Headway quality is punctuality's evidence beside the on-time
            sort. Every sort shows each route's on-time rate, so the
            agency's targets follow the table under each; the panel renders
            nothing when no standards are configured. */}
        {view.sort === "on_time" && id != null && <HeadwayQualityPanel aid={id} ctx={ctx} showStatistics={showStatistics} />}
        {id != null && <PerformanceStandardPanel aid={id} ctx={ctx} />}
      </div>
    </div>
  );
}
