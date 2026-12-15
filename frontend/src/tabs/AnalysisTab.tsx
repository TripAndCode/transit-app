import { use, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  REPORT_ROWS_MAX,
  reportQueryString,
  useReport,
  useReports,
  type ReportOptions,
} from "../api/hooks";
import { apiUrl } from "../api/client";
import { useJumpToLatestDataRange } from "../api/latestDataWindow";
import { DataEndContext, defaultPeriod, scopeToQueryString, useScope, type Scope, type ServiceFilter } from "../api/scope";
import type { DefinitionMeta, ReportResponse, TrendPayload } from "../api/types";
import { ScopeBar } from "../components/scope/ScopeBar";
import { EmptyState } from "../components/EmptyState";
import { buildFilterCtxRecoveries, buildFilterCtxReasons } from "../components/emptyStateRecoveries";
import { ErrorBanner } from "../components/ErrorBanner";
import { InsightHint } from "../components/InsightHint";
import { SkeletonChart, SkeletonTable } from "../components/Skeleton";
import { DailyChart } from "../components/charts/DailyChart";
import { AnnotationNotePanel } from "../components/charts/AnnotationNotePanel";
import { useAnnotations } from "../api/annotations";
import { HourlyHeatmap } from "../components/charts/HourlyHeatmap";
import { HeatSurface } from "../components/charts/HeatSurface";
import { rangeDaysOf, trendAnswer, trendBasis } from "../components/charts/trendAnswer";
import { TrendFocusProvider } from "../components/charts/TrendFocusContext";
import { CompareBars } from "../components/charts/CompareBars";
import { ReportTable } from "../components/ReportTable";
import { hasStatisticsColumns } from "../components/reportTableSchemas";
import { FEW_DATA_MIN_SAMPLES } from "../components/fewData";
import { FILTER_SEPARATOR, formatDate, formatDateRange, formatNumber } from "../utils/format";
import { serviceValueLabel } from "../utils/filterValueLabels";
import { DefinitionMetaBlock } from "../components/DefinitionMetaBlock";
import { RouteForecastSection } from "../components/RouteForecastSection";
import { useRouteNames } from "../api/useRouteNames";
import { useAgencyId } from "../api/useAgencyId";
import { useCapabilityTier } from "../api/useCapabilityTier";
import { MOBILE_BREAKPOINT_QUERY, useMediaQuery } from "../hooks/useMediaQuery";
import { Segmented } from "../components/ui/Segmented";
import { reportDescriptionKey, reportLabel } from "../components/analysis/reportGroups";
import { WhyAnalyses } from "../components/analysis/WhyAnalyses";
import { WHOLE_DAY } from "../components/analysis/wholeDay";
import { TrendAnswerHeading } from "../components/analysis/TrendAnswerHeading";
import { CompareAnswerHeading, CompareBreakdown } from "../components/analysis/CompareAnswer";
import "./analysisTab.css";
import { useIsAdmin } from "../api/useIsAdmin";
import { CouncilSummaryBlock } from "../components/analysis/CouncilSummaryBlock";
import { StillWorking } from "../components/StillWorking";
import { DelayCertificateLookup } from "../components/analysis/DelayCertificateLookup";
import { certificateDayScope } from "../components/analysis/certificateDayScope";
import { COMPARE_REPORT, pickReport, WHY_REPORT } from "../routes/destinations";
import { LeftOutToggle, RowsShown } from "../components/analysis/RankingCoverage";
import { CsvLink } from "../components/analysis/CsvLink";
import { StatisticsToggle } from "../components/analysis/StatisticsToggle";
import { RouteDelayGroups } from "../components/analysis/RouteDelayGroups";
import { useShowStatistics } from "../api/statisticsPref";
import { ExportMenu } from "../components/ExportMenu";
import type { SnapshotSpec } from "../api/snapshots";

// The route lists these screens host, which leave retired route codes and
// zero-delay routes out unless asked (api/routers/reports.py's
// _ROUTE_LIST_TYPES). The Routes screen's own table is RouteTableScreen.
const ROUTE_LIST_TYPES = new Set(["compare_ranking", "route_delay"]);

/** The timetables the route delay list switches between. The bar's
 *  timetable select offers 土日祝 only to an agency whose calendar has that
 *  bucket, so the list carries its own switch; 土曜 or 日祝 set on the bar
 *  checks no chip. */ // i18n-ignore: query contract
