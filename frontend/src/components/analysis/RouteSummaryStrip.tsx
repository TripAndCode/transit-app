import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { useAgencies, useReport } from "../../api/hooks";
import { useAgencyOnTime, WHOLE_LIST } from "./agencyOnTime";
import { scopeToQueryString, type Scope } from "../../api/scope";
import type { ReportFigures } from "../../api/types";
import { reportHref } from "../../routes/destinations";
import { OnTimeDefinition } from "../DefinitionMetaBlock";
import { EM_DASH, fixedTenth, formatDateRange, formatMinutes, formatNumber } from "../../utils/format";
import { routeStanding, type RouteStanding } from "./routeDossier";
import { RouteReferenceNote } from "./RouteReference";
import "../../styles/focusedAnalysis.css";


function Figure({
  label,
  value,
  note,
  reference,
  pending,
}: {
  label: string;
  value: string | null;
  note?: ReactNode;
  /** The figure's trailing reference, under its note. */
  reference?: ReactNode;
  pending: boolean;
}) {
  return (
    <div className="route-summary__figure">
      <dt>{label}</dt>
      <dd>
        <strong className="num">{pending ? "…" : (value ?? EM_DASH)}</strong>
        {!pending && note && <span className="focus-muted">{note}</span>}
        {!pending && reference}
      </dd>
    </div>
  );
}

export type RouteSummarySources = {
  ranking?: ReportFigures;
  onTime?: ReportFigures;
  worst?: ReportFigures;
};

/** Which of the sources are still on their way; a frozen page has none. */
type RouteSummaryPending = { ranking: boolean; onTime: boolean; worst: boolean };

const NONE_PENDING: RouteSummaryPending = { ranking: false, onTime: false, worst: false };

/** The figures in words: one clause per figure the route has, each saying
 *  where the route stands only when the whole list it is placed in was read. */
function summarySentence(t: TFunction<"design">, s: RouteStanding, agency: string): string | null {
  const clauses: string[] = [];
  const ranked = s.ranked ?? 0;
  if (s.avgMin != null) {
    const base = { avg: formatMinutes(s.avgMin), agency, ranked: formatNumber(ranked) };
    if (s.rank == null) clauses.push(t(s.rankingComplete ? "summarySentenceAvgUnranked" : "summarySentenceAvg", base));
    else if (ranked === 1) clauses.push(t("summarySentenceAvgOnly", base));
    else if (s.rank === 1) clauses.push(t("summarySentenceAvgTop", base));
    else clauses.push(t("summarySentenceAvgRank", { ...base, rank: formatNumber(s.rank) }));
  }
  if (s.onTimePct != null) {
    const base = { pct: t("summaryPct", { value: fixedTenth(s.onTimePct) }), ranked: formatNumber(ranked) };
    if (s.onTimeRank == null || ranked <= 1) clauses.push(t("summarySentenceOnTime", base));
    else if (s.onTimeRank === 1) clauses.push(t("summarySentenceOnTimeTop", base));
    else clauses.push(t("summarySentenceOnTimeRank", { ...base, rank: formatNumber(s.onTimeRank) }));
  }
  if (s.late5Pct != null) clauses.push(t("summarySentenceLate5", { pct: t("summaryPct", { value: fixedTenth(s.late5Pct) }) }));
  return clauses.length ? clauses.join(t("summaryJoin")) : null;
}

function avgNote(t: TFunction<"design">, s: RouteStanding): string | null {
  const ranked = s.ranked ?? 0;
  if (s.rank != null) {
    return ranked === 1 ? t("summaryRankOnly") : t("summaryRank", { rank: formatNumber(s.rank), ranked: formatNumber(ranked) });
  }
  if (!s.listed) return t("summaryNotListed");
  return s.rankingComplete ? t("summaryUnranked") : null;
}

function onTimeNote(t: TFunction<"design">, s: RouteStanding): string | null {
  const ranked = s.ranked ?? 0;
  if (s.onTimeRank == null || ranked <= 1) return null;
  return s.onTimeRank === 1
    ? t("summaryOnTimeLowest", { ranked: formatNumber(ranked) })
    : t("summaryOnTimeRank", { rank: formatNumber(s.onTimeRank), ranked: formatNumber(ranked) });
}

/** One route's standing within its agency over the page's scope, in a
 *  sentence and then as figures: mean delay and rank, on-time rate, share
 *  over five minutes late, median delay and observations. They are read from
 *  the agency's own route lists so this page and the Routes lists state the
 *  same figures. The mean delay, on-time rate and late-5 share each name the
 *  route's own reference beside them, from the on-time list the rate is read
 *  from. */
