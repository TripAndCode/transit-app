import { useId, useState, type KeyboardEvent, type ReactNode } from "react";
import { useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { ApiError, apiUrl } from "../api/client";
import { classifyError } from "../api/errorClass";
import { JST_TZ, parseScope, toJstISO, type Scope } from "../api/scope";
import { useSnapshot, useSnapshotToday, type Snapshot, type SnapshotToday } from "../api/snapshots";
import type { DefinitionMeta, HeadwayQualityResponse, PerformanceStandardsResponse, ReportResponse } from "../api/types";
import type { TierState } from "../api/useCapabilityTier";
import { useStopNames } from "../api/usePlaceLabels";
import { buildRouteNames, type RouteNames } from "../api/useRouteNames";
import { DefinitionMetaBlock, OnTimeDefinition } from "../components/DefinitionMetaBlock";
import { methodSentence, onTimeSentence, valueBasisSentence } from "../components/definitionSentences";
import METHODOLOGY from "../components/methodology.json";
import { HeadwayQualityView } from "../components/HeadwayQualityPanel";
import { PerformanceStandardView } from "../components/PerformanceStandardPanel";
import { EmptyState } from "../components/EmptyState";
import { ExportMenu } from "../components/ExportMenu";
import { ErrorBanner } from "../components/ErrorBanner";
import { LanguageToggle } from "../components/LanguageToggle";
import { RouteLabel } from "../components/RouteLabel";
import { ReportTable } from "../components/ReportTable";
import { SkeletonTable } from "../components/Skeleton";
import { CouncilSummaryBlock } from "../components/analysis/CouncilSummaryBlock";
import { reportLabel } from "../components/analysis/reportGroups";
import { isScopeConditionOff, scopeTokens } from "../components/scope/scopePhrases";
import { PageHeader } from "../components/ui/PageHeader";
import type { CouncilTile } from "../components/analysis/councilTiles";
import {
  compareCouncilTiles,
  compareCouncilCorridors,
  compareRouteTables,
  differenceCount,
  sameOnTimeWindow,
  type CouncilMark,
  type CouncilCorridorComparison,
  type RowMark,
} from "../components/snapshotCompare";
import { contentLocale } from "../i18n/contentLocale";
import { useDocumentLocale } from "../i18n/useDocumentLocale";
import { routeTableSortDirection, type RouteTableView } from "../routes/destinations";
import { formatNumber } from "../utils/format";
import { RoutePageSnapshot } from "./RoutePageSnapshot";
import "./SnapshotPage.css";

const JST_CLOCK = new Intl.DateTimeFormat("en-GB", { timeZone: JST_TZ, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

/** "YYYY-MM-DD HH:mm" on the JST clock, whatever the reader's own zone. */
function jstStamp(iso: string): string {
  const at = new Date(iso);
  return `${toJstISO(at)} ${JST_CLOCK.format(at)}`;
}

/** The scope the snapshot's figures were computed under, from its stored
 *  params, which name the dates it resolved to. */
function storedScope(params: Record<string, unknown>, report: ReportResponse | undefined): Scope {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value == null) continue;
    query.set(key, Array.isArray(value) ? value.join(",") : String(value));
  }
  const dates = report?.ctx ?? { from: String(params.from ?? ""), to: String(params.to ?? "") };
  return parseScope(query, { from: dates.from, to: dates.to });
}

type RouteTableReport = Extract<ReportResponse, { report_type: "route_table" }>;
type CouncilReport = Extract<ReportResponse, { report_type: "council_summary" }>;

/** The stored report against today's for the same query: the Routes table's
 *  rows with their marks and whether a row limit left routes out, or the
 *  council report's marked tiles, and how many differences either holds. */
type Comparison =
  | {
      report_type: "route_table";
      today: RouteTableReport;
      rows: RouteTableReport["rows"];
      marks: RowMark[];
      capped: boolean;
      count: number;
    }
  | { report_type: "council_summary"; today: CouncilReport; marks: Map<CouncilTile, CouncilMark>; corridors: CouncilCorridorComparison; count: number };

function compareWithToday(report: ReportResponse | undefined, today: ReportResponse | null | undefined, t: TFunction): Comparison | null {
  if (report?.report_type === "route_table" && today?.report_type === "route_table") {
    const { rows, marks, capped } = compareRouteTables(report, today);
    return { report_type: "route_table", today, rows, marks, capped, count: differenceCount(marks) };
  }
  if (report?.report_type === "council_summary" && today?.report_type === "council_summary") {
    const marks = compareCouncilTiles(report, today);
    const corridors = compareCouncilCorridors(report.corridors, today.corridors, t);
    return { report_type: "council_summary", today, marks, corridors, count: marks.size + corridors.count };
  }
  return null;
}

/** A frozen snapshot, which anyone holding its link may read: the figures a
 *  screen showed when an admin took it, drawn by the screen's own components
 *  from the stored responses alone. It sits outside the app shell, so a
 *  reader with no account sees it. It asks the API for the snapshot, and for
 *  today's figures only once the reader turns the comparison on; the stored
 *  figures stay as they were, today's shown beside them. */
export function SnapshotPage() {
  const { snapshotId = "" } = useParams();
  const { t } = useTranslation();
  const snapshot = useSnapshot(snapshotId);
  useDocumentLocale([t("snapshot.page_title"), snapshot.data?.agency_name]);
  const missing = snapshot.error instanceof ApiError && snapshot.error.status === 404;
  return (
    <div className="snapshot-page">
      <header className="snapshot-page__header">
        <span>{t("header.app_title")}</span>
        <LanguageToggle />
      </header>
      <main className="snapshot-page__main">
        {snapshot.isPending && <SkeletonTable rows={8} rowHeight={36} />}
        {missing && <EmptyState title={t("snapshot.not_found.title")} hint={t("snapshot.not_found.hint")} />}
        {snapshot.error && !missing && <ErrorBanner error={snapshot.error} onRetry={() => void snapshot.refetch()} />}
        {snapshot.data && <SnapshotBody snapshot={snapshot.data} />}
      </main>
    </div>
  );
}

function SnapshotBody({ snapshot }: { snapshot: Snapshot }) {
  const { t, i18n } = useTranslation();
  const locale = contentLocale(i18n);
  const reports = snapshot.payloads.report ?? {};
  const pages = snapshot.payloads.route_page ?? {};
  // Both languages are stored; one missing would still leave the figures.
  const report = reports[locale] ?? reports.ja ?? reports.en;
  const routePage = snapshot.screen === "route_page" ? (pages[locale] ?? pages.ja ?? pages.en) : undefined;
  const routeLists = snapshot.payloads.route_lists;
  const pageRoute = routePage ? (storedRoute(snapshot.params) ?? routePage.shape.route) : null;
  const credit = snapshot.payloads.credit?.[locale] ?? null;
  const names = buildRouteNames(snapshot.payloads.routes ?? [], t, { agencyName: snapshot.agency_name });
  const comparable = report?.report_type === "route_table" || report?.report_type === "council_summary";
  const [view, setView] = useState<SnapshotView>("snapshot");
  const comparing = comparable && view === "compare";
  const today = useSnapshotToday(snapshot.snapshot_id, comparing);
  const comparison = comparing ? compareWithToday(report, today.data?.report, t) : null;
  // The read carries the tier, since a signed-out reader can't reach the
  // agency catalogue.
  const tier: TierState = snapshot.capability_tier;
  const definition = routePage ? routeLists?.on_time.definition : report?.definition;
  const status = comparing && report && (
    <TodayStatus
      report={report}
      today={today.data}
      loading={today.isLoading}
      error={today.error}
      onRetry={() => void today.refetch()}
      comparison={comparison}
    />
  );
  const screen =
    routePage && routeLists && pageRoute != null ? (
      <RoutePageSnapshot
        page={routePage}
        lists={routeLists}
        agencyName={snapshot.agency_name}
        route={pageRoute}
        from={String(snapshot.params.from ?? "")}
        to={String(snapshot.params.to ?? "")}
        timeBand={String(snapshot.params.time_band ?? "all")}
        names={names}
        tier={tier}
      />
    ) : report?.report_type === "route_table" ? (
      <RouteTableSnapshot
        report={report}
        names={names}
        tier={tier}
        headway={snapshot.payloads.headway}
        standards={snapshot.payloads.standards?.[locale] ?? snapshot.payloads.standards?.ja ?? snapshot.payloads.standards?.en}
        comparing={comparing}
        comparison={comparison?.report_type === "route_table" ? comparison : undefined}
        status={status}
      />
    ) : report?.report_type === "council_summary" ? (
      <CouncilSnapshot
        report={report}
        comparing={comparing}
        comparison={comparison?.report_type === "council_summary" ? comparison : undefined}
        tier={tier}
        status={status}
      />
    ) : (
      <EmptyState title={t("snapshot.unsupported")} />
    );
  return (
    <>
      <PageHeader
        title={snapshot.title ?? (pageRoute != null ? <RouteLabel code={pageRoute} names={names} /> : screenTitle(snapshot.screen, t))}
        subtitle={t("snapshot.subtitle")}
        actions={
          // The council's files are written from the frozen payload and carry its id.
          <ExportMenu
            csv={null}
            showPrint={false}
            officeHref={
              snapshot.screen === "council_report" ? apiUrl(`/api/snapshots/${encodeURIComponent(snapshot.snapshot_id)}/export`) : undefined
            }
          />
        }
      />
      {snapshot.note && <p className="snapshot-page__note">{snapshot.note}</p>}
      <ConditionsPanel snapshot={snapshot} report={report} names={names} definition={definition} tier={tier} />
      {comparable ? (
        <SnapshotTabs view={view} onView={setView}>
          {screen}
        </SnapshotTabs>
      ) : (
        screen
      )}
      {credit && (
        <section className="snapshot-page__credit">
          <h2>{t("credits.title")}</h2>
          <p>{credit}</p>
        </section>
      )}
    </>
  );
}

type SnapshotView = "snapshot" | "compare";
const VIEWS: readonly SnapshotView[] = ["snapshot", "compare"];

/** The stored figures, or the same figures beside today's: two tabs the
 *  arrow keys move between and Enter or Space select, so moving focus asks
 *  the API for nothing. */
function SnapshotTabs({ view, onView, children }: { view: SnapshotView; onView: (view: SnapshotView) => void; children: ReactNode }) {
  const { t } = useTranslation();
  const id = useId();
  const [focused, setFocused] = useState<SnapshotView>(view);
  const label = (v: SnapshotView) => t(v === "snapshot" ? "snapshot.page_title" : "snapshot.compare.toggle");
  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>, at: SnapshotView) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const step = e.key === "ArrowRight" ? 1 : -1;
    const next = VIEWS[(VIEWS.indexOf(at) + step + VIEWS.length) % VIEWS.length];
    setFocused(next);
    document.getElementById(`${id}-tab-${next}`)?.focus();
  };
  return (
    <>
      <div className="snapshot-tabs" role="tablist" aria-label={t("snapshot.tabs_label")}>
        {VIEWS.map((v) => (
          <button
            key={v}
            id={`${id}-tab-${v}`}
            type="button"
            role="tab"
            className="snapshot-tabs__tab"
            aria-selected={view === v}
            aria-controls={`${id}-panel-${v}`}
            tabIndex={v === focused ? 0 : -1}
            onFocus={() => setFocused(v)}
            onKeyDown={(e) => onKeyDown(e, v)}
            onClick={() => {
              setFocused(v);
              onView(v);
            }}
          >
            {label(v)}
          </button>
        ))}
      </div>
      {VIEWS.map((v) => (
        <div key={v} id={`${id}-panel-${v}`} role="tabpanel" aria-labelledby={`${id}-tab-${v}`} hidden={v !== view} className="snapshot-tabs__panel">
          {v === view && children}
        </div>
      ))}
    </>
  );
}

