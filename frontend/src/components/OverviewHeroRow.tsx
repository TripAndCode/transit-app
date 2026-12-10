import type { TFunction } from "i18next";
import type { ReactNode } from "react";
import { Trans, useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router-dom";
import { useAnnotations } from "../api/annotations";
import type { OverviewHeadline, OverviewPeakHour, OverviewServiceSplitDay } from "../api/types";
import { useCountUp } from "../hooks/useCountUp";
import { InlineSparkline } from "./InlineSparkline";
import { latestDayStanding, storyVerdict } from "./overview/storySentence";
import { explanationNames } from "./charts/chartAnnotations";
import { HeadlineReference } from "./overview/HeadlineReference";
import { MetricDefinition } from "./overview/MetricDefinition";
import { observedSpan } from "./overview/observedSpan";
import { reportHref } from "../routes/destinations";
import {
  FILTER_SEPARATOR,
  fixedTenth,
  formatDate,
  formatDateRange,
  formatHourRange,
  formatNumber,
} from "../utils/format";

type Props = {
  headline: OverviewHeadline;
  /** Routes averaging at least the top band's bound, out of every route
   *  ranked over the headline's window (`routeCount`), not only the five the
   *  routes-to-check preview lists. */
  severeCount: number;
  /** That bound, in minutes. */
  severeThresholdMin: number;
  /** The routes that count is out of: those observed at least `minSamples`
   *  times in the headline's window. */
  routeCount: number;
  minSamples: number;
  agencyId: number;
  sparklinePoints: number[];
  /** The window's sample-weighted mean, from the API: the sparkline's
   *  reference line. */
  periodAvgMin: number | null;
  /** The headline's window as text, only where it is not the period the
   *  screen names: it ends on the last day with data, which falls short of
   *  the period's last day while the feed lags. Null when the two agree. */
  headlineWindow: string | null;
  /** The period the screen names, as ISO dates. */
  period: { from: string; to: string };
  peakHour: OverviewPeakHour | null;
  /** The headline window's days with data, oldest first. */
  daily: OverviewServiceSplitDay[];
  /** Time's trend over the period's scope: where the sparkline and the
   *  heaviest hour are drawn in full. */
  trendHref: string;
  /** Brings the routes-to-check list into view: the late-routes card's action. */
  onShowRoutes: () => void;
  /** Further cards for the row the fact cards sit in. */
  children?: ReactNode;
};

export function OverviewHeroRow({
  headline,
  severeCount,
  severeThresholdMin,
  routeCount,
  minSamples,
  agencyId,
  sparklinePoints,
  periodAvgMin,
  headlineWindow,
  period,
  peakHour,
  daily,
  trendHref,
  onShowRoutes,
  children,
}: Props) {
  const { t } = useTranslation();
  const { search } = useLocation();

  // InlineSparkline draws nothing under two points, so neither the title nor
  // the reference line may caption it then.
  const drawsTrend = sparklinePoints.length >= 2;
  // The sparkline scales to its own min..max, so it is anchored on the period
  // mean rather than 0: the absolute figure is already shown beside it, and a
  // 0 axis would flatten the day-to-day variation the sparkline exists to show.
  const sparklineMean = drawsTrend ? periodAvgMin : null;

  // Called unconditionally (hooks can't branch on headline.avg_min's
  // nullability) -- the "—" fallback below still renders in place of it when
  // there is nothing to display.
  const avgMinDisplay = useCountUp(headline.avg_min ?? 0, { decimals: 1 });
  const severeCountDisplay = useCountUp(severeCount, { decimals: 0 });

  // A missing comparison is HeadlineReference's small note, not the headline:
  // the line appears only when there is a direction to state.
  const story = storyVerdict(headline, t)?.sentence ?? null;
  const latestDay = latestDayStanding(daily, headline.window_to);
  // Pulse is the agency's, so only the agency's notes and the automatic kinds can explain its day.
  const { data: latestDayAnnotations } = useAnnotations(agencyId, latestDay?.date ?? null, latestDay?.date ?? null, null);
  // latestDayStanding ranks only a day it judged fully observed, by its own
  // peers, so the chart's partly-collected mark is not named against it.
  const latestDayNames =
    latestDay && latestDayAnnotations
      ? explanationNames(
          latestDayAnnotations.annotations.filter((a) => a.kind !== "feed_outage"),
          latestDay.date,
          latestDay.date,
          t,
        )
      : null;
  const basis = basisSentence(headline.samples, observedSpan(daily), period, t);

  return (
    <>
      <div className="ov-hero-verdict">
        {story && <p className="ov-hero-story">{story}</p>}
        {latestDay && (
          <p className="ov-hero-note">
            {t(`overview.story.latest_day_${latestDay.rank}`, {
              date: formatDate(latestDay.date, { year: false, weekday: true }),
              avg: fixedTenth(latestDay.avgMin),
              days: latestDay.days,
            })}
            {latestDayNames && <> {t("overview.story.latest_day_annotated", { names: latestDayNames })}</>}
          </p>
        )}
        <p className="ov-hero-pointer" data-tour="pulse-on-time">
          <Trans
            t={t}
            i18nKey="overview.hero_row.on_time_pointer"
            components={{ routes: <Link to={reportHref(agencyId, "on_time", search)} /> }}
          />
        </p>
      </div>
      <div className="ov-hero">
        <div className="ov-hero-figure">
          <div className="ov-hero-label">{t("overview.hero_row.avg_delay_label")}</div>
          <div className="ov-kpi-value num" data-tour="pulse-delay">
            {headline.avg_min != null ? fixedTenth(avgMinDisplay) : "—"}
            <span className="ov-hero-unit">{t("overview.hero_unit_min")}</span>
          </div>
          <HeadlineReference headline={headline} />
          <p className="ov-hero-basis">
            {t("overview.definition.avg_delay.body")}
            {basis && <> {basis}</>}{" "}
            <Link to={`/help#${t("help.anchor.delay_figures")}`}>{t("overview.definition.more")}</Link>
          </p>
        </div>
        <div className="ov-hero-trend">
          {drawsTrend && <p className="ov-card-eyebrow ov-hero-trend-title">{t("overview.hero_row.trend_title")}</p>}
          <InlineSparkline
            points={sparklinePoints}
            width={800}
            height={120}
            preserveAspectRatio="none"
            showEndDot={false}
            baseline={sparklineMean ?? undefined}
            glint
            className="ov-hero-sparkline"
          />
          <div className="ov-hero-trend-meta">
            {sparklineMean != null && (
              <span className="ov-hero-baseline">
                {t("overview.hero_row.sparkline_baseline", { value: fixedTenth(sparklineMean) })}
              </span>
            )}
            <Link className="ov-card-link ov-card-link--small" to={trendHref}>
              {t("overview.hero_row.see_trend")}
            </Link>
          </div>
        </div>
      </div>
      <div className="ov-tier">
        <ul className="ov-hero-facts">
          {peakHour && (
            <FactRow
              label={t("overview.hero_row.fact_peak_hour")}
              to={trendHref}
              definition={
                <MetricDefinition
                  title={t("overview.definition.peak_hour.title")}
                  body={t("overview.definition.peak_hour.body")}
                  manual="pulse"
                />
              }
            >
              {formatHourRange(peakHour.peak_hour)}
            </FactRow>
          )}
          {/* Out of the routes the list ranks, not the timetable's: the
              count and its total are one population, and the floor line
              says which. The headline's window is named only where it
              is not the period the screen names. */}
          <FactRow
            label={t("overview.hero_row.fact_late_routes", { min: severeThresholdMin })}
            period={[
              t("overview.hero_row.fact_late_routes_period", { min: minSamples }),
              headlineWindow && t("overview.window_note", { range: headlineWindow }),
            ]
              .filter(Boolean)
              .join(FILTER_SEPARATOR)}
            onClick={onShowRoutes}
            definition={
              <MetricDefinition
                title={t("overview.definition.late_routes.title")}
                body={t("overview.definition.late_routes.body", { min: severeThresholdMin, floor: minSamples })}
                manual="pulse"
              />
            }
          >
            {severeCountDisplay}
            <span className="ov-hero-fact-unit">
              {t("overview.hero_row.fact_late_routes_of", { count: routeCount })}
            </span>
          </FactRow>
        </ul>
        {children}
      </div>
    </>
  );
}

/** How much data the average rests on. The observed days' range is named
 *  only where it is not the period the screen already names, and nothing is
 *  claimed for a window without observations. */
function basisSentence(
  samples: number,
  span: ReturnType<typeof observedSpan>,
  period: { from: string; to: string },
  t: TFunction,
): string | null {
  if (samples <= 0) return null;
  const count = formatNumber(samples);
  if (!span) return t("overview.hero_row.basis_samples", { samples: count });
  if (span.first === period.from && span.last === period.to) {
    return t("overview.hero_row.basis_days", { count: span.count, samples: count });
  }
  return t("overview.hero_row.basis_days_range", {
    count: span.count,
    samples: count,
    range: formatDateRange(span.first, span.last, { year: false }),
  });
}

/** One fact. A `period` is stated only where the fact counts something other
 *  than the period the screen names. It opens something on Pulse (`onClick`) or leads to another screen (`to`).
 *  Its definition sits beside the control, never inside it: a control nested
 *  in another would trigger both. */
function FactRow({
  label,
  period,
  definition,
  children,
  ...action
}: {
  label: string;
  period?: string;
  definition: ReactNode;
  children: ReactNode;
} & ({ onClick: () => void } | { to: string })) {
  const content = (
    <>
      <span className="ov-hero-fact-label">
        {label}
        {period && (
          <>
            {" "}
            <span className="ov-hero-fact-period">{period}</span>
          </>
        )}
      </span>
      <span className="ov-hero-fact-value num">{children}</span>
      <span className="ov-hero-fact-go" aria-hidden="true">›</span>
    </>
  );
  return (
    <li>
      {"to" in action ? (
        <Link className="ov-hero-fact" to={action.to}>
          {content}
        </Link>
      ) : (
        <button type="button" className="ov-hero-fact" onClick={action.onClick}>
          {content}
        </button>
      )}
      {definition}
    </li>
  );
}
