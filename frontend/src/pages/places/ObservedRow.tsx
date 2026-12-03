import type { CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import type { ComparabilityThresholds } from "../../api/types";
import { unrankedReason } from "../../components/comparabilityReason";
import { td } from "../../components/tableStyles";
import { EM_DASH, fixedTenth, formatMinutes, formatNumber } from "../../utils/format";
import type { OperatorObserved } from "./placesApi";
// The interval's muted style; a direct navigation to a page using this row
// loads no other chunk that brings it.
import "../../styles/focusedAnalysis.css";

const MUTED: CSSProperties = { color: "var(--text-secondary)", fontSize: "var(--text-sm)" };

/** One operator's own observed figures at one place, or the reason the gate
 *  withheld them: label, departures observed, on time with its interval,
 *  mean delay and coverage. */
export function ObservedRow({
  label,
  seen,
  comparability,
}: {
  label: string;
  seen: OperatorObserved;
  comparability: ComparabilityThresholds;
}) {
  const { t } = useTranslation();
  const coverage = seen.coverage_pct == null ? EM_DASH : `${fixedTenth(seen.coverage_pct)}%`;
  if (!seen.shown) {
    // The bounds are withheld with the figure; the width the gate judged is not.
    const why =
      seen.reason === "ci_wide"
        ? t("network.unranked_reason.ci_wide", {
            half: seen.ci_half_width == null ? EM_DASH : fixedTenth(seen.ci_half_width),
            max: formatNumber(comparability.max_ci_half_width_pp),
          })
        : unrankedReason(
            {
              comparable_reason: seen.reason,
              coverage_pct: seen.coverage_pct,
              coverage_planned_trips: seen.coverage_planned_trips,
              planned_trips: seen.planned_trips,
              ci_low: seen.ci_low,
              ci_high: seen.ci_high,
              clamp_pct: seen.clamp_pct,
              delivered_missing: seen.delivered_missing,
            },
            comparability,
            t,
          );
    return (
      <tr>
        <td style={td()}>{label}</td>
        <td style={td({ align: "right" })}>{formatNumber(seen.samples)}</td>
        <td colSpan={2} style={{ ...td(), ...MUTED }}>
          {t("places.observed.withheld", { why: why ?? EM_DASH })}
        </td>
        <td style={td({ align: "right" })}>{coverage}</td>
      </tr>
    );
  }
  const interval =
    seen.ci_low == null || seen.ci_high == null
      ? ""
      : ` ${t("places.observed.interval", { low: fixedTenth(seen.ci_low), high: fixedTenth(seen.ci_high) })}`;
  return (
    <tr>
      <td style={td()}>{label}</td>
      <td style={td({ align: "right" })}>{formatNumber(seen.samples)}</td>
      <td style={td({ align: "right" })}>
        {seen.on_time_pct == null ? EM_DASH : `${fixedTenth(seen.on_time_pct)}%`}
        <span className="focus-muted">{interval}</span>
      </td>
      <td style={td({ align: "right" })}>{formatMinutes(seen.avg_delay_min)}</td>
      <td style={td({ align: "right" })}>{coverage}</td>
    </tr>
  );
}