/** The one route a route page's stored scope names. */
function storedRoute(params: Record<string, unknown>): string | null {
  const routes = params.routes;
  return Array.isArray(routes) && routes.length === 1 ? String(routes[0]) : null;
}

/** When, by which method and under which conditions the figures were
 *  computed, ahead of the figures themselves: every condition the screen was
 *  asked for, since a snapshot records what was asked, with one its data did
 *  not use struck through. A route page's panels each honour their own part
 *  of the scope, so its conditions strike nothing through. */
function ConditionsPanel({
  snapshot,
  report,
  names,
  definition,
  tier,
}: {
  snapshot: Snapshot;
  report: ReportResponse | undefined;
  names: RouteNames;
  definition: DefinitionMeta | undefined;
  tier: TierState;
}) {
  const { t, i18n } = useTranslation();
  const scope = storedScope(snapshot.params, report);
  const { stopName } = useStopNames(snapshot.agency_id, scope.stop != null);
  const tokens = scopeTokens(scope, {
    t,
    stopName,
    agencyName: snapshot.agency_name,
    routeLabel: names.format,
    routeGroup: (code) => names.data.get(code),
  });
  const basis = [
    definition && methodSentence(definition, t),
    definition && onTimeSentence(definition, t),
    definition && valueBasisSentence(definition, t),
    ...(report?.report_type === "route_table" ? routeTableBasis(report, snapshot.params, t) : []),
  ].filter((sentence): sentence is string => sentence != null);
  return (
    <section className="snapshot-conditions" aria-label={t("snapshot.conditions_label")}>
      <p className="snapshot-conditions__stamp">
        <span className="snapshot-conditions__chip">{t("snapshot.page_title")}</span>
        <strong>{t("snapshot.stamp", { created: jstStamp(snapshot.created_at), method: snapshot.method_version })}</strong>
      </p>
      <p className="snapshot-conditions__frozen">{t("snapshot.frozen_note")}</p>
      <dl className="snapshot-conditions__scope" data-testid="snapshot-scope">
        {tokens.map((tok) => (
          <div key={tok.key}>
            <dt>{tok.key === "agency" ? t("snapshot.scope_agency") : t(`scope.bar.${tok.key}`)}</dt>
            <dd>{isScopeConditionOff(tok, scope, report?.scope_applied) ? <s title={t("scope.unapplied")}>{tok.label}</s> : tok.label}</dd>
          </div>
        ))}
      </dl>
      {basis.length > 0 && (
        <p className="snapshot-conditions__basis" data-testid="snapshot-basis">
          {basis.join(t("definitionMeta.sentence_separator"))}
        </p>
      )}
      <a className="snapshot-conditions__method" href={METHODOLOGY[contentLocale(i18n)]} target="_blank" rel="noreferrer">
        {t("legal.methodology")}
      </a>
      {definition && <DefinitionMetaBlock definition={definition} tiers={new Map([[snapshot.agency_id, tier]])} />}
    </section>
  );
}