const ROUTE_DELAY_SERVICES = ["all", "平日", "土日祝"] as const satisfies readonly ServiceFilter[]; // i18n-ignore: query contract

function TimetableChips({ service, onChange }: { service: ServiceFilter; onChange: (service: ServiceFilter) => void }) {
  const { t } = useTranslation();
  return (
    <div style={{ margin: "12px 0" }}>
      <Segmented
        aria-label={t("scope.control.service")}
        options={ROUTE_DELAY_SERVICES.map((value) => ({
          value,
          label: value === "all" ? t("filters.service.all") : serviceValueLabel(value, t),
        }))}
        value={ROUTE_DELAY_SERVICES.find((value) => value === service) ?? null}
        onChange={onChange}
      />
    </div>
  );
}

/** Whether a report has rows to export: the trend is a chart, and a dwell
 *  and running-time split this feed can't make has none. */
function hasCsv(data: ReportResponse): boolean {
  if (data.report_type === "trend") return false;
  if (data.report_type === "dwell_run") return !!data.rows[0]?.available;
  return true;
}

/** Which of the routes a route list leaves out by default it keeps. */
type KeptRoutes = Required<Pick<ReportOptions, "includeRetired" | "includeZeroDelay">>;

/** A route list's options: every route list can keep the routes it leaves
 *  out by default. The compare report is drawn re-ranked by one period's
 *  delay, so it always asks for the API's maximum length: the default length
 *  keeps only the widest gaps, which would drop a route that is slow in both
 *  periods. */
function rankingOptions(reportType: string | null | undefined, kept: KeptRoutes): ReportOptions | undefined {
  if (reportType == null || !ROUTE_LIST_TYPES.has(reportType)) return undefined;
  if (reportType === "compare_ranking") return { limit: REPORT_ROWS_MAX, ...kept };
  return { ...kept };
}

/** A screen's reports behind one segmented row: the row shows only
 *  `reportTypes`, and the open report is the one `pickReport` resolves from
 *  the `report` param. The open report's description is the row's subtitle. */
