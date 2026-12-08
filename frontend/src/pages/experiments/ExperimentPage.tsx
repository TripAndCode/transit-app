import type { CSSProperties, ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useUrlState } from "../../api/useUrlState";
import type { ComparabilityThresholds } from "../../api/types";
import { DefinitionMetaBlock } from "../../components/DefinitionMetaBlock";
import { ErrorBanner } from "../../components/ErrorBanner";
import { ExportMenu } from "../../components/ExportMenu";
import { XlsxLink } from "../../components/analysis/CsvLink";
import { apiUrl } from "../../api/client";
import { SHARED_TABLE, td, th } from "../../components/tableStyles";
import { PageHeader } from "../../components/ui/PageHeader";
import { fixedTenth, formatDate, formatDateRange, formatNumber } from "../../utils/format";
import { placeHref } from "../places/placesApi";
import {
  DIFFERENCES,
  METRICS,
  differenceText,
  experimentRouteName,
  shownFigure,
  unknownGapParts,
  withheldReason,
  type Metric,
} from "./experimentModel";
import {
  PRESETS,
  experimentWorkbookPath,
  useExperiment,
  type ExperimentCell,
  type ExperimentOperator,
  type ExperimentPeriod,
  type ExperimentResponse,
  type PeriodKey,
  type Preset,
} from "./experimentsApi";
import "./experiment.css";

const MUTED: CSSProperties = { color: "var(--text-secondary)", fontSize: "var(--text-sm)" };
const SECTION: CSSProperties = { display: "flex", flexDirection: "column", gap: 6, marginTop: 16 };

/** One 実証運行 evaluated: each treated and control route before, during and
 *  after the experiment, side by side per operator with its own gate and
 *  method, the treated-minus-control change where it may be drawn, and the
 *  gap time at its hub. Laid out to print on one page. */
export function ExperimentPage() {
  const { t } = useTranslation();
  const { experimentId = "" } = useParams();
  const [preset, setPreset] = useUrlState<Preset>("preset", "standard_m1_p5", PRESETS);
  const query = useExperiment(experimentId, preset);
  const experiment = query.data;
  return (
    <div className="experiment-page focus-page">
      <PageHeader
        eyebrow={t("experiments.eyebrow")}
        title={experiment ? experiment.name : t("experiments.title")}
        subtitle={
          experiment ? t("experiments.subtitle", { range: formatDateRange(experiment.start_date, experiment.end_date) }) : undefined
        }
      />
      <div className="experiment-controls print-hide">
        <Link to="/experiments">{t("experiments.list_link")}</Link>
        <label>
          {t("experiments.preset_label")}{" "}
          <select value={preset} onChange={(e) => setPreset(e.target.value as Preset)}>
            {PRESETS.map((p) => (
              <option key={p} value={p}>
                {t(`definitionMeta.preset.${p}`)}
              </option>
            ))}
          </select>
        </label>
        <XlsxLink href={apiUrl(experimentWorkbookPath(experimentId, preset))} />
        <ExportMenu csv={null} />
      </div>
      {query.error ? <ErrorBanner error={query.error} onRetry={() => void query.refetch()} /> : null}
      {experiment && (
        <>
          <Periods experiment={experiment} />
          {experiment.operators.map((operator) => (
            <OperatorTable key={operator.agency_id} experiment={experiment} operator={operator} />
          ))}
          <Differences experiment={experiment} />
          <Hub experiment={experiment} />
          <Footnotes experiment={experiment} />
        </>
      )}
    </div>
  );
}

function periodLabel(period: ExperimentPeriod, t: (key: string) => string): string {
  return t(`experiments.period.${period.key}`);
}

