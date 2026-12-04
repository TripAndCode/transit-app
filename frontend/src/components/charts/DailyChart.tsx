import { useRef, useState, type CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { DELAY_THRESHOLDS, delayColor } from "../../styles/tokens";
import { formatDate, formatNumber, formatMinutes, formatShortDate } from "../../utils/format";
import { niceAxis } from "./niceAxis";
import { useScope } from "../../api/scope";
import { useElementWidth } from "../../hooks/useElementWidth";
import { useDrawOn } from "./ChartEnter";
import { ShadedDays, ThresholdBand, VerticalMarker } from "./annotations";
import { brushIndices, brushRange } from "./brush";
import { isoDow, useTrendFocus } from "./trendFocus";
import {
  ANNOTATION_KINDS,
  annotationHover,
  explainingAnnotations,
  explanationNames,
  useHiddenAnnotationKinds,
} from "./chartAnnotations";
import type { Annotation, AnnotationKind, AnnotationsResponse, TrendDay } from "../../api/types";
import "./chartAnnotations.css";

/** The width drawn at until the container has been measured, and wherever
 *  nothing is laid out (tests, a server render). */
const DEFAULT_WIDTH = 760;
/** Narrower than this the plot stops reading as a trend; a container that
 *  narrow scrolls the chart sideways instead of squeezing it further. */
const MIN_WIDTH = 280;
/** The closest two date labels may sit, centre to centre. A "10/23" label at
 *  12px is about 40px wide. */
const MIN_TICK_GAP = 48;

/** Which days carry a date label: every `stride`-th day counted back from the
 *  latest, so the most recent day is always labelled and no two labels sit
 *  closer than MIN_TICK_GAP however narrow the plot is. */
function dateTickIndices(count: number, stepX: number): number[] {
  const stride = Math.max(1, Math.ceil(MIN_TICK_GAP / stepX));
  const indices: number[] = [];
  for (let i = count - 1; i >= 0; i -= stride) indices.unshift(i);
  return indices;
}

/** The width of one bucket in `days`; each entry's `date` is its first day. */
export type TrendGranularity = "day" | "week" | "month";

/** The last day (ISO) of the bucket starting on `date`. */
function bucketEnd(date: string, granularity: TrendGranularity): string {
  if (granularity === "day") return date;
  const start = new Date(`${date}T00:00:00Z`);
  const end =
    granularity === "week"
      ? new Date(start.getTime() + 6 * 86_400_000)
      : new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + 1, 0));
  return end.toISOString().slice(0, 10);
}

/** Height of one annotation lane under the plot, gap included. */
const LANE_STEP = 6;
/** The automatic kind drawn as a full-height rule rather than in a lane: a
 *  new timetable changes what every later day is measured against. */
const RULE_KIND: AnnotationKind = "timetable_version";
/** How many annotations the hover lists before it counts the rest. */
const HOVER_MAX = 4;

type Props = {
  days: TrendDay[];
  /** What one entry of `days` spans. Names the chart, its worst marker and the
   *  tooltip's date so a week or month bucket is not read as a single day. */
  granularity?: TrendGranularity;
  height?: number;
  /** Dated context to draw over the days (holidays, timetable versions,
   *  notes...), each kind switchable by the viewer. */
  annotations?: AnnotationsResponse | null;
  /** Called with a day's date when the viewer clicks it, or presses Enter or
   *  Space on it without a selection. Only set for viewers who may add a note. */
  onPickDay?: (date: string) => void;
  /** The day a note is being written for, washed so it stays visible. */
  pickedDay?: string | null;
  /** Whether dragging across the plot rewrites the shared date range. Off for
   *  embeds (an Ask answer card) where the chart illustrates one reply rather
   *  than driving the page's filters. */
  brushable?: boolean;
  /** A worst route's name in the tooltip, from the caller's route labels.
   *  Without it (the landing page's sample chart) a route reads "Route <code>". */
  routeName?: (code: string) => string;
};