export function AnalysisTab({
  reportTypes,
  defaultReport,
}: {
  reportTypes: readonly string[];
  defaultReport?: string | null;
}) {
  const { t } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const reportType = pickReport(searchParams.get("report"), reportTypes, defaultReport);
  const id = useAgencyId();
  const list = useReports(id);
  function selectReport(type: string) {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      next.set("report", type);
      return next;
    });
  }
  // `route_forecast` is served by its own endpoint, so the reports list never
  // returns it -- it is appended here as list data rather than re-rendered as
  // a second, hand-copied button underneath the list.
  const listedTypes = [...(list.data ?? []).map((r) => r.report_type), "route_forecast"].filter((type) =>
    reportTypes.includes(type),
  );
  const description = reportType ? t(reportDescriptionKey(reportType), { defaultValue: "" }) : "";
  // A phone gives each of four cells too little width for a report name even
  // on two lines, so the row folds into two columns there.
  const isPhone = useMediaQuery(MOBILE_BREAKPOINT_QUERY);
  return (
    <ReportScreen
      reportType={reportType}
      switcher={
        <div className="analysis-report-list" style={{ marginBottom: 16 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <div style={{ flex: 1, minWidth: 0 }}>
              {list.data && listedTypes.length > 0 && (
                <Segmented
                  aria-label={t("reports.list_title")}
                  options={listedTypes.map((type) => ({ value: type, label: reportLabel(t, type) }))}
                  value={reportType ?? null}
                  onChange={selectReport}
                  columns={isPhone ? Math.min(2, listedTypes.length) : undefined}
                />
              )}
            </div>
            <InsightHint
              title={t("reports.hint.title")}
              body={
                <>
                  <strong>{t("reports.hint.ranking_strong")}</strong>{t("reports.hint.ranking_body")}
                  <br /><br />
                  <strong>{t("reports.hint.trend_strong")}</strong>{t("reports.hint.trend_body")}
                  <br /><br />
                  <strong>{t("reports.hint.heatmap_strong")}</strong>{t("reports.hint.heatmap_body")}
                  <br /><br />
                  <strong>{t("reports.hint.route_delay_strong")}</strong>{t("reports.hint.route_delay_body")}
                  <br /><br />
                  {t("reports.hint.csv")}
                </>
              }
            />
          </div>
          {description && (
            <p style={{ margin: "8px 0 0", color: "var(--text-secondary)", fontSize: "var(--text-sm)" }}>{description}</p>
          )}
          {list.error && <ErrorBanner error={list.error} onRetry={() => list.refetch()} />}
          {list.isLoading && <SkeletonTable rows={1} rowHeight={40} />}
          {list.data && list.data.length === 0 && (
            <EmptyState title={t("reports.empty.title")} hint={t("reports.empty.hint")} />
          )}
        </div>
      }
    />
  );
}

/** A screen with one report: the report fills the page, with no list beside
 *  it, whatever `report` the URL carries. */
export function SingleReportScreen({ reportType }: { reportType: string }) {
  return <ReportScreen reportType={reportType} />;
}

/** The open report with its scope bar, and `switcher` (the report row)
 *  above it when the screen has several. */
function ReportScreen({ reportType, switcher }: { reportType: string | null; switcher?: ReactNode }) {
  const { t } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const id = useAgencyId();
  const tier = useCapabilityTier(id);
  const routeNames = useRouteNames(id);
  const [scope, update] = useScope();
  // A screen that sets a condition itself queries with it fixed, and its scope
  // bar shows the condition as fixed with the reason instead of offering it.
  const fixed =
    reportType === WHY_REPORT
      ? { scope: WHOLE_DAY, locked: { keys: ["time"] as const, reason: t("reports.why.time_locked") } }
      : reportType === COMPARE_REPORT
        ? { scope: { dow: "all" } as const, locked: { keys: ["days"] as const, reason: t("compare.days_locked") } }
        : undefined;
  const ctx = fixed ? { ...scope, ...fixed.scope } : scope;
  const [showStatistics] = useShowStatistics();
  const jumpToLatestData = useJumpToLatestDataRange(id);
  function setFlag(param: string, on: boolean) {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      if (on) next.set(param, "1");
      else next.delete(param);
      return next;
    });
  }
  const kept: KeptRoutes = {
    includeRetired: searchParams.get("retired") === "1",
    includeZeroDelay: searchParams.get("zero_delay") === "1",
  };
  // The certificate and route_forecast each own their section and its
  // queries, and pick their own day or route there, so the scope bar,
  // which nothing on them reads, is left off.
  const isCertificate = reportType === "delay_certificate";
  const ownsScope = isCertificate || reportType === "route_forecast";
  const detail = useReport(
    id,
    reportType && reportType !== "route_forecast" && !isCertificate ? reportType : null,
    ctx,
    rankingOptions(reportType, kept),
  );
  const [rawRowsOpen, setRawRowsOpen] = useState(false);
  const isAdmin = useIsAdmin();
  // The period the shown figures cover: a scope change keeps the last
  // response on screen until the next one lands.
  const shownRange = detail.data?.ctx ?? ctx;
  const answer =
    detail.data?.report_type === "trend"
      ? trendAnswer(detail.data.rows[0], rangeDaysOf(shownRange.from, shownRange.to))
      : null;
  // What a snapshot of the council report stores: the one query its Export
  // menu and its print both send, which only an admin's screen has.
  const councilSnapshot: SnapshotSpec | null =
    isAdmin && id != null && detail.data?.report_type === "council_summary"
      ? { screen: "council_report", agencyId: id, query: reportQueryString(ctx, rankingOptions(detail.data.report_type, kept)) }
      : null;
  // The bar reads a report's map only once that report has answered; while
  // the previous report stays on screen as placeholder data, the bar keeps
  // what it last held. A report that failed says nothing about its
  // conditions, so the bar shows them all.
  const scopeApplied =
    detail.data?.report_type === reportType ? detail.data.scope_applied : detail.error ? {} : undefined;

  function reportHref(type: string): string {
    return apiUrl(`/api/${id}/reports/${type}?${reportQueryString(ctx, rankingOptions(type, kept))}`);
  }

  return (
    <div className="analysis-tab" style={{ display: "flex", flexDirection: "column", height: "100%" }}>
      {!ownsScope && (
        <ScopeBar
          applied={scopeApplied}
          screen={fixed}
        />
      )}
      <div className="analysis-body" style={{ flex: 1, minHeight: 0 }}>
      {switcher}

      <div style={{ minWidth: 0 }}>
        {!reportType && (
          <EmptyState title={t("reports.select_prompt")} />
        )}
        {reportType === "route_forecast" && id != null && (
          <div>
            <h2 style={{ margin: "0 0 16px" }}>{reportLabel(t, "route_forecast")}</h2>
            <RouteForecastSection aid={id} />
          </div>
        )}
        {isCertificate && id != null && (
          <CertificateSection key={id} aid={id} />
        )}
        {reportType && reportType !== "route_forecast" && !isCertificate && detail.error && (
          <ErrorBanner error={detail.error} onRetry={() => detail.refetch()} />
        )}
        {reportType && reportType !== "route_forecast" && !isCertificate && detail.isFetching && (
          <>
            <SkeletonChart height={360} />
            <StillWorking scope={ctx} update={update} />
          </>
        )}
        {reportType !== "route_forecast" && !isCertificate && detail.data && (
          <div>
            <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
              {answer ? (
                <TrendAnswerHeading answer={answer} />
              ) : detail.data.report_type === "compare_ranking" && detail.data.compare_summary ? (
                <CompareAnswerHeading summary={detail.data.compare_summary} />
              ) : (
                <h2 style={{ margin: 0 }}>{reportLabel(t, detail.data.report_type)}</h2>
              )}
              {hasCsv(detail.data) && <CsvLink href={`${reportHref(detail.data.report_type)}&format=csv`} />}
              {/* Every reader gets the council report's Excel and PowerPoint
                  files here. It prints from its own button, which for an
                  admin takes a snapshot first, so the menu has no print item;
                  an admin's snapshot item here takes one without printing. */}
              {detail.data.report_type === "council_summary" && (
                <ExportMenu
                  csv={null}
                  showPrint={false}
                  snapshot={councilSnapshot}
                  officeHref={reportHref(detail.data.report_type)}
                />
              )}
            </div>
            {detail.data.report_type !== "trend" && <ReportMeta data={detail.data} />}
            {detail.data.retired_rows != null && detail.data.retired_rows > 0 && (
              <LeftOutToggle
                reason="retired"
                checked={kept.includeRetired}
                count={detail.data.retired_rows}
                onChange={(on) => setFlag("retired", on)}
              />
            )}
            {detail.data.zero_delay_rows != null && detail.data.zero_delay_rows > 0 && (
              <LeftOutToggle
                reason="zero_delay"
                checked={kept.includeZeroDelay}
                count={detail.data.zero_delay_rows}
                onChange={(on) => setFlag("zero_delay", on)}
              />
            )}
            {detail.data.report_type === "route_delay" && (
              <TimetableChips service={ctx.service} onChange={(service) => update({ service })} />
            )}
            {detail.data.report_type === "trend" ? (
              <TrendBlock
                data={detail.data.rows}
                ctx={ctx}
                range={shownRange}
                definition={detail.data.definition}
              />
            ) : detail.data.report_type === "dwell_run" ? (
              id != null && <WhyAnalyses aid={id} payload={detail.data.rows[0]} showStatistics={showStatistics} />
            ) : detail.data.report_type === "council_summary" && detail.data.rows.length > 0 ? (
              // Figures held over from another scope while this one loads
              // are not what the screen's query names, so their print
              // carries no snapshot.
              <CouncilSummaryBlock
                report={detail.data}
                snapshot={detail.isPlaceholderData ? null : councilSnapshot}
                tier={tier}
                routeGrades={
                  id != null && detail.data.ctx
                    ? { agencyId: id, from: detail.data.ctx.from, to: detail.data.ctx.to, routes: detail.data.ctx.routes ?? [] }
                    : null
                }
              />
            ) : detail.data.report_type === "compare_ranking" && detail.data.rows.length > 0 ? (
              <>
                {detail.data.compare_summary && <CompareBreakdown summary={detail.data.compare_summary} rows={detail.data.rows} />}
                <CompareBars rows={detail.data.rows} resetKey={`${id ?? "none"}:${scopeToQueryString(ctx)}`} />
                {/* Already the API's longest list, so there is no "show all". */}
                {detail.data.rows_total != null && detail.data.rows_total > detail.data.rows.length && (
                  <RowsShown shown={detail.data.rows.length} total={detail.data.rows_total} />
                )}
              </>
            ) : detail.data.rows.length > 0 ? (
              <>
                {hasStatisticsColumns(detail.data.report_type) && <StatisticsToggle />}
                {/* The route delay list names no floor of its own, so the
                    ranking floor marks a thin route. */}
                {detail.data.report_type === "route_delay" ? (
                  // Keyed by scope so a timetable chip or a new period
                  // folds the list back to its slowest band.
                  <RouteDelayGroups
                    key={`${id ?? "none"}:${scopeToQueryString(ctx)}`}
                    rows={detail.data.rows}
                    minSamples={detail.data.reliable_min_samples ?? FEW_DATA_MIN_SAMPLES}
                    showStatistics={showStatistics}
                  />
                ) : (
                  <ReportTable
                    reportType={detail.data.report_type}
                    rows={detail.data.rows}
                    minSamples={detail.data.reliable_min_samples ?? FEW_DATA_MIN_SAMPLES}
                    showStatistics={showStatistics}
                  />
                )}
              </>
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
            )}
            {/* The API's raw rows help someone checking the pipeline, not
                someone reading the report. */}
            {isAdmin && detail.data.report_type !== "trend" && detail.data.rows.length > 0 && (
              <details
                style={{ marginTop: 16, color: "var(--text-tertiary)" }}
                onToggle={(e) => setRawRowsOpen(e.currentTarget.open)}
              >
                <summary style={{ cursor: "pointer", fontSize: 12 }}>
                  {t("reports.raw_rows", { count: detail.data.rows.length })}
                </summary>
                {rawRowsOpen && (
                  <pre
                    style={{
                      background: "var(--bg-surface)",
                      border: "1px solid var(--border-soft)",
                      borderRadius: "var(--radius)",
                      padding: 12,
                      marginTop: 8,
                      whiteSpace: "pre-wrap",
                      fontFamily: "var(--font-mono)",
                      fontSize: 12,
                      lineHeight: 1.6,
                      maxWidth: 920,
                    }}
                  >
                    {detail.data.text}
                  </pre>
                )}
              </details>
            )}
          </div>
        )}
      </div>
      </div>
    </div>
  );
}