function Periods({ experiment }: { experiment: ExperimentResponse }) {
  const { t } = useTranslation();
  return (
    <section aria-labelledby="experiment-periods" style={SECTION}>
      <h2 id="experiment-periods">{t("experiments.periods_title")}</h2>
      <ul style={{ ...MUTED, margin: 0, paddingInlineStart: 18 }}>
        {experiment.periods.map((p) => (
          <li key={p.key}>
            {t("experiments.period_line", {
              period: periodLabel(p, t),
              range: formatDateRange(p.from, p.requested_to),
              days: p.days,
            })}
            {p.status === "partial" && ` ${t("experiments.status.partial", { to: formatDate(p.to) })}`}
            {p.status === "not_started" && ` ${t("experiments.status.not_started")}`}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Figure({ cell, metric, limits }: { cell: ExperimentCell | null | undefined; metric: Metric; limits: ComparabilityThresholds }) {
  const { t } = useTranslation();
  if (cell == null) return <span style={MUTED}>{t("experiments.status.not_started_short")}</span>;
  const shown = shownFigure(cell, metric);
  if (shown == null) {
    return (
      <span className="experiment-withheld">
        {t("experiments.not_comparable")}
        <span className="experiment-reason">{withheldReason(cell, metric, limits, t)}</span>
      </span>
    );
  }
  return (
    <span>
      {shown.value}
      {shown.interval && <span className="experiment-interval"> {t("places.observed.interval", shown.interval)}</span>}
    </span>
  );
}

function OperatorTable({ experiment, operator }: { experiment: ExperimentResponse; operator: ExperimentOperator }) {
  const { t } = useTranslation();
  const operatorId = operator.agency_id;
  const periods = experiment.periods;
  return (
    <section aria-labelledby={`experiment-operator-${operatorId}`} style={SECTION}>
      <h2 id={`experiment-operator-${operatorId}`}>{t("experiments.operator_title", { name: operator.agency_name })}</h2>
      <table style={SHARED_TABLE} className="experiment-table">
        <thead>
          <tr>
            <th style={th()}>{t("experiments.col_route")}</th>
            <th style={th()}>{t("experiments.col_metric")}</th>
            {periods.map((p) => (
              <th key={p.key} style={th({ align: "right" })}>
                {periodLabel(p, t)}
              </th>
            ))}
          </tr>
        </thead>
        {operator.routes.map((route) => (
          <tbody key={route.route_code}>
            {METRICS.map((metric, i) => (
              <tr key={metric}>
                {i === 0 && (
                  <th scope="rowgroup" rowSpan={METRICS.length} style={{ ...th(), textAlign: "left", verticalAlign: "top" }}>
                    {experimentRouteName(route)}
                    <span className="experiment-role"> {t(`experiments.role.${route.role}`)}</span>
                  </th>
                )}
                <td style={td()}>{t(`experiments.metric.${metric}`)}</td>
                {periods.map((p) => (
                  <td key={p.key} style={td({ align: "right" })}>
                    <Figure cell={route.cells[p.key]} metric={metric} limits={experiment.comparability} />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        ))}
      </table>
      <p style={MUTED}>
        {t("experiments.samples_line", {
          items: operator.routes
            .map((r) =>
              t("experiments.samples_item", {
                route: experimentRouteName(r),
                counts: periods
                  .map((p) => {
                    const cell = r.cells[p.key];
                    return cell == null ? null : `${periodLabel(p, t)} ${formatNumber(cell.samples)}`;
                  })
                  .filter((part): part is string => part != null)
                  .join(t("places.list_separator")),
              }),
            )
            .join(t("experiments.item_separator")),
        })}
      </p>
    </section>
  );
}

function routeName(experiment: ExperimentResponse, ref: { agency_id: number; route_code: string }): string {
  const operator = experiment.operators.find((o) => o.agency_id === ref.agency_id);
  const route = operator?.routes.find((r) => r.route_code === ref.route_code);
  return `${operator?.agency_name ?? ""} ${route ? experimentRouteName(route) : ref.route_code}`.trim();
}

function Differences({ experiment }: { experiment: ExperimentResponse }) {
  const { t } = useTranslation();
  const later = experiment.periods.filter((p) => p.key !== "pre");
  if (experiment.pairs.length === 0) {
    return (
      <section aria-labelledby="experiment-differences" style={SECTION}>
        <h2 id="experiment-differences">{t("experiments.differences_title")}</h2>
        <p style={MUTED}>{t("experiments.no_control")}</p>
      </section>
    );
  }
  return (
    <section aria-labelledby="experiment-differences" style={SECTION}>
      <h2 id="experiment-differences">{t("experiments.differences_title")}</h2>
      <table style={SHARED_TABLE} className="experiment-table">
        <thead>
          <tr>
            <th style={th()}>{t("experiments.col_pair")}</th>
            <th style={th()}>{t("experiments.col_metric")}</th>
            {later.map((p) => (
              <th key={p.key} style={th({ align: "right" })}>
                {t("experiments.since_pre", { period: periodLabel(p, t) })}
              </th>
            ))}
          </tr>
        </thead>
        {experiment.pairs.map((pair) => (
          <tbody key={`${pair.treated.agency_id}:${pair.treated.route_code}:${pair.control.agency_id}:${pair.control.route_code}`}>
            {DIFFERENCES.map((name, i) => (
              <tr key={name}>
                {i === 0 && (
                  <th scope="rowgroup" rowSpan={DIFFERENCES.length} style={{ ...th(), textAlign: "left", verticalAlign: "top" }}>
                    {t("experiments.pair", { treated: routeName(experiment, pair.treated), control: routeName(experiment, pair.control) })}
                  </th>
                )}
                <td style={td()}>{t(`experiments.difference.${name}`)}</td>
                {later.map((p) => {
                  const diff = pair.differences[p.key as PeriodKey]?.[name];
                  const text = diff == null ? null : differenceText(diff);
                  return (
                    <td key={p.key} style={td({ align: "right" })}>
                      {text == null ? (
                        <span className="experiment-withheld">
                          {t(`experiments.no_difference.${diff?.reason ?? "period_missing"}`, { days: experiment.min_interval_days })}
                        </span>
                      ) : (
                        <span>
                          {text.value}
                          {text.interval && <span className="experiment-interval"> {t("places.observed.interval", text.interval)}</span>}
                        </span>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        ))}
      </table>
      {experiment.pairs.some((p) => !p.same_operator) && <p style={MUTED}>{t("experiments.cross_operator_note")}</p>}
      <p style={MUTED}>{t("experiments.difference_note")}</p>
    </section>
  );
}

function Hub({ experiment }: { experiment: ExperimentResponse }) {
  const { t } = useTranslation();
  const hub = experiment.hub;
  const band = { from: experiment.from_hour, to: experiment.to_hour, min: experiment.gap_threshold_min };
  let body: ReactNode;
  if (hub == null) {
    body = <p style={MUTED}>{t("experiments.hub_none")}</p>;
  } else {
    body = (
      <>
        <p style={MUTED}>
          {hub.place_id ? <Link to={placeHref(hub.place_id, {})}>{hub.name ?? t("places.unnamed")}</Link> : t("experiments.hub_lost")}
        </p>
        <ul style={{ margin: 0, paddingInlineStart: 18, fontSize: "var(--text-sm)" }}>
          {experiment.periods.map((p) => {
            const cell = hub.cells[p.key];
            let text: string;
            if (cell == null) text = t("experiments.status.not_started_short");
            else if (cell.gap_hours_per_day == null) {
              text = t("experiments.gap_unknown", {
                days: cell.days,
                reasons: unknownGapParts(cell.unknown_days)
                  .map(({ reason, count }) => t(`experiments.gap_unknown_reason.${reason}`, { count }))
                  .join(t("places.list_separator")),
              });
            } else text = t("experiments.gap_value", { hours: cell.gap_hours_per_day.toFixed(2), days: cell.days });
            return <li key={p.key}>{t("experiments.gap_line", { period: periodLabel(p, t), text })}</li>;
          })}
        </ul>
      </>
    );
  }
  return (
    <section aria-labelledby="experiment-hub" style={SECTION}>
      <h2 id="experiment-hub">{t("experiments.hub_title")}</h2>
      {body}
      <p style={MUTED}>{t("experiments.gap_note", band)}</p>
    </section>
  );
}

function Footnotes({ experiment }: { experiment: ExperimentResponse }) {
  const { t } = useTranslation();
  const stamped = experiment.operators.filter((o) => o.definition != null);
  // A line every operator's stamp shares (the on-time rule, the dedup rule)
  // prints once; the rest (timetables, build day, completeness) per operator.
  // With one operator every line is its own, and prints once without a name.
  const common =
    stamped.length < 2 ? [] : stamped[0].footnotes.filter((line) => stamped.every((o) => o.footnotes.includes(line)));
  return (
    <section aria-labelledby="experiment-footnotes" style={SECTION} className="experiment-footnotes">
      <h2 id="experiment-footnotes">{t("experiments.footnotes_title")}</h2>
      <p style={MUTED}>
        {t("experiments.footnote_gate", {
          coverage: formatNumber(experiment.comparability.min_coverage_pct),
          half: fixedTenth(experiment.comparability.max_ci_half_width_pp),
          clamp: formatNumber(experiment.comparability.max_clamp_pct),
        })}
      </p>
      <p style={MUTED}>{t("experiments.footnote_intervals", { days: experiment.min_interval_days })}</p>
      <p style={MUTED}>{t("places.observed.not_pooled")}</p>
      {common.length > 0 && <p style={MUTED}>{common.join(t("experiments.item_separator"))}</p>}
      {stamped.map((o) => {
        const own = o.footnotes.filter((line) => !common.includes(line)).join(t("experiments.item_separator"));
        return (
        <div key={o.agency_id} style={MUTED}>
          {own !== "" && (
            <p style={MUTED}>{stamped.length < 2 ? own : t("experiments.footnote_own", { name: o.agency_name, lines: own })}</p>
          )}
          <span className="print-hide">{o.definition && <DefinitionMetaBlock definition={o.definition} />}</span>
        </div>
        );
      })}
    </section>
  );
}
