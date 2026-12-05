import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { reportHref, routesHref } from "../routes/destinations";
import { useTranslation } from "react-i18next";
import { REPORT_ROWS_MAX, useAgencies, useOverviewSummary, useReport } from "../api/hooks";
import { useJumpToLatestDataRange } from "../api/latestDataWindow";
import { scopeToQueryString, useScope } from "../api/scope";
import { useUrlState } from "../api/useUrlState";
import { useRouteNames } from "../api/useRouteNames";
import { useAgencyId } from "../api/useAgencyId";
import type { RankingRow, ReportResponse, TrendDay } from "../api/types";
import { ScopeBar } from "../components/scope/ScopeBar";
import { buildCsv, type CsvColumn } from "../components/analysis/csv";
import { ExportMenu } from "../components/ExportMenu";
import { deleteAnalysis, readAnalyses } from "../components/analysis/savedAnalyses";
import { PeriodChart } from "../components/analysis/PeriodChart";
import { AsyncSection } from "../components/AsyncSection";
import { EmptyState } from "../components/EmptyState";
import { buildFilterCtxRecoveries, buildFilterCtxReasons } from "../components/emptyStateRecoveries";
import { DefinitionMetaBlock } from "../components/DefinitionMetaBlock";
import { FILTER_SEPARATOR, fixedTenth, formatDate, formatDateRange, formatMinutes, formatNumber } from "../utils/format";
import { translationT as tt } from "../utils/filterValueLabels";
import { StatisticsToggle } from "../components/analysis/StatisticsToggle";
import { ReportTable } from "../components/ReportTable";
import { StatTile } from "../components/StatTile";
import { ReferenceChip } from "../components/analysis/ReferenceChip";
import { referenceJudgement } from "../components/overview/storySentence";
import { useShowStatistics } from "../api/statisticsPref";
import "../styles/focusedAnalysis.css";

const daysColumns: CsvColumn<TrendDay>[] = [
  { header: "date", value: (d) => d.date },
  { header: "mean_departure_delay_minutes", value: (d) => d.avg_min },
  { header: "observations", value: (d) => d.samples },
];

// One row per route. The service_type column holds the service filter the
// rows were computed under (blank without one), keeping the file's columns.
const rankingColumns: CsvColumn<RankingRow>[] = [
  { header: "route_code", value: (r) => r[0] },
  { header: "service_type", value: (r) => r[1] },
  { header: "mean_minutes", value: (r) => r[2] },
  { header: "median_minutes", value: (r) => r[3] },
  { header: "p90_minutes", value: (r) => r[4] },
  { header: "observations", value: (r) => r[5] },
];

/** The API's longest ranking, so the exported CSV is not cut at the default first page. */
const RANKING_OPTIONS = { limit: REPORT_ROWS_MAX };

/** Every route the Routes table ranks, slowest first: the page lists the
 *  first few and pools them all for the shares its headline figures state. */
const ROUTE_TABLE_OPTIONS = { sort: "avg", limit: REPORT_ROWS_MAX } as const;

/** How many routes the printable page lists. The period document keeps its
 *  own short list and chart, because it is printed and filed as it stands;
 *  the Routes table answers the question in full over the same scope. */
const SUMMARY_ROUTES = 10;

type RouteTableRows = Extract<ReportResponse, { report_type: "route_table" }>["rows"];

/** The on-time and over-5-minutes shares of every ranked route taken
 *  together: each route's on-time rate weighted by its observations, and its
 *  late count over the observations. Null without any observation. */
function pooledShares(rows: RouteTableRows): { onTimePct: number; late5Pct: number } | null {
  let samples = 0;
  let onTime = 0;
  let late5 = 0;
  for (const [, , onTimePct, , late5Count, n] of rows) {
    samples += n;
    onTime += Number(onTimePct) * n;
    late5 += late5Count;
  }
  return samples > 0 ? { onTimePct: onTime / samples, late5Pct: (late5 / samples) * 100 } : null;
}

/** The day whose mean rose furthest above its 7-day moving average: the
 *  spike a reader of the chart asks about. None when no day rose above it. */
function spikeDay(days: TrendDay[]): TrendDay | undefined {
  let best: TrendDay | undefined;
  let bestExcess = 0;
  for (const d of days) {
    if (d.avg_min_smoothed == null) continue;
    const excess = d.avg_min - d.avg_min_smoothed;
    if (excess > bestExcess) {
      best = d;
      bestExcess = excess;
    }
  }
  return best;
}