/** Which routes the stored table ranks: whether routes under the sample floor
 *  were let in, and the routes the request left out or kept. */
function routeTableBasis(report: RouteTableReport, params: Record<string, unknown>, t: TFunction): string[] {
  const sentences: string[] = [];
  if (report.reliable_min_samples != null) {
    const floor = formatNumber(report.reliable_min_samples);
    sentences.push(params.include_sparse === true ? t("snapshot.route_table.sparse_included", { floor }) : t("routeTable.floor", { floor }));
  }
  const counts = { retired: report.retired_rows, zero_delay: report.zero_delay_rows };
  for (const reason of ["retired", "zero_delay"] as const) {
    const count = counts[reason];
    if (count == null || count <= 0) continue;
    const kept = params[`include_${reason}`] === true;
    sentences.push(t(`snapshot.route_table.${kept ? "kept" : "left_out"}_${reason}`, { count }));
  }
  return sentences;
}

/** What the comparison with today rests on: each side's method, build and
 *  on-time definition, a plain word where the method or the on-time window
 *  differs, and how many figures moved; or why there are no figures today. */
function TodayStatus({
  report,
  today,
  loading,
  error,
  onRetry,
  comparison,
}: {
  report: ReportResponse;
  today: SnapshotToday | undefined;
  loading: boolean;
  error: Error | null;
  onRetry: () => void;
  comparison: Comparison | null;
}) {
  const { t } = useTranslation();
  if (loading) return <p className="snapshot-compare__note">{t("snapshot.compare.loading")}</p>;
  // A retry would only meet the limit again, so the note offers none.
  if (error && classifyError(error) === "rate_limited") {
    return (
      <p className="snapshot-compare__note" role="status">
        {t("errors.rate_limited")}
      </p>
    );
  }
  if (error) return <ErrorBanner error={error} onRetry={onRetry} prefix={t("snapshot.compare.unavailable_error")} />;
  if (today?.unavailable) {
    return (
      <p className="snapshot-compare__note" role="status">
        {t(`snapshot.compare.unavailable_${today.unavailable}`)}
      </p>
    );
  }
  if (comparison == null) return null;
  const before = report.definition;
  const after = comparison.today.definition;
  const oneSided = comparison.report_type === "route_table" && comparison.marks.some((m) => m.side !== "both");
  const capped = comparison.report_type === "route_table" && comparison.capped;
  const corridorsUnavailable = comparison.report_type === "council_summary" && comparison.corridors.unavailable;
  return (
    <div className="snapshot-compare__status">
      <p>{t("snapshot.compare.explainer")}</p>
      <dl className="snapshot-compare__sides" data-testid="snapshot-compare-sides">
        <Side label={t("snapshot.compare.side_snapshot")} definition={before} />
        <Side label={t("snapshot.compare.side_today")} definition={after} />
      </dl>
      {before.method_version !== after.method_version && (
        <p>{t("snapshot.compare.method_differs", { today: after.method_version, snapshot: before.method_version })}</p>
      )}
      {!sameOnTimeWindow(before, after) && <p>{t("snapshot.compare.on_time_differs")}</p>}
      <p className="snapshot-compare__count">
        {comparison.count > 0 ? t("snapshot.compare.differences", { count: comparison.count }) : t(corridorsUnavailable ? "snapshot.compare.compared_figures_match" : "snapshot.compare.no_differences")}
      </p>
      {corridorsUnavailable && <p>{t("snapshot.compare.corridors_unavailable")}</p>}
      {oneSided && <p>{t(capped ? "snapshot.compare.one_side_note_capped" : "snapshot.compare.one_side_note")}</p>}
    </div>
  );
}

