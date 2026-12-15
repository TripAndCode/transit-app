import { useTranslation } from "react-i18next";
import { bandHoursText, bandName } from "../../api/timeBands";
import type { TrendAnswer } from "../charts/trendAnswer";
import { avgDelayText } from "../../utils/delayPhrase";
import { formatNumber } from "../../utils/format";
import { WEEK } from "../../utils/week";
import "./AnswerHeading.css";

/** The trend's heading when it has an answer: the weekday and time band that
 *  ran latest on average, the figure, and the data it rests on. */
export function TrendAnswerHeading({ answer }: { answer: TrendAnswer }) {
  const { t } = useTranslation();
  const day = t(`forecast.dow_${WEEK[answer.dow - 1]}`);
  return (
    <div className="answer-heading" data-testid="trend-answer">
      <h2 className="answer-heading__title">
        {t("reports.trend.answer.title", { day, band: bandName(t, answer.band), hours: bandHoursText(t, answer.band) })}
      </h2>
      <p className="answer-heading__figure">{avgDelayText(t, answer.avgMin)}</p>
      <p className="answer-heading__basis">
        {t("reports.trend.answer.basis", { count: answer.days, day, samples: formatNumber(answer.samples) })}
      </p>
    </div>
  );
}