export function ReportsHomeTab() {
  const id = useAgencyId();
  const { t } = useTranslation("design");
  const { t: tc } = useTranslation();
  const [ctx, update] = useScope();
  const [showStatistics] = useShowStatistics();
  const jumpToLatestData = useJumpToLatestDataRange(id);
  const [doc] = useUrlState<string>("doc", "");
  const savedTab = doc === "saved";
  const navigate = useNavigate();
  const trend = useReport(id, savedTab ? null : "trend", ctx);
  const ranking = useReport(id, savedTab ? null : "ranking", ctx, RANKING_OPTIONS);
  const routeTable = useReport(id, savedTab ? null : "route_table", ctx, ROUTE_TABLE_OPTIONS);
  const overview = useOverviewSummary(savedTab ? null : id, ctx);
  const agencies = useAgencies();
  const names = useRouteNames(id);
  const [saved, setSaved] = useState(readAnalyses);
  const [notice, setNotice] = useState("");
  // Both queries pin their own report_type above, so these narrowings can
  // only fall through while the response for that type is still in flight.
  const trendPayload = trend.data?.report_type === "trend" ? trend.data.rows[0] : undefined;
  const days = (trendPayload?.days ?? []).filter((d) => Number.isFinite(d.avg_min) && d.samples > 0).sort((a, b) => a.date.localeCompare(b.date));
  const rows: RankingRow[] = ranking.data?.report_type === "ranking" ? ranking.data.rows : [];
  const rowsTotal = ranking.data?.rows_total ?? null;
  const truncated = rowsTotal != null && rowsTotal > rows.length;
  const tableData = routeTable.data?.report_type === "route_table" ? routeTable.data : undefined;
  const tableRows = tableData?.rows ?? [];
  const shownRows = tableRows.slice(0, SUMMARY_ROUTES);
  const routesTotal = tableData?.rows_total ?? tableRows.length;
  const headline = overview.data?.headline;
  const shares = pooledShares(tableRows);
  const firstDay = days[0]?.date;
  const lastDay = days.at(-1)?.date;
  const judgement = headline?.reference && headline.reference.reason === null ? referenceJudgement(headline.avg_min, headline.reference) : null;
  // A day-of-week or timetable filter leaves out whole days, so a first day
  // with data after `from` can be the filter rather than a gap; the page has
  // no calendar to tell the two apart, so it states coverage only without one.
  const daysUnfiltered = ctx.dow === "all" && ctx.service === "all";
  const partialCoverage = daysUnfiltered && firstDay != null && lastDay != null && (firstDay > ctx.from || lastDay < ctx.to);
  const spike = spikeDay(days);
  const coverageCsv = truncated ? [["rows_shown", String(rows.length), "rows_total", String(rowsTotal)]] : [];
  const queryString = scopeToQueryString(ctx);
  const chartWrapRef = useRef<HTMLDivElement>(null);
  // Shared by both the trend and ranking EmptyStates below -- same ctx, same
  // way out either way.
  const emptyReasons = buildFilterCtxReasons(ctx, t, names.format);
  const emptyRecoveries = buildFilterCtxRecoveries({
    ctx,
    onClearRoutes: () => update({ routes: null }),
    onResetService: () => update({ service: "all" }),
    jumpToLatestData,
    t,
  });
  return <div className="focus-page">
    {!savedTab && <div className="focus-header" style={{ justifyContent: "flex-end" }}>
      <ExportMenu
        svgContainerRef={chartWrapRef}
        pngFilenameBase={`trend-${id}`}
        csv={{
          filenameBase: `report-${id}-${ctx.from}-${ctx.to}`,
          rows: days,
          columns: daysColumns,
          ctx,
          extraRows: [[], ...coverageCsv, ...buildCsv(rows, rankingColumns)],
        }}
      />
    </div>}
    {notice && <p role="status">{notice}</p>}
    {savedTab ? <section><p className="focus-muted">{t("localOnly")}</p><p className="focus-muted">{t("savedKinds")}</p>
      {!saved.some((s) => s.agencyId === id) && (
        <EmptyState title={t("noSaved")} recoveries={[{ label: t("goToRoutes"), onClick: () => navigate(routesHref(String(id), `?${queryString}`)) }]} />
      )}
      <ul className="focus-saved">{saved.filter((s) => s.agencyId === id).map((s) => <li key={s.id}>
        <Link to={routesHref(String(id), `?${s.query}`)}>{s.title}</Link>
        <button aria-label={`${t("remove")}: ${s.title}`} onClick={() => { if (deleteAnalysis(s.id)) setSaved(readAnalyses()); else setNotice(t("saveFailed")); }}>{t("remove")}</button>
      </li>)}</ul>
    </section> : <>
      <ScopeBar applied={trend.data?.scope_applied} />
      <h2>{agencies.data?.find((a) => a.agency_id === id)?.agency_name}{FILTER_SEPARATOR}{formatDateRange(ctx.from, ctx.to)}</h2>
      {partialCoverage && <p className="focus-muted">{tc("reports.home.partial_period", { range: formatDateRange(firstDay, lastDay, { year: false }) })}</p>}
      {(shares || (headline != null && headline.samples > 0)) && <section className="reports-kpi">
        <div className="reports-kpi__tiles">
          <div className="reports-kpi__cell">
            <StatTile label={t("summaryAvg")} value={headline?.avg_min == null ? "—" : t("summaryAvgValue", { value: fixedTenth(headline.avg_min) })} />
            {headline?.reference?.reason === null && judgement && <ReferenceChip judgement={judgement}>{tc(`overview.reference.judgement_${judgement}`, { days: headline.reference.days })}</ReferenceChip>}
          </div>
          <div className="reports-kpi__cell"><StatTile label={t("summaryOnTime")} value={shares ? t("summaryPct", { value: fixedTenth(shares.onTimePct) }) : "—"} /></div>
          <div className="reports-kpi__cell"><StatTile label={t("summaryLate5")} value={shares ? t("summaryPct", { value: fixedTenth(shares.late5Pct) }) : "—"} /></div>
          <div className="reports-kpi__cell"><StatTile label={t("samples")} value={headline ? formatNumber(headline.samples) : "—"} /></div>
        </div>
        <p className="focus-muted">{tc(shares ? "reports.home.basis" : "reports.home.basis_none", { range: formatDateRange(ctx.from, ctx.to), count: tableRows.length, min: tableData?.reliable_min_samples ?? 0 })}</p>
      </section>}
      <section><h2>{t("trend")}</h2>
      <AsyncSection loading={trend.isPending} error={trend.error} onRetry={() => void trend.refetch()} data={trend.data} hasContent={() => days.length > 0} empty={<EmptyState title={t("empty")} reasons={emptyReasons} recoveries={emptyRecoveries} />}>
        {() => <><p className="focus-muted">{t("mean")}</p><div ref={chartWrapRef} className="focus-chart-scroll"><PeriodChart days={days} /></div>
          {spike && <p>
            {t("spike", { date: formatDate(spike.date, { weekday: true }), avg: formatMinutes(spike.avg_min), label: tt(t, "reports.daily.smoothed_label"), smoothed: formatMinutes(spike.avg_min_smoothed) })}
            {spike.top_offenders.length > 0 && <> {t("spikeRoutes", { routes: spike.top_offenders.map((o) => tt(t, "reports.daily.offender", { route: names.format(o.route_code), min: formatMinutes(o.avg_min) })).join(tt(t, "common.list_separator")) })}</>}
          </p>}
          <p className="focus-muted print-hide"><Link to={reportHref(String(id), "trend", `?${queryString}`)}>{t("trendOnTime")}</Link></p></>}
      </AsyncSection></section>
      <section><h2>{t("routesToCheck")}</h2>
      <AsyncSection loading={routeTable.isPending} error={routeTable.error} onRetry={() => void routeTable.refetch()} data={routeTable.data} hasContent={() => tableRows.length > 0} empty={<EmptyState title={t("empty")} reasons={emptyReasons} recoveries={emptyRecoveries} />}>
        {() => <><div className="print-hide"><StatisticsToggle /></div><div className="focus-table-wrap"><ReportTable
          reportType="route_table"
          rows={shownRows}
          minSamples={tableData?.reliable_min_samples}
          sortBy="avg"
          sortDirection="descending"
          earlyDepartureSec={tableData?.definition.early_departure_sec}
          showStatistics={showStatistics}
        /></div></>}
      </AsyncSection>
      {shownRows.length > 0 && <p className="focus-muted">
        {routesTotal > shownRows.length && <>{t("topRoutes", { shown: shownRows.length, total: formatNumber(routesTotal) })}{" "}</>}
        <Link className="print-hide" to={reportHref(String(id), "ranking", `?${queryString}`)}>{t("allRoutes")}</Link>
      </p>}
      {tableData?.reliable_min_samples != null && <p className="focus-muted">{t("routesFloor", { floor: tableData.reliable_min_samples })}</p>}
      </section>
      <p className="focus-muted">{t("reportNote")}</p>
      {trend.data && <DefinitionMetaBlock definition={trend.data.definition} />}
    </>}
  </div>;
}
