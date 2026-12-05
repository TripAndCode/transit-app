import { useState, type CSSProperties, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router-dom";
import { useAgencyId } from "../../api/useAgencyId";
import { useRouteNames } from "../../api/useRouteNames";
import { routeHref } from "../../routes/destinations";
import { serviceValueLabel, type LabelT } from "../../utils/filterValueLabels";
import { fixedTenth, formatNumber } from "../../utils/format";
import { FEW_DATA_MIN_SAMPLES, isFewData } from "../fewData";
import { FewDataMark } from "../FewDataMark";
import { ReportTable } from "../ReportTable";
import { RouteLabel } from "../RouteLabel";
import { Tooltip } from "../Tooltip";
import {
  COMPARE_ROWS_SHOWN,
  PERIODS,
  axisShare,
  compareAxis,
  gapVerdict,
  orderRows,
  parseCompareRows,
  type CompareRow,
  type Period,
} from "./compareBarMath";
import "./compareBars.css";

/** A share as a percentage rounded to 0.01, so the style carries no float noise. */
function pct(share: number | null): number | null {
  return share == null ? null : Math.round(share * 10000) / 100;
}

type View = "chart" | "table";
type Axis = ReturnType<typeof compareAxis>;

/** The compare report splits days by the agency's day types, so each side
 *  reads as the service value naming it. */
function periodLabel(period: Period, t: LabelT): string {
  return serviceValueLabel(period === "weekday" ? "平日" : "土日祝", t); // i18n-ignore: query contract
}

/** One side's mark: a filled circle for the weekday, a diamond for the
 *  weekend/holiday, so the two read apart without their colours. */
function Mark({ period }: { period: Period }) {
  return <i aria-hidden="true" className={`compare-dumbbell__mark compare-dumbbell__mark--${period}`} data-shape={period === "weekday" ? "circle" : "diamond"} />;
}

function sideSummary(period: Period, row: CompareRow, t: LabelT): string {
  const value = row[period];
  const samples = row[period === "weekday" ? "weekday_n" : "weekend_n"];
  return t("compare.bars.tip_side", {
    side: periodLabel(period, t),
    minutes: value == null ? "—" : fixedTenth(value),
    samples: samples == null ? "—" : formatNumber(samples),
  });
}

function isThin(row: CompareRow): boolean {
  return isFewData(row.weekday_n, FEW_DATA_MIN_SAMPLES) || isFewData(row.weekend_n, FEW_DATA_MIN_SAMPLES);
}

function Gap({ row }: { row: CompareRow }) {
  const { t } = useTranslation();
  const verdict = gapVerdict(row);
  if (verdict == null) return <>—</>;
  if (verdict.later == null) return <>{t("compare.bars.gap_even")}</>;
  return <>{t("compare.bars.gap", { minutes: fixedTenth(verdict.minutes), side: periodLabel(verdict.later, t) })}</>;
}

function Row({ row, axis, agencyId, search, names }: {
  row: CompareRow;
  axis: Axis;
  agencyId: number | null;
  search: string;
  names: ReturnType<typeof useRouteNames>;
}) {
  const { t } = useTranslation();
  const label = <RouteLabel code={row.route_code} names={names} />;
  const shares = PERIODS.map((p) => pct(axisShare(row[p], axis)));
  const present = shares.filter((s): s is number => s != null);
  const summary = PERIODS.map((p) => sideSummary(p, row, t)).join(" · ");
  const thin = isThin(row);
  return (
    <Tooltip label={`${names.format(row.route_code)}: ${summary}`}>
      <div role="listitem" className="compare-row" data-testid="compare-row" data-route={row.route_code}>
        <span className="compare-row__route">{agencyId != null ? <Link to={routeHref(agencyId, row.route_code, search)}>{label}</Link> : label}</span>
        <span className="compare-row__plot" aria-hidden="true">
          {axis.ticks.map((tick) => (
            <i key={tick} className="compare-row__grid" style={{ left: `${pct(axisShare(tick, axis))}%` }} />
          ))}
          {present.length === 2 && (
            <i
              className="compare-dumbbell__line"
              data-testid="compare-line"
              style={{ left: `${Math.min(...present)}%`, width: `${Math.round((Math.max(...present) - Math.min(...present)) * 100) / 100}%` }}
            />
          )}
          {PERIODS.map((p, i) => {
            const share = shares[i];
            return share == null ? null : (
              <span key={p} className="compare-dumbbell__dot" style={{ "--bar-share": String(Math.round(share * 100) / 10000) } as CSSProperties}>
                <Mark period={p} />
              </span>
            );
          })}
        </span>
        <span className="compare-row__gap num" data-testid="compare-gap">
          <Gap row={row} />
          {thin && <FewDataMark figure={row.weekday ?? row.weekend} samples={Math.min(row.weekday_n ?? Infinity, row.weekend_n ?? Infinity)} />}
        </span>
        <span className="compare-bars__sr">{summary}</span>
      </div>
    </Tooltip>
  );
}

/** The rest of the list, folded until asked for. Keyed by the list's scope in
 *  the parent, so a different list starts folded again. */
function Fold({ count, label, children }: { count: number; label: string; children: ReactNode }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="btn btn--secondary btn--sm compare-bars__fold" aria-expanded={open} onClick={() => setOpen(!open)}>
        {t("compare.bars.fold", { count })}
      </button>
      {open && (
        <div className="compare-bars__list" role="list" aria-label={label}>
          {children}
        </div>
      )}
    </>
  );
}