/** An in-progress selection: the day the drag started on and the day the
 *  pointer (or keyboard cursor) is on now. Either may be the larger index. */
type Drag = { anchor: number; head: number };

export function DailyChart({
  days,
  granularity = "day",
  height = 240,
  annotations = null,
  onPickDay,
  pickedDay = null,
  brushable = true,
  routeName,
}: Props) {
  const { t } = useTranslation();
  const [hiddenKinds, setKindHidden] = useHiddenAnnotationKinds();
  const suffix = granularity === "day" ? "" : `_${granularity}`;
  const [rawHover, setHover] = useState<number | null>(null);
  const [rawDrag, setDrag] = useState<Drag | null>(null);
  const [brushed, setBrushed] = useState(false);
  const [, updateRange] = useScope();
  const { setFocus } = useTrendFocus();
  const lineRef = useRef<SVGPolylineElement | null>(null);
  useDrawOn(lineRef, days.length > 0);
  const [measureRef, measuredWidth] = useElementWidth<HTMLDivElement>();

  // If the data shrinks (filter narrowed), a stale hover index would
  // dereference out-of-bounds — clamp during render instead of an effect.
  const hover = rawHover != null && rawHover < days.length ? rawHover : null;
  // A selection carries two indices and has the same hazard, but it is
  // dropped rather than clamped: a range quietly resized to span different
  // days than the user drew is worse than no range at all.
  const drag =
    rawDrag != null && rawDrag.anchor < days.length && rawDrag.head < days.length ? rawDrag : null;
  // Drawn at the container's own width, so the latest days are never cut off
  // past a narrow column's edge, and at 1:1 so every label keeps its 12px.
  const W = Math.max(MIN_WIDTH, measuredWidth ?? DEFAULT_WIDTH);
  const allAnnotations: Annotation[] = annotations?.annotations ?? [];
  const presentKinds = ANNOTATION_KINDS.filter((k) => allAnnotations.some((a) => a.kind === k));
  const shown = allAnnotations.filter((a) => !hiddenKinds.has(a.kind));
  const laneKinds = presentKinds.filter((k) => k !== RULE_KIND && !hiddenKinds.has(k));
  const padL = 64;
  // Room past the plot for the observation bars' own axis label.
  const padR = 46;
  const padT = 12;
  // The lanes sit between the plot and the date labels, so they never cross
  // the series, the markers' labels or the bars.
  const padB = 28 + laneKinds.length * LANE_STEP;
  const H = height + laneKinds.length * LANE_STEP;
  const innerW = W - padL - padR;
  const innerH = H - padT - padB;

  const avgs = days.map((d) => d.avg_min ?? 0);
  const samples = days.map((d) => d.samples ?? 0);
  const axis = niceAxis(0, Math.max(1, ...avgs), 4);
  const stats = {
    maxAvg: axis.high,
    maxSamples: Math.max(1, ...samples),
  };

  function focusDay(i: number) {
    setHover(i);
    const date = days[i]?.date;
    if (date) setFocus({ source: "daily", date, dow: isoDow(date) });
  }

  function clearDay(i: number) {
    setHover((v) => (v === i ? null : v));
    setFocus(null);
  }

  /** Apply the current selection to the shared range. A release on the day
   *  the drag began picks that day when `pick` is set and picking is allowed
   *  (`onPickDay`), and is dropped otherwise. */
  function commitBrush(pick = false) {
    // Cleared unconditionally, before the `drag` guard: when the selection
    // was dropped for pointing past a shrunken `days`, the raw value behind
    // it is still set, and leaving it there lets a later hover extend it
    // back into range as a selection the user never drew.
    setDrag(null);
    if (!drag) return;
    if (drag.anchor === drag.head && pick && onPickDay) {
      onPickDay(days[drag.anchor].date);
      return;
    }
    const selection = drag.anchor === drag.head ? null : brushRange(drag.anchor, drag.head, days);
    if (!selection) return;
    updateRange({ from: selection.from, to: selection.to });
    // The chart is about to re-render over exactly the brushed range, so the
    // shading has nothing left to mark; the reset chip is what stays behind
    // to say the range is no longer the one the rest of the tab defaulted to.
    setBrushed(true);
  }

  function resetBrush() {
    setDrag(null);
    setBrushed(false);
    updateRange({ from: null, to: null });
  }

  function onKeyDown(e: React.KeyboardEvent) {
    if (days.length === 0) return;
    if (e.key === "Escape") {
      setDrag(null);
      return;
    }
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      if (!drag && onPickDay && hover != null) {
        onPickDay(days[hover].date);
        return;
      }
      commitBrush();
      return;
    }
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const current = drag ? drag.head : (hover ?? 0);
    const next = Math.min(days.length - 1, Math.max(0, current + (e.key === "ArrowRight" ? 1 : -1)));
    // Shift extends from wherever the selection was anchored; a bare arrow
    // moves the read-out cursor and abandons any selection in progress.
    setDrag(e.shiftKey ? { anchor: drag ? drag.anchor : current, head: next } : null);
    focusDay(next);
  }

  if (!days.length) {
    return (
      <div style={{ padding: 24, color: "var(--text-tertiary)", textAlign: "center" }}>
        {t("reports.daily.empty")}
      </div>
    );
  }

  // Each day owns an equal band of the plot and is drawn at its centre, so
  // the first and last days' bars and labels stay inside the plot instead of
  // hanging half out past its edges.
  const stepX = innerW / days.length;
  const dayX = (i: number) => padL + (i + 0.5) * stepX;
  // Value → y, clamped to the plotted band so an annotation can be asked for
  // a threshold sitting above everything in range without escaping the plot.
  const toY = (value: number) =>
    padT + innerH - (Math.min(Math.max(value, 0), stats.maxAvg) / stats.maxAvg) * innerH * 0.65;
  const bandX = (i: number) => padL + i * stepX;
  // A marker in the right half of the plot labels toward the middle, so its
  // label never runs off the chart's right edge.
  const markerLabelSide = (i: number) => (dayX(i) > padL + innerW / 2 ? "before" : "after");
  const linePts = days.map((d, i) => [dayX(i), toY(d.avg_min ?? 0)] as [number, number]);
  // Trailing 7-day average sits ALONGSIDE the raw line (not a replacement) —
  // a low-traffic day's noisy raw figure is easier to read against a smooth
  // reference. Absent entirely for week/month-bucketed series, so only draw
  // it when at least one day actually has a value; missing individual days
  // (rare — only when a day's whole trailing window has no samples) are
  // simply skipped rather than breaking the line at 0.
  const smoothedPts = days
    .map((d, i) =>
      d.avg_min_smoothed != null ? ([dayX(i), toY(d.avg_min_smoothed)] as [number, number]) : null,
    )
    .filter((p): p is [number, number] => p !== null);
  const hasSmoothed = smoothedPts.length > 0;

  // Each bucket's own days; an annotation on a day no bucket covers (a day
  // with no observations) has no x position and is not drawn.
  const windows = days.map((d) => [d.date, bucketEnd(d.date, granularity)] as const);
  const coveredBuckets = (a: Annotation) =>
    windows.flatMap(([from, to], i) => (a.start_date <= to && a.end_date >= from ? [i] : []));
  // A new timetable's first day: a metric shift there reads as "the
  // timetable changed here", not a service-quality change.
  const ruleIndices = Array.from(
    new Set(
      shown
        .filter((a) => a.kind === RULE_KIND)
        .flatMap((a) => windows.flatMap(([from, to], i) => (a.start_date >= from && a.start_date <= to ? [i] : []))),
    ),
  );
  const lanes = laneKinds.map((kind) => ({
    kind,
    buckets: shown.filter((a) => a.kind === kind).flatMap(coveredBuckets),
  }));

  const worstIdx = days.reduce((best, d, i) => {
    const delay = d.avg_min ?? 0;
    return delay > (days[best].avg_min ?? 0) ? i : best;
  }, 0);
  const showWorst = days.length > 1 && (days[worstIdx].avg_min ?? 0) > 0;
  const worstNames = showWorst ? explanationNames(shown, windows[worstIdx][0], windows[worstIdx][1], t) : null;
  const pickedIdx = pickedDay ? days.findIndex((d) => d.date === pickedDay) : -1;
  const selected = drag ? brushIndices(drag.anchor, drag.head) : [];
  const cursor = drag ? drag.head : hover;
  const tickIndices = dateTickIndices(days.length, stepX);

  return (
    <div ref={measureRef} data-focus-viewer="daily" style={{ position: "relative", width: "100%" }}>
      {brushable && (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            minHeight: 24,
            marginBottom: 4,
            flexWrap: "wrap",
          }}
        >
          <span style={{ fontSize: "var(--text-xs)", color: "var(--text-tertiary)" }}>
            {t("reports.daily.brush_hint")}
            {onPickDay && <>{t("common.list_separator")}{t("annotations.pick_hint")}</>}
          </span>
          {brushed && (
            <button
              type="button"
              onClick={resetBrush}
              style={{
                minHeight: 24,
                padding: "2px 12px",
                borderRadius: 999,
                border: "1px solid var(--border-subtle)",
                background: "var(--bg-soft)",
                color: "var(--text-secondary)",
                fontSize: "var(--text-xs)",
                cursor: "pointer",
              }}
            >
              {t("reports.daily.brush_reset")}
            </button>
          )}
        </div>
      )}
      <div
        {...(brushable
          ? {
              className: "chart-brush-surface",
              role: "slider",
              tabIndex: 0,
              "aria-label": t("reports.daily.brush_aria"),
              "aria-valuemin": 0,
              "aria-valuemax": days.length - 1,
              "aria-valuenow": cursor ?? 0,
              "aria-valuetext": drag
                ? t("reports.daily.brush_range", {
                    from: days[Math.min(drag.anchor, drag.head)].date,
                    to: days[Math.max(drag.anchor, drag.head)].date,
                  })
                : (days[cursor ?? 0]?.date ?? ""),
              onKeyDown,
              onMouseUp: () => commitBrush(true),
              // A release outside the plot still has to resolve the drag;
              // ending it at the last day the pointer was over beats leaving
              // the chart stuck in a selection the user can no longer see
              // themselves making.
              onMouseLeave: () => commitBrush(),
            }
          : {})}
        style={{ overflowX: "auto" }}
      >
        <svg width={W} height={H} role="img" aria-label={t(`reports.daily.svg_aria${suffix}`)} style={{ display: "block" }}>
          {/* Y axis grid */}
          {axis.ticks.slice(1).map((value) => {
            const y = toY(value);
            return (
              <g key={value}>
                <line x1={padL} x2={W - padR} y1={y} y2={y} stroke="var(--border-soft)" strokeDasharray="2 4" />
                <text data-testid="daily-grid-label" x={padL - 6} y={y + 4} textAnchor="end" fontSize="12" fill="var(--text-tertiary)">
                  {formatMinutes(value)}
                </text>
              </g>
            );
          })}
          {/* Annotations sit under the data so they read as background
              context, not a second series. */}
          <ThresholdBand
            min={DELAY_THRESHOLDS.severe}
            max={stats.maxAvg}
            toY={toY}
            x={padL}
            width={innerW}
            label={t("reports.daily.severe_band_label", { min: DELAY_THRESHOLDS.severe })}
          />
          <ShadedDays days={pickedIdx >= 0 ? [...selected, pickedIdx] : selected} toX={bandX} bandWidth={stepX} y={padT} height={innerH} />
          {/* Sample-count bars (lower 30% of chart) */}
          {days.map((d, i) => {
            const x = dayX(i) - Math.max(1, stepX * 0.4);
            const w = Math.max(2, stepX * 0.8);
            const h = ((d.samples ?? 0) / stats.maxSamples) * innerH * 0.3;
            const y = padT + innerH - h;
            return (
              <rect
                key={`bar-${i}`}
                data-testid="daily-bar"
                data-index={i}
                data-mark-date={d.date}
                data-mark-dow={isoDow(d.date)}
                className="chart-focus-dimmable focus-dim-opacity"
                x={x}
                y={y}
                width={w}
                height={h}
                fill="var(--accent-soft)"
                // The attribute is what an exported SVG, which carries no
                // stylesheet, falls back to; in the page the class wins.
                opacity={0.7}
                style={{ "--mark-opacity": 0.7 } as CSSProperties}
              />
            );
          })}
          {lanes.map(({ kind, buckets }, lane) => (
            <AnnotationLane
              key={kind}
              kind={kind}
              buckets={buckets}
              toX={bandX}
              bandWidth={stepX}
              y={padT + innerH + 3 + lane * LANE_STEP}
            />
          ))}
          {ruleIndices.map((i) => (
            <VerticalMarker
              key={`rev-${i}`}
              x={dayX(i)}
              y1={padT}
              y2={padT + innerH}
              labelSide={markerLabelSide(i)}
              label={t("reports.daily.revision_boundary_label")}
              title={t("reports.daily.revision_boundary_aria", { date: days[i].date })}
            />
          ))}
          {showWorst && (
            <VerticalMarker
              x={dayX(worstIdx)}
              y1={padT}
              y2={padT + innerH}
              variant="highlight"
              labelSide={markerLabelSide(worstIdx)}
              label={t(`reports.daily.worst_day_label${suffix}`)}
              title={days[worstIdx].date}
            />
          )}
          {/* Trailing 7-day average — drawn under the raw line so the raw
              line + dots stay the primary, foreground signal. */}
          {hasSmoothed && (
            <polyline
              points={smoothedPts.map((p) => p.join(",")).join(" ")}
              fill="none"
              stroke="var(--text-secondary)"
              strokeWidth="1.5"
              strokeDasharray="4 3"
              opacity={0.8}
            />
          )}
          {/* Line */}
          <polyline
            ref={lineRef}
            points={linePts.map((p) => p.join(",")).join(" ")}
            fill="none"
            stroke="var(--accent)"
            strokeWidth="2"
          />
          {/* Points + hover/drag targets */}
          {days.map((d, i) => {
            const [x, y] = linePts[i];
            const c = delayColor(d.avg_min ?? 0);
            return (
              <g key={`pt-${i}`}>
                {/* `fill` goes in `style`, not the SVG presentation attribute:
                    delayColor()'s severe tier is now the literal "var(--delay-severe)",
                    and var() only resolves in a CSS property, not a presentation attr. */}
                <circle
                  data-testid="daily-dot"
                  data-index={i}
                  data-mark-date={d.date}
                  data-mark-dow={isoDow(d.date)}
                  className="chart-focus-dimmable focus-dim-opacity"
                  cx={x}
                  cy={y}
                  r={cursor === i ? 5 : 3}
                  style={{ fill: c, stroke: "var(--bg-surface)" }}
                  strokeWidth="1.5"
                />
                <rect
                  data-testid="daily-day"
                  data-index={i}
                  x={bandX(i)}
                  y={padT}
                  width={Math.max(1, stepX)}
                  height={innerH}
                  fill="transparent"
                  onMouseDown={brushable ? () => setDrag({ anchor: i, head: i }) : undefined}
                  onMouseEnter={() => {
                    focusDay(i);
                    // Extends only a selection that is still valid for the
                    // current `days`; the updater sees raw state, which the
                    // render-time clamp has no say over.
                    setDrag((d2) =>
                      d2 && d2.anchor < days.length && d2.head < days.length
                        ? { ...d2, head: i }
                        : null,
                    );
                  }}
                  onMouseLeave={() => clearDay(i)}
                />
              </g>
            );
          })}
          {tickIndices.map((i) => (
            <text
              key={`xt-${i}`}
              data-testid="daily-x-label"
              x={dayX(i)}
              y={H - 8}
              fontSize="12"
              fill="var(--text-tertiary)"
              textAnchor="middle"
            >
              {formatShortDate(days[i].date)}
            </text>
          ))}
          {/* The bars carry their own label on the side away from the
              minutes axis, so a dip in observations isn't read off the
              minutes as a drop in delay. */}
          <text
            data-testid="daily-samples-axis"
            x={padL + innerW + 6}
            y={padT + innerH - innerH * 0.15 + 4}
            fontSize="12"
            fill="var(--text-tertiary)"
          >
            {t("reports.daily.samples_axis")}
          </text>
        </svg>
      </div>
      <div
        data-testid="daily-legend"
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          columnGap: 16,
          rowGap: 4,
          fontSize: "var(--text-xs)",
          color: "var(--text-tertiary)",
          marginTop: 4,
        }}
      >
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <svg width="16" height="2" aria-hidden="true">
            <line x1="0" y1="1" x2="16" y2="1" stroke="var(--accent)" strokeWidth="2" />
          </svg>
          {t("reports.daily.legend_avg")}
        </span>
        {hasSmoothed && (
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <svg width="16" height="2" aria-hidden="true">
              <line x1="0" y1="1" x2="16" y2="1" stroke="var(--text-secondary)" strokeWidth="1.5" strokeDasharray="4 3" />
            </svg>
            {t("reports.daily.smoothed_label")}
          </span>
        )}
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <svg width="8" height="12" aria-hidden="true">
            <rect width="8" height="12" fill="var(--accent-soft)" opacity={0.7} />
          </svg>
          {t("reports.daily.legend_samples")}
        </span>
      </div>
      {presentKinds.length > 0 && (
        <div data-testid="annotation-toggles" className="chart-annotation-toggles">
          {presentKinds.map((kind) => (
            <label key={kind} className="chart-annotation-toggle" title={kindRule(kind, annotations, t)}>
              <input
                type="checkbox"
                checked={!hiddenKinds.has(kind)}
                onChange={(e) => setKindHidden(kind, !e.target.checked)}
              />
              <KindGlyph kind={kind} />
              {t(`annotations.kind.${kind}`)}
            </label>
          ))}
        </div>
      )}
      {worstNames && (
        <p data-testid="worst-day-annotations" className="chart-annotation-note">
          {t(`annotations.worst_day${suffix}`, { date: formatDate(days[worstIdx].date, { year: false }), names: worstNames })}
        </p>
      )}
      {annotations?.weather_attribution && !hiddenKinds.has("weather_extreme") && (
        <p className="chart-annotation-note">{annotations.weather_attribution}</p>
      )}
      {cursor != null && cursor < days.length && (
        <div
          style={{
            position: "absolute",
            top: 32,
            left: 60,
            background: "var(--bg-surface)",
            border: "1px solid var(--border-subtle)",
            borderRadius: 4,
            padding: "6px 10px",
            fontSize: 12,
            boxShadow: "var(--el-2)",
            pointerEvents: "none",
          }}
        >
          <div>
            <strong>{t(`reports.daily.bucket_date${suffix}`, { date: formatDate(days[cursor].date) })}</strong>:{" "}
            {t("reports.daily.tooltip_metrics", {
              min: formatMinutes(days[cursor].avg_min ?? 0),
              count: formatNumber(days[cursor].samples ?? 0),
            })}
          </div>
          {days[cursor].avg_min_smoothed != null && (
            <div style={{ color: "var(--text-secondary)" }}>
              {t("reports.daily.smoothed_tooltip", { min: formatMinutes(days[cursor].avg_min_smoothed!) })}
            </div>
          )}
          {days[cursor].top_offenders?.length > 0 && (
            <div style={{ marginTop: 4, color: "var(--text-secondary)" }}>
              {t("reports.daily.worst_label")}{" "}
              {days[cursor].top_offenders
                .slice(0, 3)
                .map((o) => t("reports.daily.offender", {
                  route: routeName ? routeName(o.route_code) : t("common.route_code_fallback", { code: o.route_code }),
                  min: formatMinutes(o.avg_min),
                }))
                .join(t("common.list_separator"))}
            </div>
          )}
          <CursorAnnotations annotations={explainingAnnotations(shown, windows[cursor][0], windows[cursor][1])} />
        </div>
      )}
    </div>
  );
}

