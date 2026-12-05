import type { ReactNode } from "react";
import { Trans, useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router-dom";
import { useAnnotations } from "../api/annotations";
import type {
  OverviewConcentration,
  OverviewHeadline,
  OverviewPeakHour,
  OverviewServiceSplitDay,
} from "../api/types";
import { useCountUp } from "../hooks/useCountUp";
import { InlineSparkline } from "./InlineSparkline";
import { latestDayStanding, storyVerdict, topRoutesShare } from "./overview/storySentence";
import { explanationNames } from "./charts/chartAnnotations";
import { HeadlineReference } from "./overview/HeadlineReference";
import { MetricDefinition } from "./overview/MetricDefinition";
import { reportHref } from "../routes/destinations";
import { FILTER_SEPARATOR, fixedTenth, formatDate, formatHourRange } from "../utils/format";

/** A hero fact row that opens something on Pulse, named for what it opens. */
export type HeroFact = "concentration" | "late_routes";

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
  peakHour: OverviewPeakHour | null;
  concentration: OverviewConcentration;
  /** The period's days with data, oldest first: where the headline's last
   *  day stands among them. */
  daily: OverviewServiceSplitDay[];
  /** Time's trend over the period's scope: where the sparkline and the
   *  heaviest hour are drawn in full. */
  trendHref: string;
  /** Opens the card behind a fact row. Each row exists only while that card
   *  has something to show. */
  onOpenFact: (fact: HeroFact) => void;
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
  peakHour,
  concentration,
  daily,
  trendHref,
  onOpenFact,
}: Props) {
  const { t } = useTranslation();
  const { search } = useLocation();

  // The sparkline scales to its own min..max, so it is anchored on the period
  // mean rather than 0: the absolute figure is already shown beside it, and a
  // 0 axis would flatten the day-to-day variation the sparkline exists to show.
  // No line under two points, which InlineSparkline refuses to draw: a legend
  // keyed on it would caption a chart that never rendered.
  const sparklineMean = sparklinePoints.length >= 2 ? periodAvgMin : null;

  // Called unconditionally (hooks can't branch on headline.avg_min's
  // nullability) -- the "—" fallback below still renders in place of it when
  // there is nothing to display.
  const avgMinDisplay = useCountUp(headline.avg_min ?? 0, { decimals: 1 });
  const severeCountDisplay = useCountUp(severeCount, { decimals: 0 });

  // Without a reference figure (absent, withheld or without data) the line
  // says there is nothing to compare against. With one but a negative average,
  // where a lower figure is no longer a better one, the line is left out: the
  // hero's number and the reference line state both figures, and no chip
  // claims a direction.
  const verdict = storyVerdict(headline, t);
  const ref = headline.reference;
  const hasReferenceFigure = ref != null && ref.reason == null && ref.avg_min != null;
  const story = verdict ? verdict.sentence : hasReferenceFigure ? null : t("overview.hero_row.avg_delay_no_baseline");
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
  const share = topRoutesShare(concentration);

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
          <div className="ov-hero-label">
            {t("overview.hero_row.avg_delay_label")}{" "}
            <MetricDefinition
              title={t("overview.definition.avg_delay.title")}
              body={t("overview.definition.avg_delay.body")}
              manual="delay_figures"
            />
          </div>
          <div className="ov-kpi-value num" data-tour="pulse-delay">
            {headline.avg_min != null ? fixedTenth(avgMinDisplay) : "—"}
            <span className="ov-hero-unit">{t("overview.hero_unit_min")}</span>
          </div>
          {headlineWindow && <div className="ov-hero-window">{t("overview.window_note", { range: headlineWindow })}</div>}
          <HeadlineReference headline={headline} />
        </div>
        <div className="ov-hero-text">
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
            {share && (
              <FactRow
                label={t("overview.hero_row.fact_concentration", { count: share.count })}
                onClick={() => onOpenFact("concentration")}
                definition={
                  <MetricDefinition
                    title={t("overview.definition.concentration.title")}
                    body={t("overview.definition.concentration.body")}
                    manual="pulse"
                  />
                }
              >
                {share.share}
                <span className="ov-hero-fact-unit">{t("overview.hero_row.fact_share_unit")}</span>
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
              onClick={() => onOpenFact("late_routes")}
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
        </div>
      </div>
      <div className="ov-hero-trend">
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
    </>
  );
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