function Side({ label, definition }: { label: string; definition: DefinitionMeta }) {
  const { t } = useTranslation();
  return (
    <>
      <dt>{label}</dt>
      <dd>
        <p>{t("snapshot.compare.stamp", { method: definition.method_version, built: builtWords(definition, t) })}</p>
        <OnTimeDefinition definition={definition} />
      </dd>
    </>
  );
}

/** When a side's aggregates were built, on the JST clock, or that it was a
 *  live scan, which has no build. */
function builtWords(definition: DefinitionMeta, t: TFunction): string {
  if (definition.source === "live") return t("snapshot.compare.built_live");
  const at = definition.built_at;
  if (at == null || isNaN(new Date(at).getTime())) return t("snapshot.compare.built_unknown");
  return t("snapshot.compare.built_at", { at: jstStamp(at) });
}

function screenTitle(screen: string, t: TFunction): string {
  if (screen === "council_report") return reportLabel(t, "council_summary");
  if (screen === "route_table") return t("routeTable.title");
  return t("snapshot.page_title");
}

const TOP_ROWS = 10;

/** The Routes table as the live screen draws it, in the sort it was in, with
 *  no control to change what was stored: its first ten rows, the rest a
 *  button away. Compared with today, every row carries its mark and the
 *  routes only today lists follow them. The panels beside it are drawn from
 *  their stored responses; a snapshot taken before they were stored has
 *  none, and says so rather than reading live data. */