/** A passenger starts from the lookup, which reads the delay at the stop
 *  they boarded. Staff can open every route's late departures for the same
 *  day, picked by each trip's delay at its first recorded stop, fetched only
 *  once they open the list, so it never holds the lookup back. The open
 *  state lives here, so leaving the certificate drops it and a return starts
 *  folded. */
function CertificateSection({ aid }: { aid: number }) {
  const { t } = useTranslation();
  const [showStatistics] = useShowStatistics();
  const latestDay = defaultPeriod(use(DataEndContext)).to;
  const [pickedDate, setPickedDate] = useState<string | null>(null);
  const date = pickedDate ?? latestDay;
  const [staffOpen, setStaffOpen] = useState(false);
  const day = certificateDayScope(date);
  const all = useReport(aid, staffOpen ? "delay_certificate" : null, day);
  const data = all.data?.report_type === "delay_certificate" ? all.data : undefined;
  // The server writes the count first and its footnotes, the method version
  // among them, on the lines after it.
  const [summary, ...footnotes] = (data?.text ?? "").split("\n");
  return (
    <div>
      <h2 style={{ margin: 0 }}>{reportLabel(t, "delay_certificate")}</h2>
      <DelayCertificateLookup aid={aid} date={date} latestDay={latestDay} onDateChange={setPickedDate} />
      <details className="cert-staff" onToggle={(e) => setStaffOpen(e.currentTarget.open)}>
        <summary>{t("reports.certificate.late_list")}</summary>
        <p className="cert-staff__basis">{t("reports.certificate.late_list_basis")}</p>
        {staffOpen && all.error && <ErrorBanner error={all.error} onRetry={() => all.refetch()} />}
        {staffOpen && all.isFetching && (
          <>
            {!data && <SkeletonTable rows={6} rowHeight={36} />}
            <StillWorking />
          </>
        )}
        {staffOpen && data && (
          <>
            <p className="cert-staff__summary">
              {/* The day the rows on screen are for, which a changed day's
                  list keeps showing until its own rows arrive. */}
              {t("reports.certificate.late_list_scope", { date: formatDate(data.ctx?.from ?? date, { weekday: true }) })}
              {FILTER_SEPARATOR}
              {summary}
            </p>
            {footnotes.map((line, i) => (
              <p key={i} className="report-footnote">
                {line}
              </p>
            ))}
            <CsvLink href={apiUrl(`/api/${aid}/reports/delay_certificate?${reportQueryString(day)}&format=csv`)} />
            {data.rows.length > 0 && <ReportTable reportType={data.report_type} rows={data.rows} showStatistics={showStatistics} />}
          </>
        )}
      </details>
    </div>
  );
}

