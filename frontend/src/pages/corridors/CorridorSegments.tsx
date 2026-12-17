import type { CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { BAND_ORDER, type Band } from "../../api/timeBands";
import { useUrlState } from "../../api/useUrlState";
import { ErrorBanner } from "../../components/ErrorBanner";
import { SHARED_TABLE, td, th } from "../../components/tableStyles";
import { buildTimeBandOptions } from "../../components/timeBandOptions";
import { SLOW_ZONE_DAY_TYPES, type SlowZoneDayType } from "../../tabs/segments/slowZonesApi";
import { EM_DASH, formatDate, formatNumber } from "../../utils/format";
import {
  useCorridorSegments,
  type CorridorPoint,
  type CorridorSegmentsResponse,
  type Direction,
  type StretchOperator,
} from "./corridorsApi";

const MUTED: CSSProperties = { color: "var(--text-secondary)", fontSize: "var(--text-sm)" };
const FIELD: CSSProperties = { display: "flex", flexDirection: "column", gap: 2, fontSize: "var(--text-sm)" };
const DIRECTIONS: readonly Direction[] = ["forward", "reverse"];
const FIGURE_COLUMNS = 5;

function seconds(value: number | null): string {
  return value == null ? EM_DASH : formatNumber(Math.round(value));
}

function placeName(points: CorridorPoint[], position: number, t: TFunction): string {
  return points[position]?.name ?? t("places.unnamed");
}

/** Why an operator's stretch has no figure; null when it has one. */
function withheld(o: StretchOperator, data: CorridorSegmentsResponse, t: TFunction): string | null {
  switch (o.status) {
    case "read":
      return null;
    case "too_few_runs":
      return t("corridors.segments.too_few_runs", { runs: o.samples ?? 0, min: data.thresholds.min_samples });
    case "no_runs_newest_week":
      return t("corridors.segments.no_runs_newest_week");
    case "no_observed_runs":
      return t("corridors.segments.no_observed_runs");
    case "no_direct_pair":
      return t("corridors.segments.no_direct_pair");
    case "unavailable":
      return t("corridors.segments.unavailable");
  }
}

/** Each stretch between neighbouring places, each way, with every operator's
 *  running time over the timetable in the newest complete week and how many
 *  weeks it has stayed slow: side by side, by operator name, never pooled
 *  and never ranked. */
export function CorridorSegments({ corridorId }: { corridorId: string }) {
  const { t } = useTranslation();
  const [band, setBand] = useUrlState<Band>("segment_band", "morning", BAND_ORDER);
  const [dayType, setDayType] = useUrlState<SlowZoneDayType>("segment_days", "weekday", SLOW_ZONE_DAY_TYPES);
  const query = useCorridorSegments(corridorId, band, dayType);
  const data = query.data;
  const weeks = data?.weeks ?? [];
  const broken = data?.points.some((p) => p.state === "unresolved" || p.state === "repeated") ?? false;
  return (
    <section aria-labelledby="corridor-segments" style={{ display: "flex", flexDirection: "column", gap: 8, marginTop: 20 }}>
      <h2 id="corridor-segments">{t("corridors.segments.title")}</h2>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "end" }}>
        <label style={FIELD}>
          {t("slow_zones.day_type_label")}
          <select value={dayType} onChange={(e) => setDayType(e.target.value as SlowZoneDayType)}>
            {SLOW_ZONE_DAY_TYPES.map((d) => (
              <option key={d} value={d}>
                {t(`slow_zones.day_type.${d}`)}
              </option>
            ))}
          </select>
        </label>
        <label style={FIELD}>
          {t("slow_zones.band_label")}
          <select value={band} onChange={(e) => setBand(e.target.value as Band)}>
            {buildTimeBandOptions(t)
              .filter((option) => option.value !== "all")
              .map(({ value, label }) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
          </select>
        </label>
      </div>
      <p style={MUTED}>{t("corridors.segments.basis")}</p>
      {query.error ? <ErrorBanner error={query.error} onRetry={() => void query.refetch()} /> : null}
      {data && data.stretches.length === 0 && <p style={MUTED}>{t("corridors.pairs.none")}</p>}
      {data && data.stretches.length > 0 && (
        <table style={SHARED_TABLE}>
          {weeks.length > 0 && (
            <caption style={{ ...MUTED, textAlign: "left", paddingBottom: 4 }}>
              {t("corridors.segments.caption", { week: formatDate(weeks[weeks.length - 1]), weeks: weeks.length })}
            </caption>
          )}
          <thead>
            <tr>
              <th style={th()}>{t("places.observed.col_operator")}</th>
              <th style={th({ align: "right" })}>{t("corridors.segments.col_median")}</th>
              <th style={th({ align: "right" })}>{t("corridors.segments.col_scheduled")}</th>
              <th style={th({ align: "right" })}>{t("slow_zones.col.excess")}</th>
              <th style={th({ align: "right" })}>{t("corridors.segments.col_slow_weeks")}</th>
              <th style={th({ align: "right" })}>{t("corridors.segments.col_runs")}</th>
            </tr>
          </thead>
          {data.stretches.flatMap((stretch) =>
            DIRECTIONS.map((direction) => {
              const [from, to] =
                direction === "forward" ? [stretch.from_position, stretch.to_position] : [stretch.to_position, stretch.from_position];
              const operators = stretch.directions[direction].operators;
              return (
                <tbody key={`${stretch.from_position}:${direction}`}>
                  <tr>
                    <th colSpan={FIGURE_COLUMNS + 1} scope="rowgroup" style={{ ...th(), textAlign: "left" }}>
                      {t("corridors.pairs.option", { from: placeName(data.points, from, t), to: placeName(data.points, to, t) })}
                    </th>
                  </tr>
                  {operators.length === 0 ? (
                    <tr>
                      <td colSpan={FIGURE_COLUMNS + 1} style={{ ...td(), ...MUTED }}>
                        {t("corridors.segments.no_operator")}
                      </td>
                    </tr>
                  ) : (
                    operators.map((o) => <OperatorRow key={o.agency_id} operator={o} data={data} />)
                  )}
                </tbody>
              );
            }),
          )}
        </table>
      )}
      {broken && <p style={MUTED}>{t("corridors.segments.broken")}</p>}
      <details style={MUTED}>
        <summary>{t("corridors.segments.how")}</summary>
        <p>{t("corridors.segments.estimate_note")}</p>
        {data && (
          <p>
            {t("corridors.segments.rule", {
              excess: data.thresholds.excess_sec,
              scheduled: data.thresholds.min_scheduled_sec,
              samples: data.thresholds.min_samples,
              weeks: data.thresholds.min_weeks,
            })}
          </p>
        )}
        <p>{t("corridors.segments.note")}</p>
      </details>
    </section>
  );
}

function OperatorRow({ operator: o, data }: { operator: StretchOperator; data: CorridorSegmentsResponse }) {
  const { t } = useTranslation();
  const reason = withheld(o, data, t);
  return (
    <tr>
      <td style={td()}>{o.agency_name}</td>
      {reason != null ? (
        <td colSpan={FIGURE_COLUMNS} style={{ ...td(), ...MUTED }}>
          {reason}
        </td>
      ) : (
        <>
          <td style={td({ align: "right" })}>{seconds(o.run_p50_sec)}</td>
          <td style={td({ align: "right" })}>{seconds(o.scheduled_run_sec)}</td>
          <td style={td({ align: "right" })}>{seconds(o.excess_sec)}</td>
          <td style={td({ align: "right" })}>
            {o.slow_weeks >= data.thresholds.min_weeks
              ? t("corridors.segments.slow_for_weeks", { weeks: o.slow_weeks })
              : formatNumber(o.slow_weeks)}
          </td>
          <td style={td({ align: "right" })}>{o.samples == null ? EM_DASH : formatNumber(o.samples)}</td>
        </>
      )}
    </tr>
  );
}