/**
 * The compare report as one dumbbell per route on a shared minutes axis: a
 * circle for the weekday mean and a diamond for the weekend/holiday mean,
 * joined by a line, with the difference as one figure at the row end. Routes
 * are ranked by the printed gap, the report's subject, and the first
 * `COMPARE_ROWS_SHOWN` are listed; the rest fold behind a disclosure. The
 * table view lists every route's figures. Hovering a row shows both means
 * and the observations each rests on.
 *
 * `resetKey` names the list (its scope): a different list starts folded.
 */
export function CompareBars({ rows, resetKey }: { rows: readonly unknown[][]; resetKey: string }) {
  const { t } = useTranslation();
  const id = useAgencyId();
  const names = useRouteNames(id);
  const { search } = useLocation();
  const [view, setView] = useState<View>("chart");
  const parsed = parseCompareRows(rows);
  const ordered = orderRows(parsed);
  const axis = compareAxis(parsed);
  const shown = ordered.slice(0, COMPARE_ROWS_SHOWN);
  const folded = ordered.slice(COMPARE_ROWS_SHOWN);
  const listLabel = t("compare.bars.aria", { min: Number(fixedTenth(axis.low)), max: Number(fixedTenth(axis.high)) });
  const line = (row: CompareRow) => <Row key={row.route_code} row={row} axis={axis} agencyId={id} search={search} names={names} />;
  // The table's schema has no count columns, so the gap cell carries the
  // chart's few-data mark, with both sides' observations behind it.
  const fewDataCaveat = (raw: unknown[]) => {
    const [row] = parseCompareRows([raw]);
    return isThin(row) ? { mark: t("reports.confidence_low_mark"), tip: PERIODS.map((p) => sideSummary(p, row, t)).join(" · ") } : undefined;
  };

  return (
    <div className="compare-bars">
      <div className="compare-bars__head">
        <div className="compare-bars__seg" role="group" aria-label={t("compare.bars.view_label")}>
          {(["chart", "table"] as const).map((v) => (
            <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)}>
              {t(`compare.bars.view_${v}`)}
            </button>
          ))}
        </div>
      </div>
      {view === "table" ? (
        <ReportTable reportType="compare_ranking" rows={rows as unknown[][]} cellMarks={{ 3: fewDataCaveat }} showStatistics={false} />
      ) : (
        <>
          <div className="compare-bars__legend" data-testid="compare-bars-legend">
            {PERIODS.map((p) => (
              <span key={p} className="compare-bars__legend-item">
                <Mark period={p} />
                {periodLabel(p, t)}
              </span>
            ))}
          </div>
          <div className="compare-row compare-row--axis" data-testid="compare-axis" aria-hidden="true">
            <span className="compare-row__axis-title">{t("compare.bars.axis_title")}</span>
            <span className="compare-row__plot compare-row__plot--axis">
              {axis.ticks.map((tick) => (
                <span key={tick} className="compare-row__tick num" style={{ left: `${pct(axisShare(tick, axis))}%` }}>
                  {Number(fixedTenth(tick))}
                </span>
              ))}
            </span>
            <span className="compare-row__gap">{t("compare.bars.col_gap")}</span>
          </div>
          <div className="compare-bars__list" role="list" aria-label={listLabel}>
            {shown.map(line)}
          </div>
          {folded.length > 0 && (
            <Fold key={resetKey} count={folded.length} label={listLabel}>
              {folded.map(line)}
            </Fold>
          )}
        </>
      )}
    </div>
  );
}
