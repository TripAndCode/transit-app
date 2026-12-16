import type { CSSProperties, ReactNode } from "react";
import { Link } from "react-router-dom";
import type { TFunction } from "i18next";
import type { CardConditions, DefinitionMeta, ToolResult, TrendDay } from "../../api/types";
import { DailyChart, type TrendGranularity } from "../../components/charts/DailyChart";
import { formatNumber } from "../../utils/format";
import { serviceValueLabel } from "../../utils/filterValueLabels";
import { cardHome, type CardHome } from "./cardHome";
import { buildNextStepChips, type NextStepAction } from "./nextStepChips";
import { MAX_STAGGER, rankedBarColor, rankedBarColumn, rankedBarShares } from "./rankedBars";
import { resultScopeSentence } from "./resultScope";
import { SHARED_TABLE } from "../../components/tableStyles";
import "./rankedBars.css";
import "./evidenceCard.css";

type Conditions = CardConditions | null;

/** Render a tool result as a table / key-value list / chart, falling back to
 *  plain text for empty or text-kind results. Table/kv/series results are
 *  wrapped in the Ask evidence card: the chart/table first, a one-sentence
 *  summary, the scope sentence that says how much data it rests on and under
 *  which definition, then what to look at next. Where the figure came from
 *  (path, aggregation, recorded arguments) is the investigation's provenance
 *  disclosure, not the card's. */
