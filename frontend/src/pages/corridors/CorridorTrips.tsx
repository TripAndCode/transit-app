import type { CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import type { ComparabilityThresholds } from "../../api/types";
import { DefinitionMetaBlock } from "../../components/DefinitionMetaBlock";
import { ErrorBanner } from "../../components/ErrorBanner";
import { SHARED_TABLE, td, th } from "../../components/tableStyles";
import { formatDateRange, formatNumber } from "../../utils/format";
import { observedFigures } from "../places/observedFigures";
import { useCorridorTrips, type CorridorTripOperator } from "./corridorsApi";
// The interval's muted style, as on the place row.
import "../../styles/focusedAnalysis.css";

const MUTED: CSSProperties = { color: "var(--text-secondary)", fontSize: "var(--text-sm)" };
const FIGURE_COLUMNS = 4;

/** Each operator's trips along the corridor over the period: for each trip on
 *  each day, the share of its departures at the corridor's places that were
 *  on time, averaged over those trip-days. Side by side, by operator name,
 *  never pooled and never ranked. */
export function CorridorTrips({ corridorId, from, to }: { corridorId: string; from: string; to: string }) {
  const { t } = useTranslation();
  const query = useCorridorTrips(corridorId, from, to);
  const data = query.data;
  return (
    <section aria-labelledby="corridor-trips" style={{ display: "flex", flexDirection: "column", gap: 8, marginTop: 20 }}>
      <h2 id="corridor-trips">{t("corridors.trips.title")}</h2>
      {query.error ? <ErrorBanner error={query.error} onRetry={() => void query.refetch()} /> : null}
      {data && data.operators.length === 0 && <p style={MUTED}>{t("corridors.trips.none")}</p>}
      {data && data.operators.length > 0 && (
        <table style={SHARED_TABLE}>
          <caption style={{ ...MUTED, textAlign: "left", paddingBottom: 4 }}>
            {t("corridors.trips.caption", { range: formatDateRange(data.from, data.to) })}
          </caption>
          <thead>
            <tr>
              <th style={th()}>{t("places.observed.col_operator")}</th>
              <th style={th({ align: "right" })}>{t("corridors.trips.col_trip_days")}</th>
              <th style={th({ align: "right" })}>{t("corridors.trips.col_on_time")}</th>
              <th style={th({ align: "right" })}>{t("places.observed.col_samples")}</th>
              <th style={th({ align: "right" })}>{t("places.observed.col_coverage")}</th>
            </tr>
          </thead>
          <tbody>
            {data.operators.map((o) => (
              <TripRow key={o.agency_id} operator={o} comparability={data.comparability} />
            ))}
          </tbody>
        </table>
      )}
      {data && <p style={MUTED}>{t("corridors.trips.note", { places: data.min_consecutive_places })}</p>}
      <p style={MUTED}>{t("corridors.trips.coverage_note")}</p>
      <p style={MUTED}>{t("places.observed.not_pooled")}</p>
      {data?.operators
        .filter((o) => o.definition != null)
        .map((o) => (
          <details key={o.agency_id} style={MUTED}>
            <summary>{t("places.observed.definition", { name: o.agency_name })}</summary>
            {o.definition && <DefinitionMetaBlock definition={o.definition} />}
          </details>
        ))}
    </section>
  );
}

function TripRow({ operator: o, comparability }: { operator: CorridorTripOperator; comparability: ComparabilityThresholds }) {
  const { t } = useTranslation();
  const seen = o.observed;
  if (o.status !== "ok" || seen == null) {
    return (
      <tr>
        <td style={td()}>{o.agency_name}</td>
        <td colSpan={FIGURE_COLUMNS} style={{ ...td(), ...MUTED }}>
          {t(`corridors.trips.status.${o.status}`)}
        </td>
      </tr>
    );
  }
  const figures = observedFigures(seen, comparability, t);
  return (
    <tr>
      <td style={td()}>{o.agency_name}</td>
      <td style={td({ align: "right" })}>{figures.samples}</td>
      {figures.withheld != null ? (
        <td style={{ ...td(), ...MUTED }}>{figures.withheld}</td>
      ) : (
        <td style={td({ align: "right" })}>
          {figures.onTime}
          <span className="focus-muted">{figures.interval}</span>
        </td>
      )}
      <td style={td({ align: "right" })}>{formatNumber(seen.calls)}</td>
      <td style={td({ align: "right" })}>{figures.coverage}</td>
    </tr>
  );
}