export function RouteSummaryStrip({ agencyId, route, ctx }: { agencyId: number; route: string; ctx: Scope }) {
  const { t } = useTranslation("design");
  const agencyWide = { ...ctx, routes: [] };
  const ranking = useReport(agencyId, "ranking", agencyWide, WHOLE_LIST);
  const onTime = useAgencyOnTime(agencyId, ctx);
  const worst = useReport(agencyId, "worst_5min", agencyWide, WHOLE_LIST);
  const agencyName = useAgencies().data?.find((a) => a.agency_id === agencyId)?.agency_name ?? null;
  const routeQuery = scopeToQueryString({ ...ctx, routes: [route] });
  return (
    <RouteSummaryFigures
      route={route}
      timeBand={ctx.time_band}
      from={ctx.from}
      to={ctx.to}
      agencyName={agencyName}
      sources={{ ranking: ranking.data, onTime: onTime.data, worst: worst.data }}
      pending={{ ranking: ranking.isPending, onTime: onTime.isPending, worst: worst.isPending }}
      links={
        <p className="route-summary__links">
          <Link to={reportHref(agencyId, "trend", routeQuery)}>{t("summaryTimeLink")}</Link>
          <Link to={reportHref(agencyId, "dwell_run", routeQuery)}>{t("summaryWhyLink")}</Link>
        </p>
      }
    />
  );
}

/** The strip's figures from the responses it reads, fetched by the live page
 *  or stored by a snapshot. `links` lead on to the route's live reports, which
 *  a frozen page has none of. */
export function RouteSummaryFigures({
  route,
  timeBand: scopeTimeBand,
  from: scopeFrom,
  to: scopeTo,
  agencyName,
  sources,
  pending = NONE_PENDING,
  links,
}: {
  route: string;
  timeBand: string;
  from: string;
  to: string;
  agencyName: string | null;
  sources: RouteSummarySources;
  pending?: RouteSummaryPending;
  links?: ReactNode;
}) {
  const { t } = useTranslation("design");
  const { onTime, ranking } = sources;
  const standing = routeStanding(route, sources);
  const pct = (v: number | null) => (v == null ? null : t("summaryPct", { value: fixedTenth(v) }));
  const refs = onTime?.reference ?? null;
  const timeBand = onTime?.ctx?.time_band ?? scopeTimeBand;
  const period = onTime?.ctx ?? ranking?.ctx;
  const anyPending = pending.ranking || pending.onTime || pending.worst;
  const sentence = anyPending ? null : summarySentence(t, standing, agencyName ?? t("summaryAgencyFallback"));
  return (
    <section className="route-summary" aria-label={t("summaryLabel")}>
      {sentence && <p className="route-summary__sentence">{sentence}</p>}
      <dl className="route-summary__figures">
        <Figure
          label={t("summaryAvg")}
          pending={pending.ranking || pending.onTime || (pending.worst && standing.avgMin == null)}
          value={standing.avgMin == null ? null : formatMinutes(standing.avgMin)}
          note={avgNote(t, standing)}
          reference={
            refs && <RouteReferenceNote refs={refs} route={route} figure="avg" value={standing.avgMin} timeBand={timeBand} />
          }
        />
        <Figure
          label={t("summaryOnTime")}
          pending={pending.onTime || pending.ranking}
          value={pct(standing.onTimePct)}
          note={onTimeNote(t, standing)}
          reference={
            refs && (
              <RouteReferenceNote refs={refs} route={route} figure="on_time" value={standing.onTimePct} timeBand={timeBand} primary />
            )
          }
        />
        <Figure
          label={t("summaryLate5")}
          pending={anyPending}
          value={pct(standing.late5Pct)}
          note={
            standing.late5Count == null
              ? null
              : t("summaryLate5Count", { count: standing.late5Count, value: formatNumber(standing.late5Count) })
          }
          reference={
            refs && <RouteReferenceNote refs={refs} route={route} figure="late5" value={standing.late5Pct} timeBand={timeBand} />
          }
        />
        {(pending.ranking || standing.p50Min != null) && (
          <Figure
            label={t("summaryMedian")}
            pending={pending.ranking}
            value={standing.p50Min == null ? null : formatMinutes(standing.p50Min)}
            note={standing.p90Min == null ? null : t("summaryMedianTop", { p90: formatMinutes(standing.p90Min) })}
          />
        )}
        {(anyPending || standing.samples != null) && (
          <Figure
            label={t("summaryObserved")}
            pending={anyPending}
            value={standing.samples == null ? null : t("summaryObservedValue", { value: formatNumber(standing.samples) })}
            note={formatDateRange(period?.from ?? scopeFrom, period?.to ?? scopeTo, { year: false })}
          />
        )}
      </dl>
      {onTime && <OnTimeDefinition definition={onTime.definition} />}
      {links}
    </section>
  );
}
