import type { TFunction } from "i18next";

type HourCounts = readonly { hour: number; departures: number }[];

/** What the chart reads of an operator: its name and its planned hours, null
 *  when its timetable cannot be read. A place's operators fit it as they
 *  are; a corridor's through `corridorChartSource`. */
export interface ChartOperator {
  agency_id: number;
  agency_name: string;
  planned: { hours: HourCounts | null };
}

export interface ChartSource {
  operators: readonly ChartOperator[];
  combined: { hours: HourCounts };
}

/** Operators that get a colour of their own, in the fixed order of the
 *  categorical palette's validated slots; any further operator is folded into
 *  one neutral "other" series. */
const OPERATOR_SLOTS = 3;

interface HourSegment {
  /** The operator's agency id, or null for the folded "other" series. */
  agencyId: number | null;
  /** 1-based palette slot, or 0 for the folded series. */
  slot: number;
  departures: number;
}

export interface HourBar {
  hour: number;
  departures: number;
  /** Segments bottom to top, in the legend's order; empty hours have none. */
  segments: HourSegment[];
}

export interface Series {
  agencyId: number | null;
  slot: number;
  /** Operators drawn in this series (more than one only for the folded one). */
  operators: ChartOperator[];
}

/** A slot belongs to an operator for as long as the screen's operators
 *  include it: it follows the agency id, never the operator's rank by
 *  departures and never whether its timetable could be read on the chosen
 *  day type, so a change of filter does not repaint the operators that
 *  remain. */
export function operatorSeries(operators: readonly ChartOperator[]): Series[] {
  const ordered = [...operators].sort((a, b) => a.agency_id - b.agency_id);
  const series: Series[] = ordered
    .slice(0, OPERATOR_SLOTS)
    .map((o, i) => ({ agencyId: o.agency_id, slot: i + 1, operators: [o] }));
  const rest = ordered.slice(OPERATOR_SLOTS);
  if (rest.length > 0) series.push({ agencyId: null, slot: 0, operators: rest });
  return series;
}

/** The series that have a timetable to draw: the legend and the stacking
 *  list only these, keeping each one's slot. */
function drawnSeries(operators: readonly ChartOperator[]): Series[] {
  return operatorSeries(operators)
    .map((s) => ({ ...s, operators: s.operators.filter((o) => o.planned.hours != null) }))
    .filter((s) => s.operators.length > 0);
}

export function legendSeries(source: ChartSource): Series[] {
  return drawnSeries(source.operators);
}

export function seriesName(series: Series, t: TFunction): string {
  return series.agencyId == null ? t("places.chart.other", { count: series.operators.length }) : series.operators[0].agency_name;
}

/** Each series' departures over the day, keyed by slot. */
export function seriesTotals(bars: readonly HourBar[]): Map<number, number> {
  const totals = new Map<number, number>();
  for (const bar of bars) for (const s of bar.segments) totals.set(s.slot, (totals.get(s.slot) ?? 0) + s.departures);
  return totals;
}

/** One bar per hour from the first to the last hour with a departure, the
 *  hours between them kept at zero so a gap in service shows as a gap. */
export function hourBars(source: ChartSource): HourBar[] {
  const hours = source.combined.hours.filter((h) => h.departures > 0).map((h) => h.hour);
  if (hours.length === 0) return [];
  const series = drawnSeries(source.operators);
  const perOperator = new Map(source.operators.map((o) => [o.agency_id, new Map(o.planned.hours?.map((h) => [h.hour, h.departures]))]));
  const bars: HourBar[] = [];
  for (let hour = Math.min(...hours); hour <= Math.max(...hours); hour++) {
    const segments = series
      .map((s) => ({
        agencyId: s.agencyId,
        slot: s.slot,
        departures: s.operators.reduce((sum, o) => sum + (perOperator.get(o.agency_id)?.get(hour) ?? 0), 0),
      }))
      .filter((s) => s.departures > 0);
    bars.push({ hour, departures: segments.reduce((sum, s) => sum + s.departures, 0), segments });
  }
  return bars;
}

export interface ServiceSummary {
  firstHour: number;
  lastHour: number;
  busiestHour: number;
  busiestDepartures: number;
  /** 60 minutes divided by the mean departures of the hours that have any. */
  averageIntervalMin: number;
  totalDepartures: number;
}

/** The day's service in one line's figures. The first and last are hours,
 *  the finest the data gives; the busiest hour is the earliest one on a tie;
 *  the interval counts only hours with a departure, as the table's own
 *  interval column does hour by hour. */
export function serviceSummary(bars: readonly HourBar[]): ServiceSummary | null {
  const served = bars.filter((b) => b.departures > 0);
  if (served.length === 0) return null;
  const busiest = served.reduce((best, b) => (b.departures > best.departures ? b : best));
  const total = served.reduce((sum, b) => sum + b.departures, 0);
  return {
    firstHour: served[0].hour,
    lastHour: served[served.length - 1].hour,
    busiestHour: busiest.hour,
    busiestDepartures: busiest.departures,
    averageIntervalMin: (60 * served.length) / total,
    totalDepartures: total,
  };
}

/** A y-axis maximum and its ticks: a round number at or above the data. */
export function departureAxis(max: number): { top: number; ticks: number[] } {
  const step = [1, 2, 5, 10, 20, 50, 100, 200, 500].find((s) => max / s <= 4) ?? 1000;
  const top = Math.max(step, Math.ceil(max / step) * step);
  return { top, ticks: Array.from({ length: top / step + 1 }, (_, i) => i * step) };
}