export function RichResult({
  result,
  fallbackText,
  formatRoute,
  t,
  tool,
  args,
  conditions,
  definition,
  onChip,
  agencyId = null,
}: {
  result: ToolResult;
  fallbackText: string;
  formatRoute: (rc: string | null | undefined) => string;
  t: TFunction;
  tool: string | null;
  args: Record<string, unknown> | null;
  conditions?: Conditions;
  definition?: DefinitionMeta | null;
  onChip?: (action: NextStepAction) => void;
  /** The agency the card was answered for: with it, the card links to the
   *  screen that answers its question in full. */
  agencyId?: number | null;
}) {
  if (result.kind === "table" && result.rows && result.columns) {
    return (
      <EvidenceCard result={result} tool={tool} args={args} conditions={conditions} definition={definition} onChip={onChip} agencyId={agencyId} t={t}>
        <ResultTable result={result} formatRoute={formatRoute} t={t} />
      </EvidenceCard>
    );
  }

  if (result.kind === "kv" && result.pairs) {
    return (
      <EvidenceCard result={result} tool={tool} args={args} conditions={conditions} definition={definition} onChip={onChip} agencyId={agencyId} t={t}>
        <table style={{ borderCollapse: "collapse", fontSize: 14 }}>
          <tbody>
            {(result.pairs as [string, unknown][]).map(([k, v], i) => (
              <tr key={i}>
                <td style={{ padding: "4px 12px 4px 0", color: "var(--text-secondary)" }}>{k}</td>
                <td style={{ padding: "4px 0" }}>{String(v)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </EvidenceCard>
    );
  }

  if (result.kind === "series" && result.series && (result.series as unknown[]).length > 0) {
    return (
      <EvidenceCard result={result} tool={tool} args={args} conditions={conditions} definition={definition} onChip={onChip} agencyId={agencyId} t={t}>
        <DailyChart days={result.series as TrendDay[]} granularity={seriesGranularity(args)} height={200} brushable={false} routeName={formatRoute} />
      </EvidenceCard>
    );
  }

  // empty, text, or series with no points → plain text, no evidence chrome
  return <span style={{ whiteSpace: "pre-wrap" }}>{fallbackText}</span>;
}

/** The bucket width the series was requested at; the tool defaults to days. */
function seriesGranularity(args: Record<string, unknown> | null): TrendGranularity {
  const g = args?.granularity;
  return g === "week" || g === "month" ? g : "day";
}

function ResultTable({
  result,
  formatRoute,
  t,
}: {
  result: ToolResult;
  formatRoute: (rc: string | null | undefined) => string;
  t: TFunction;
}) {
  const cols = result.columns!;
  const rows = result.rows!;
  const routeIdx = cols.findIndex((c) => c === "route_code");
  const serviceTypeIdx = cols.findIndex((c) => c === "service_type");
  // The on-time tools' trailing `low_confidence` column is a caveat flag
  // (95% Wilson interval too wide to trust the percentage — see
  // pipeline/stats.py), not a plain value; render a short marker only
  // when true rather than the raw "true"/"false".
  const lowConfIdx = cols.findIndex((c) => c === "low_confidence");
  const visibleRows = rows.slice(0, 50);
  // Which tables get a ranked bar, and why: see ./rankedBars.ts.
  const barColumn = rankedBarColumn(cols);
  const barShares = barColumn ? rankedBarShares(visibleRows.map((row) => (row as unknown[])[barColumn.index])) : [];
  return (
    <div style={{ overflowX: "auto" }}>
      {/* The element style is the shared one. The cells are not: this table
          is a compact inline result inside an answer, so its headers stay
          sentence-case and tighter than the uppercase `th()` every page-level
          table uses. */}
      <table style={SHARED_TABLE}>
        <thead>
          <tr style={{ background: "var(--bg-soft)" }}>
            {cols.map((c) => (
              <th
                key={c}
                style={{
                  padding: "6px 10px",
                  textAlign: "left",
                  color: "var(--text-secondary)",
                  fontWeight: 500,
                }}
              >
                {t(`ask.col.${c}`, { defaultValue: c })}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {visibleRows.map((row, i) => (
            <tr key={i} style={{ borderTop: "1px solid var(--border-soft)" }}>
              {(row as unknown[]).map((cell, j) => {
                const text =
                  j === routeIdx
                    ? formatRoute(cell as string)
                    : j === serviceTypeIdx && cell != null
                      ? serviceValueLabel(String(cell), t)
                      : j === lowConfIdx
                        ? cell
                          ? t("ask.low_confidence_mark")
                          : ""
                        : cell == null
                          ? "—"
                          : typeof cell === "number"
                            ? formatNumber(cell)
                            : String(cell);
                const isBarColumn = barColumn != null && j === barColumn.index;
                return (
                  <td key={j} style={{ padding: "6px 10px" }}>
                    {isBarColumn ? (
                      <span className="ask-rank-bar-cell">
                        <span className="ask-rank-bar-track" aria-hidden="true">
                          <span
                            className="ask-rank-bar-fill"
                            style={
                              {
                                width: `${barShares[i] * 100}%`,
                                "--stagger": Math.min(i, MAX_STAGGER),
                                background: rankedBarColor(barColumn!.kind),
                              } as CSSProperties
                            }
                          />
                        </span>
                        {text}
                      </span>
                    ) : (
                      text
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > 50 && (
        <div style={{ fontSize: 12, color: "var(--text-tertiary)", marginTop: 6 }}>
          {t("ask.more_rows", { count: rows.length - 50 })}
        </div>
      )}
    </div>
  );
}

export function EvidenceCard({
  result,
  tool,
  args,
  conditions,
  definition,
  onChip,
  agencyId,
  t,
  children,
}: {
  result: ToolResult;
  tool: string | null;
  args: Record<string, unknown> | null;
  conditions?: Conditions;
  definition?: DefinitionMeta | null;
  onChip?: (action: NextStepAction) => void;
  agencyId: number | null;
  t: TFunction;
  children: ReactNode;
}) {
  const chips = buildNextStepChips({ tool, args: args ?? null, conditions: conditions ?? null, t });
  const home = agencyId != null ? cardHome(agencyId, tool, args, conditions) : null;
  const scope = resultScopeSentence({ result, definition }, t);

  return (
    <div className="ask-evidence-card">
      {children}

      <div style={{ marginTop: 8, fontFamily: "var(--font-display)", fontSize: "var(--text-base)" }}>
        {result.summary}
      </div>

      {scope && <p className="ask-evidence-scope">{scope}</p>}

      {(chips.length > 0 || home) && (
        <div className="ask-evidence-next">
          <h3>{t("ask.evidence.next_heading")}</h3>
          {chips.length > 0 && (
            <div className="ask-evidence-chips">
              {chips.map((chip) => (
                <button key={chip.id} type="button" className="ask-evidence-chip" onClick={() => onChip?.(chip.action)}>
                  {chip.label}
                </button>
              ))}
            </div>
          )}
          {home && (
            <Link className="ask-evidence-home" to={home.href}>
              {homeLabel(home, t)}
            </Link>
          )}
        </div>
      )}
    </div>
  );
}

function homeLabel(home: CardHome, t: TFunction): string {
  switch (home.screen) {
    case "time":
      return t("ask.evidence.open_daily_trend");
    case "route":
      return t("ask.evidence.open_route_page");
    case "route_stops":
      return t("ask.evidence.open_route_stops");
    default:
      return t("ask.evidence.open_home", { screen: t(`nav.${home.screen}`) });
  }
}