function RouteTableSnapshot({
  report,
  names,
  tier,
  headway,
  standards,
  comparing,
  comparison,
  status,
}: {
  report: RouteTableReport;
  names: RouteNames;
  tier: TierState;
  headway: HeadwayQualityResponse | undefined;
  standards: PerformanceStandardsResponse | undefined;
  comparing: boolean;
  comparison: Extract<Comparison, { report_type: "route_table" }> | undefined;
  status: ReactNode;
}) {
  const { t } = useTranslation();
  const [showAll, setShowAll] = useState(false);
  const view: RouteTableView = { sort: report.sort ?? "avg", order: report.order ?? "worst" };
  const stored = report.rows.length;
  const total = report.rows_total ?? stored;
  const lead = [t("snapshot.route_table.lead", { count: total })];
  if (total > stored) lead.push(t("snapshot.route_table.stored", { count: stored }));
  const pageable = !comparing && stored > TOP_ROWS;
  return (
    <section>
      <h2 className="snapshot-route-table__heading">{t(`snapshot.route_table.heading.${view.sort}_${view.order}`)}</h2>
      <p className="snapshot-route-table__lead">{lead.join(t("definitionMeta.sentence_separator"))}</p>
      {status}
      {stored > 0 ? (
        <>
          <ReportTable
            reportType="route_table"
            rows={comparing ? (comparison?.rows ?? report.rows) : report.rows}
            marks={comparing ? comparison?.marks : undefined}
            range={comparing ? undefined : { start: 0, end: showAll ? stored : TOP_ROWS }}
            minSamples={report.reliable_min_samples}
            sortBy={view.sort}
            sortDirection={routeTableSortDirection(view)}
            earlyDepartureSec={report.definition.early_departure_sec}
            names={names}
            showStatistics={false}
          />
          {pageable && (
            <div className="snapshot-route-table__pager">
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => setShowAll(!showAll)}>
                {showAll
                  ? t("routeTable.pager.show_top", { count: TOP_ROWS })
                  : t(total > stored ? "routeTable.pager.show_top" : "routeTable.pager.show_all", { count: stored })}
              </button>
            </div>
          )}
          <div className="snapshot-page__notes">
            <p>{t("routeTable.late5_note")}</p>
          </div>
        </>
      ) : (
        <EmptyState title={t("reports.no_data.title")} />
      )}
      {!comparing && (
        <>
          {headway && <HeadwayQualityView data={headway} routeNames={names} tier={tier} showStatistics={false} />}
          {standards ? (
            <PerformanceStandardView data={standards} routeNames={names} tier={tier} />
          ) : (
            <p className="snapshot-page__note snapshot-route__absent">{t("snapshot.route_table.panels_not_frozen")}</p>
          )}
        </>
      )}
    </section>
  );
}

function CouncilSnapshot({
  report,
  comparing,
  comparison,
  tier,
  status,
}: {
  report: CouncilReport;
  comparing: boolean;
  comparison: Extract<Comparison, { report_type: "council_summary" }> | undefined;
  tier: TierState;
  status: ReactNode;
}) {
  const { t } = useTranslation();
  const compare = comparing && comparison ? { today: comparison.today, marks: comparison.marks, corridors: comparison.corridors } : undefined;
  return (
    <section>
      {status}
      {report.rows.length > 0 ? (
        <CouncilSummaryBlock report={report} compare={compare} tier={tier} />
      ) : (
        <EmptyState title={t("reports.no_data.title")} />
      )}
    </section>
  );
}