/** The period a report covers and the definitions it was computed under. */
function ReportMeta({ data }: { data: ReportResponse }) {
  const { t } = useTranslation();
  return (
    <>
      {data.ctx && (
        <div style={{ color: "var(--text-tertiary)", fontSize: 13, margin: "8px 0 4px" }}>
          {t("reports.range_suffix", { range: formatDateRange(data.ctx.from, data.ctx.to) })}
        </div>
      )}
      {data.definition && <DefinitionMetaBlock definition={data.definition} />}
    </>
  );
}

/** The trend's period, how much data its charts rest on, and the definitions
 *  they were computed under, kept under the charts they describe. */
function TrendBasisNote({
  hourly,
  range,
  definition,
}: {
  hourly: TrendPayload["hourly"];
  range: { from: string; to: string };
  definition: DefinitionMeta | undefined;
}) {
  const { t } = useTranslation();
  const basis = trendBasis(hourly);
  const rangeText = formatDateRange(range.from, range.to);
  return (
    <div className="trend-basis" data-testid="trend-basis">
      <p className="trend-basis__note">
        {basis.samples > 0
          ? t("reports.trend.basis_note", { count: basis.days, samples: formatNumber(basis.samples), range: rangeText })
          : t("reports.range_suffix", { range: rangeText })}
      </p>
      {definition && <DefinitionMetaBlock definition={definition} />}
    </div>
  );
}

