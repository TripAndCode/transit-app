/**
 * Why's analyses: the dwell/running split, and beside it rain against delay
 * and headway quality. The ones with something to show come first, in full.
 * Each one that can't be shown is listed once below them, with a status and
 * the sentence that gives its true cause, instead of an empty card.
 */
import { useId, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useHeadwayQuality, useWeatherDelay } from "../../api/hooks";
import { useFeatureOn } from "../../api/config";
import { useIsAdmin } from "../../api/useIsAdmin";
import { scopeToQueryString, useScope } from "../../api/scope";
import type { DwellRunPayload } from "../../api/types";
import { useAgencyId } from "../../api/useAgencyId";
import { useCapabilityTier } from "../../api/useCapabilityTier";
import { useJumpToLatestDataRange } from "../../api/latestDataWindow";
import { useRouteNames } from "../../api/useRouteNames";
import { useCappedList } from "../../hooks/useCappedList";
import { destHref, reportHref } from "../../routes/destinations";
import { formatNumber } from "../../utils/format";
import { EmptyState } from "../EmptyState";
import { buildFilterCtxRecoveries, buildFilterCtxReasons } from "../emptyStateRecoveries";
import { HeadwayQualityPanel } from "../HeadwayQualityPanel";
import { RouteLabel } from "../RouteLabel";
import { SHARED_TABLE, th, td } from "../tableStyles";
import { Tooltip } from "../Tooltip";
import { WeatherDelayPanel } from "../WeatherDelayPanel";
import { BasicFeedState } from "./BasicFeedState";
import { dwellNotShown, headwayNotShown, weatherNotShown, type NotShown } from "./notShown";
import { dwellShare, orderByDwellShare } from "./dwellShare";
import { reportLabel } from "./reportGroups";
import { StatisticsToggle } from "./StatisticsToggle";
import { FewDataMark } from "../FewDataMark";
import "./dwellBars.css";

type NotShownItem = NotShown & { key: string; name: string };

export function WhyAnalyses({
  aid,
  payload,
  showStatistics,
}: {
  aid: number;
  payload: DwellRunPayload | undefined;
  /** Whether the dwell and running table, rain against dry and headway
   *  quality show their statistics-only columns. */
  showStatistics: boolean;
}) {
  const { t } = useTranslation();
  const [ctx] = useScope();
  const isAdmin = useIsAdmin();
  const weatherOn = useFeatureOn("weather_enabled");
  const weather = useWeatherDelay(aid, ctx, weatherOn);
  const headway = useHeadwayQuality(aid, ctx, true);
  const tier = useCapabilityTier(aid);
  const dwellGap = dwellNotShown(t, payload, tier, isAdmin);
  const weatherGap = weatherOn && weather.data ? weatherNotShown(t, weather.data) : null;
  const headwayGap = headway.data ? headwayNotShown(t, headway.data, tier, isAdmin) : null;
  // Once the split itself is missing for the tier, the tier is stated once
  // in its place and no other gap repeats it.
  const basicFeed = dwellGap?.basicFeed === true;
  const notShown = [
    !basicFeed && dwellGap && { key: "dwell_run", name: reportLabel(t, "dwell_run"), ...dwellGap },
    weatherGap && { key: "weather", name: t("reports.weather_delay.title"), ...weatherGap },
    !(basicFeed && headwayGap?.basicFeed) && headwayGap && { key: "headway", name: t("reports.headway_quality.title"), ...headwayGap },
  ].filter((item): item is NotShownItem => !!item);

  // The toggle only where a table it changes is drawn.
  const dwellTable = !dwellGap && payload != null && payload.time_band_supported && payload.routes.length > 0;
  const weatherTable = weatherOn && !weatherGap && weather.data?.available === true;
  const headwayTable = !headwayGap && (headway.data?.rows.length ?? 0) > 0;

  return (
    <>
      {(dwellTable || weatherTable || headwayTable) && <StatisticsToggle />}
      {basicFeed && <BasicFeedState aid={aid} titleKey="reports.why.basic_title" />}
      {!dwellGap && <DwellRunBlock payload={payload} showStatistics={showStatistics} />}
      {weatherOn && !weatherGap && <WeatherDelayPanel aid={aid} ctx={ctx} showStatistics={showStatistics} />}
      {!headwayGap && <HeadwayQualityPanel aid={aid} ctx={ctx} showStatistics={showStatistics} />}
      {notShown.length > 0 && <NotShownList items={notShown} aid={aid} offerElsewhere={dwellGap != null && !basicFeed} />}
    </>
  );
}

