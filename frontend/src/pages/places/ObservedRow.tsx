import type { CSSProperties, ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { ComparabilityThresholds } from "../../api/types";
import { td } from "../../components/tableStyles";
import { observedFigures } from "./observedFigures";
import type { OperatorObserved } from "./placesApi";
// The interval's muted style; a direct navigation to a page using this row
// loads no other chunk that brings it.
import "../../styles/focusedAnalysis.css";

const MUTED: CSSProperties = { color: "var(--text-secondary)", fontSize: "var(--text-sm)" };

/** One operator's observed figures at one place, or the reason the gate
 *  withheld them: label, departures observed, on time with its interval,
 *  mean delay and coverage. */
export function ObservedRow({
  label,
  seen,
  comparability,
}: {
  label: ReactNode;
  seen: OperatorObserved;
  comparability: ComparabilityThresholds;
}) {
  const { t } = useTranslation();
  const figures = observedFigures(seen, comparability, t);
  if (!seen.shown) {
    return (
      <tr>
        <td style={td()}>{label}</td>
        <td style={td({ align: "right" })}>{figures.samples}</td>
        <td colSpan={2} style={{ ...td(), ...MUTED }}>
          {figures.withheld}
        </td>
        <td style={td({ align: "right" })}>{figures.coverage}</td>
      </tr>
    );
  }
  return (
    <tr>
      <td style={td()}>{label}</td>
      <td style={td({ align: "right" })}>{figures.samples}</td>
      <td style={td({ align: "right" })}>
        {figures.onTime}
        <span className="focus-muted">{figures.interval}</span>
      </td>
      <td style={td({ align: "right" })}>{figures.delay}</td>
      <td style={td({ align: "right" })}>{figures.coverage}</td>
    </tr>
  );
}
