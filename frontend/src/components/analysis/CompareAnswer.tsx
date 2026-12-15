import { useTranslation } from "react-i18next";
import type { CompareSummary } from "../../api/types";
import { largestGap, parseCompareRows, periodLabel, summaryVerdict } from "../charts/compareBarMath";
import { fixedTenth, formatNumber } from "../../utils/format";
import "./AnswerHeading.css";
import "./CompareAnswer.css";

/** The compare report's heading: which day type runs later over every
 *  compared route taken together, both means, and the days and observations
 *  each side rests on. */
export function CompareAnswerHeading({ summary }: { summary: CompareSummary }) {
  const { t } = useTranslation();
  const verdict = summaryVerdict(summary);
  const weekday = periodLabel("weekday", t);
  const weekend = periodLabel("weekend", t);
  const side = (label: string, days: number, samples: number) =>
    t("compare.answer.side_days", { side: label, count: days, samples: formatNumber(samples) });
  return (
    <div className="answer-heading" data-testid="compare-answer">
      <h2 className="answer-heading__title">{t("compare.answer.title")}</h2>
      <p className="answer-heading__figure">
        {verdict.later == null
          ? t("compare.answer.even")
          : t("compare.answer.later", { side: periodLabel(verdict.later, t), minutes: fixedTenth(verdict.minutes) })}
      </p>
      <p className="answer-heading__detail">
        {t("compare.answer.sides", {
          weekday,
          weekend,
          weekdayMin: fixedTenth(summary.weekday_avg_min),
          weekendMin: fixedTenth(summary.weekend_avg_min),
        })}
      </p>
      <p className="answer-heading__basis">
        {t("compare.answer.basis", {
          count: summary.routes,
          weekday: side(weekday, summary.weekday_days, summary.weekday_samples),
          weekend: side(weekend, summary.weekend_days, summary.weekend_samples),
        })}
      </p>
    </div>
  );
}

/** How the compared routes split between the two day types, and, when some
 *  route's gap is wider than the overall one, a line leading into the list. */
export function CompareBreakdown({ summary, rows }: { summary: CompareSummary; rows: readonly unknown[][] }) {
  const { t } = useTranslation();
  const overall = summaryVerdict(summary);
  const largest = largestGap(parseCompareRows(rows));
  const counts = [
    { key: "weekday", label: t("compare.answer.count_later", { side: periodLabel("weekday", t) }), n: summary.weekday_later },
    { key: "weekend", label: t("compare.answer.count_later", { side: periodLabel("weekend", t) }), n: summary.weekend_later },
    { key: "even", label: t("compare.answer.count_even"), n: summary.even },
  ];
  return (
    <section className="compare-breakdown" data-testid="compare-breakdown">
      <h3 className="compare-breakdown__title">{t("compare.answer.by_route", { count: summary.routes })}</h3>
      <ul className="compare-breakdown__counts">
        {counts.map((c) => (
          <li key={c.key} className="compare-breakdown__count">
            {c.label} <span className="num">{t("compare.answer.routes_n", { count: c.n })}</span>
          </li>
        ))}
      </ul>
      {largest != null && largest > overall.minutes && (
        <p className="compare-breakdown__bridge">
          {overall.later == null
            ? t("compare.answer.bridge_even", { largest: fixedTenth(largest) })
            : t("compare.answer.bridge", { overall: fixedTenth(overall.minutes), largest: fixedTenth(largest) })}
        </p>
      )}
    </section>
  );
}