/** Without the split, the delay itself can still be looked at by time of day
 *  and by kind of day, so those two stay one click away. */
function NotShownList({ items, aid, offerElsewhere }: { items: NotShownItem[]; aid: number; offerElsewhere: boolean }) {
  const { t } = useTranslation();
  const [ctx] = useScope();
  const navigate = useNavigate();
  const id = useId();
  const search = `?${scopeToQueryString(ctx)}`;
  return (
    <section className="why-not-shown" aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`} className="why-not-shown__title">
        {t("reports.why.not_shown_title")}
      </h3>
      <ul className="why-not-shown__list">
        {items.map((item) => (
          <li key={item.key} className="why-not-shown__item" aria-labelledby={`${id}-${item.key}`}>
            <div className="why-not-shown__head">
              <span id={`${id}-${item.key}`} className="why-not-shown__name">
                {item.name}
              </span>
              <span className="caveat-badge">{item.status}</span>
            </div>
            <p className="why-not-shown__text">{item.text}</p>
          </li>
        ))}
      </ul>
      {offerElsewhere && (
        <div className="why-not-shown__elsewhere">
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => navigate(destHref(aid, "time", search))}>
            {t("reports.dwell_run.see_when")}
          </button>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => navigate(reportHref(aid, "compare_ranking", search))}>
            {t("reports.dwell_run.compare_day_types")}
          </button>
        </div>
      )}
    </section>
  );
}

type Route = DwellRunPayload["routes"][number];
type View = "chart" | "table";

/** The mark's one place: after the route name. A route is thin when either
 *  average it rests on has few observations. */
function RouteMark({ r }: { r: Route }) {
  const shown = [
    { avg: r.dwell_avg_sec, n: r.dwell_samples },
    { avg: r.run_avg_sec, n: r.run_samples },
  ].filter((s) => s.avg != null);
  if (shown.length === 0) return null;
  const thinnest = shown.reduce((a, b) => (b.n < a.n ? b : a));
  return <FewDataMark figure={thinnest.avg} samples={thinnest.n} />;
}

function SegmentNames({ itemClassName }: { itemClassName?: string }) {
  const { t } = useTranslation();
  return (
    <>
      <span className={itemClassName}>
        <i aria-hidden="true" className="dwell-bars__swatch dwell-bars__swatch--dwell" />
        {t("reports.dwell_run.bars.legend_dwell")}
      </span>
      <span className={itemClassName}>
        <i aria-hidden="true" className="dwell-bars__swatch dwell-bars__swatch--run" />
        {t("reports.dwell_run.bars.legend_run")}
      </span>
    </>
  );
}

function DwellBars({ routes, names, fmtSec }: {
  routes: Route[];
  names: ReturnType<typeof useRouteNames>;
  fmtSec: (v: number | null) => string;
}) {
  const { t } = useTranslation();
  return (
    <>
      <div className="dwell-bars__legend" data-testid="dwell-bars-legend">
        <SegmentNames itemClassName="dwell-bars__legend-item" />
      </div>
      <div className="dwell-bars__list" role="list" aria-label={t("reports.dwell_run.bars.aria")}>
        {routes.map((r, i) => {
          const share = dwellShare(r);
          const pct = share == null ? null : Math.round(share * 100);
          const summary = [
            t("reports.dwell_run.bars.tip_dwell", { sec: fmtSec(r.dwell_avg_sec), samples: formatNumber(r.dwell_samples), count: r.dwell_samples }),
            t("reports.dwell_run.bars.tip_run", { sec: fmtSec(r.run_avg_sec), samples: formatNumber(r.run_samples), count: r.run_samples }),
          ].join(" · ");
          const shareLabel = t("reports.dwell_run.bars.share_label");
          return (
            <Tooltip key={r.route_code} label={`${names.format(r.route_code)}: ${summary}`}>
              <div role="listitem" className="dwell-row" data-testid="dwell-row" data-route={r.route_code}>
                <span className="dwell-row__route">
                  <RouteLabel code={r.route_code} names={names} />
                  <RouteMark r={r} />
                </span>
                <span className="dwell-row__plot" aria-hidden="true">
                  {i === 0 && (
                    <span className="dwell-row__names" data-testid="dwell-segment-names">
                      <SegmentNames />
                    </span>
                  )}
                  {share != null && (
                    <span className="dwell-bar" data-testid="dwell-bar">
                      <i className="dwell-bar__seg dwell-bar__seg--dwell" style={{ flex: `${share} 1 0` }} />
                      <i className="dwell-bar__seg dwell-bar__seg--run" style={{ flex: `${1 - share} 1 0` }} />
                    </span>
                  )}
                </span>
                <span className="dwell-row__share" data-testid="dwell-share" aria-hidden="true">
                  {i === 0 && <span className="dwell-row__share-label">{shareLabel}</span>}
                  <span className="num">{pct == null ? "—" : `${pct}%`}</span>
                </span>
                <span className="dwell-bars__sr">{`${shareLabel} ${pct == null ? "—" : `${pct}%`} · ${summary}`}</span>
              </div>
            </Tooltip>
          );
        })}
      </div>
    </>
  );
}

function DwellRunBlock({ payload, showStatistics }: { payload: DwellRunPayload | undefined; showStatistics: boolean }) {
  const { t } = useTranslation();
  const id = useAgencyId();
  const routeNames = useRouteNames(id);
  const [ctx, update] = useScope();
  const [view, setView] = useState<View>("chart");
  const ordered = orderByDwellShare(payload?.routes ?? []);
  // The agency and filters the report was fetched for identify the list: a
  // refetch under the same ones is the same list, however new its objects are.
  const cappedRoutes = useCappedList(ordered, 200, `${id ?? "none"}:${scopeToQueryString(ctx)}`);
  const jumpToLatestData = useJumpToLatestDataRange(id);

  if (payload && !payload.time_band_supported) {
    return <EmptyState title={t("reports.dwell_run.time_band_unsupported")} />;
  }
  if (!payload || payload.routes.length === 0) {
    return (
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
    );
  }

  const fmtSec = (v: number | null): string => (v == null ? "—" : `${v.toFixed(0)}${t("common.unit_sec")}`);
  const fmtSamples = (v: number): string => formatNumber(v);
  const cell = (v: number | null) => <td style={td({ align: "right" })}>{fmtSec(v)}</td>;
  const head = (key: string) => <th style={{ ...th(), textAlign: "right" }}>{t(`reports.dwell_run.col.${key}`)}</th>;

  return (
    <div className="dwell-bars">
      <div className="dwell-bars__head">
        <div className="dwell-bars__view" role="group" aria-label={t("reports.dwell_run.bars.view_label")}>
          {(["chart", "table"] as const).map((v) => (
            <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)}>
              {t(`reports.dwell_run.bars.view_${v}`)}
            </button>
          ))}
        </div>
      </div>
      {view === "chart" ? (
        <DwellBars routes={cappedRoutes.visible} names={routeNames} fmtSec={fmtSec} />
      ) : (
        <div style={{ width: "100%", overflowX: "auto" }}>
          <table style={SHARED_TABLE}>
            <thead>
              <tr style={{ background: "var(--bg-soft)" }}>
                <th style={th({ width: 40 })}>#</th>
                <th style={th()}>{t("common.route")}</th>
                {head("dwell_avg")}
                {showStatistics && (
                  <>
                    {head("dwell_p50")}
                    {head("dwell_p90")}
                    {head("dwell_samples")}
                  </>
                )}
                {head("run_avg")}
                {showStatistics && (
                  <>
                    {head("run_p50")}
                    {head("run_p90")}
                    {head("run_samples")}
                  </>
                )}
              </tr>
            </thead>
            <tbody>
              {cappedRoutes.visible.map((r, i) => (
                <tr key={r.route_code} style={{ borderTop: "1px solid var(--border-soft)" }}>
                  <td style={{ ...td({ align: "right" }), color: "var(--text-tertiary)" }}>{i + 1}</td>
                  <td style={{ ...td(), fontWeight: 500 }}>
                    <RouteLabel code={r.route_code} names={routeNames} compact />
                    <RouteMark r={r} />
                  </td>
                  {cell(r.dwell_avg_sec)}
                  {showStatistics && (
                    <>
                      {cell(r.dwell_p50_sec)}
                      {cell(r.dwell_p90_sec)}
                      <td style={td({ align: "right" })}>{fmtSamples(r.dwell_samples)}</td>
                    </>
                  )}
                  {cell(r.run_avg_sec)}
                  {showStatistics && (
                    <>
                      {cell(r.run_p50_sec)}
                      {cell(r.run_p90_sec)}
                      <td style={td({ align: "right" })}>{fmtSamples(r.run_samples)}</td>
                    </>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {cappedRoutes.remaining > 0 && (
        <button type="button" className="btn btn--secondary btn--sm" onClick={cappedRoutes.showMore}>
          {t("common.show_more", { count: cappedRoutes.remaining })}
        </button>
      )}
    </div>
  );
}