function TrendBlock({
  data,
  ctx,
  range,
  definition,
}: {
  data: TrendPayload[];
  ctx: Scope;
  range: { from: string; to: string };
  definition: DefinitionMeta | undefined;
}) {
  const { t } = useTranslation();
  const agencyId = useAgencyId();
  const routeNames = useRouteNames(agencyId);
  const isAdmin = useIsAdmin();
  // A route's notes are read only when the chart is that one route's.
  const route = ctx.routes.length === 1 ? ctx.routes[0] : null;
  const annotations = useAnnotations(agencyId, ctx.from, ctx.to, route);
  const [picked, setPicked] = useState<string | null>(null);
  const payload: TrendPayload = data[0] ?? {
    days: [],
    hourly: [],
    dow_band: { grid: [], worst: null },
  };
  const rangeDays = rangeDaysOf(range.from, range.to);
  const basisNote = <TrendBasisNote hourly={payload.hourly} range={range} definition={definition} />;
  // One provider over all three charts: hovering a mark in any of them dims
  // the marks in the others that don't share its day or weekday.
  return (
    <TrendFocusProvider>
      <div>
        {/* Over one day the weekday bands and the daily line each hold a
            single point; the hourly heatmap still reads. */}
        {rangeDays < 2 ? (
          <>
            <p className="trend-single-day">{t("reports.trend.single_day")}</p>
            {basisNote}
          </>
        ) : (
          <>
            <HeatSurface hourly={payload.hourly} grid={payload.dow_band.grid} />
            {basisNote}
            <DailyChart
              days={payload.days}
              annotations={annotations.data}
              onPickDay={isAdmin ? setPicked : undefined}
              pickedDay={isAdmin ? picked : null}
              routeName={routeNames.format}
            />
            {(annotations.error || (annotations.data?.failed_kinds.length ?? 0) > 0) && (
              <p className="chart-annotation-note" data-testid="annotations-unavailable">
                {annotations.error
                  ? t("annotations.unavailable")
                  : t("annotations.partly_unavailable", {
                      kinds: annotations.data!.failed_kinds.map((k) => t(`annotations.kind.${k}`)).join(t("common.list_separator")),
                    })}
              </p>
            )}
            {isAdmin && picked && agencyId != null && (
              <AnnotationNotePanel
                key={picked}
                agencyId={agencyId}
                date={picked}
                route={route}
                annotations={annotations.data?.annotations ?? []}
                notesUnavailable={
                  // A placeholder is the previous scope's answer: its notes are not this chart's.
                  !!annotations.error ||
                  !annotations.data ||
                  annotations.isPlaceholderData ||
                  annotations.data.failed_kinds.includes("note")
                }
                onClose={() => setPicked(null)}
              />
            )}
          </>
        )}
        <HourlyHeatmap cells={payload.hourly} />
      </div>
    </TrendFocusProvider>
  );
}