/** What a kind marks and the rule it was judged by, for its toggle's title. */
function kindRule(kind: AnnotationKind, annotations: AnnotationsResponse | null, t: TFunction): string {
  if (kind === "weather_extreme" && annotations) return t("annotations.rule.weather_extreme", { mm: annotations.thresholds.heavy_rain_mm });
  if (kind === "feed_outage" && annotations) {
    return t("annotations.rule.feed_outage", { pct: Math.round(annotations.thresholds.feed_gap_share * 100) });
  }
  return t(`annotations.rule.${kind}`);
}

/** The fill a kind's lane and glyph share. Neutral throughout: a note an
 *  admin wrote takes the accent, every automatic kind the tertiary text tone. */
function kindFill(kind: AnnotationKind): string {
  return kind === "note" ? "var(--accent)" : "var(--text-tertiary)";
}

function KindGlyph({ kind }: { kind: AnnotationKind }) {
  return (
    <svg width="12" height="8" aria-hidden="true">
      {kind === RULE_KIND ? (
        <line x1="6" x2="6" y1="0" y2="8" stroke="var(--text-tertiary)" strokeDasharray="1 2" />
      ) : (
        <rect y="2" width="12" height="4" rx="1" fill={kindFill(kind)} opacity={0.6} />
      )}
    </svg>
  );
}

