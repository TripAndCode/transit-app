import { useTranslation } from "react-i18next";
import { DRILL_SAMPLE } from "./welcomeSample";
import { SampleTag } from "./SampleTag";
import { formatDuration, formatNumber } from "../../utils/format";

const CHECK_KEYS = ["landing.explore.check_basis", "landing.explore.check_csv", "landing.explore.check_cite"] as const;

/** DIG IN: one fictional agency's period figure followed down through the
 *  screens that break it apart (Pulse → Routes → Time → Why), closed by the
 *  basis line every real figure carries. */
export function ExploreSection() {
  const { t } = useTranslation();
  const s = DRILL_SAMPLE;
  const steps = [
    {
      key: "pulse",
      value: `+${formatDuration(s.avgDelaySec)}`,
      note: t("landing.explore.pulse_note", { diff: formatDuration(s.avgDelaySec - s.baselineDelaySec) }),
    },
    {
      key: "routes",
      value: t("landing.explore.routes_value"),
      note: t("landing.explore.routes_note", { count: formatNumber(s.topRouteLate5Count), pct: s.topRouteLate5Pct }),
    },
    {
      key: "time",
      value: t("landing.explore.time_value", { from: s.worstHourFrom, to: s.worstHourTo }),
      note: t("landing.explore.time_note", { delay: formatDuration(s.worstHourDelaySec) }),
    },
    {
      key: "why",
      value: t("landing.explore.why_value", { pct: s.runningSharePct }),
      note: t("landing.explore.why_note", { segment: t("landing.explore.why_segment"), delay: formatDuration(s.slowSegmentExtraSec) }),
    },
  ] as const;
  return (
    <section id="explore" className="landing-section landing-section--band">
      <div className="landing-explore">
        <div className="landing-explore__text">
          <div className="landing-eyebrow">{t("landing.explore.eyebrow")}</div>
          <h2 className="landing-h2">{t("landing.explore.heading")}</h2>
          <p className="landing-lead">{t("landing.explore.lead")}</p>
          <div className="landing-checks">
            {CHECK_KEYS.map((key) => (
              <span className="landing-check" key={key}>
                {t(key)}
              </span>
            ))}
          </div>
          <span className="landing-door__chips landing-explore__chips">
            <span className="landing-chip">{t("landing.chips.csv")}</span>
            <span className="landing-chip">{t("landing.chips.png")}</span>
            <span className="landing-chip">{t("landing.chips.link")}</span>
          </span>
        </div>
        <figure className="landing-card landing-drill" aria-label={t("landing.explore.figure_aria")}>
          <div className="landing-drill__head">
            <b>{t("landing.explore.agency")}</b>
            <SampleTag fictional />
          </div>
          <ol className="landing-drill__steps">
            {steps.map((step) => (
              <li className="landing-drill__step" key={step.key}>
                <span className="landing-drill__screen">{t(`landing.explore.${step.key}_screen`)}</span>
                <span className="landing-drill__question">{t(`landing.explore.${step.key}_question`)}</span>
                <span className="landing-drill__value">{step.value}</span>
                <span className="landing-muted">{step.note}</span>
              </li>
            ))}
          </ol>
          <figcaption className="landing-drill__basis">
            {t("landing.explore.basis", { from: s.fromDate, to: s.toDate, n: formatNumber(s.observations) })}
          </figcaption>
        </figure>
      </div>
    </section>
  );
}