/** One kind's row under the plot: a short bar under every run of days the
 *  kind covers, so a multi-day note reads as one span. */
function AnnotationLane({
  kind,
  buckets,
  toX,
  bandWidth,
  y,
}: {
  kind: AnnotationKind;
  buckets: number[];
  toX: (index: number) => number;
  bandWidth: number;
  y: number;
}) {
  const sorted = Array.from(new Set(buckets)).sort((a, b) => a - b);
  const runs: [number, number][] = [];
  for (const i of sorted) {
    const last = runs[runs.length - 1];
    if (last && i === last[1] + 1) last[1] = i;
    else runs.push([i, i]);
  }
  return (
    <g data-testid="annotation-lane" data-kind={kind} pointerEvents="none">
      {runs.map(([start, end]) => (
        <rect
          key={start}
          data-testid="annotation-run"
          x={toX(start) + 1}
          y={y}
          width={Math.max(2, bandWidth * (end - start + 1) - 2)}
          height={4}
          rx={1}
          fill={kindFill(kind)}
          opacity={0.6}
        />
      ))}
    </g>
  );
}

/** The hovered day's annotations, most explanatory first. */
function CursorAnnotations({ annotations }: { annotations: Annotation[] }) {
  const { t } = useTranslation();
  if (annotations.length === 0) return null;
  const rest = annotations.length - HOVER_MAX;
  return (
    <ul data-testid="cursor-annotations" className="chart-annotation-hover">
      {annotations.slice(0, HOVER_MAX).map((a) => (
        <li key={`${a.kind}-${a.id ?? ""}-${a.start_date}-${a.title ?? ""}`}>{annotationHover(a, t)}</li>
      ))}
      {rest > 0 && <li>{t("annotations.hover_more", { count: rest })}</li>}
    </ul>
  );
}
