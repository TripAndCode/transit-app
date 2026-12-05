import type { CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import { Tooltip } from "../../components/Tooltip";
import { hourLabel } from "../../tabs/supply/supplyModel";
import { formatHourRange } from "../../utils/format";
import { departureAxis, legendSeries, type HourBar, type Series } from "./placeChartModel";
import type { PlaceResponse } from "./placesApi";
import "./placeChart.css";

function seriesName(series: Series, t: ReturnType<typeof useTranslation>["t"]): string {
  return series.agencyId == null ? t("places.chart.other", { count: series.operators.length }) : series.operators[0].agency_name;
}

/** The label a bar reads as, for the tooltip and for assistive technology. */
function barLabel(bar: HourBar, names: Map<number | null, string>, stacked: boolean, t: ReturnType<typeof useTranslation>["t"]): string {
  const tip = t("places.chart.tip", { range: formatHourRange(bar.hour), count: bar.departures });
  if (!stacked || bar.segments.length === 0) return tip;
  const split = bar.segments
    .map((s) => t("places.chart.part", { name: names.get(s.agencyId), count: s.departures }))
    .join(t("places.list_separator"));
  return t("places.chart.tip_split", { tip, split });
}

/** Planned departures per hour as one bar per hour, stacked by operator only
 *  when more than one operator's timetable was read. Each bar is its own
 *  hover and focus target; the table view beside it carries every figure. */
export function PlannedChart({ place, bars }: { place: PlaceResponse; bars: HourBar[] }) {
  const { t } = useTranslation();
  const series = legendSeries(place);
  const stacked = series.length > 1;
  const names = new Map(series.map((s) => [s.agencyId, seriesName(s, t)]));
  const axis = departureAxis(Math.max(...bars.map((b) => b.departures)));
  const labelEvery = bars.length > 16 ? 2 : 1;
  return (
    <figure className="place-chart" style={{ "--place-hours": bars.length } as CSSProperties}>
      {stacked && (
        <ul className="place-chart__legend" aria-label={t("places.chart.legend")}>
          {series.map((s) => (
            <li key={s.slot} className="place-chart__legend-item">
              <i className={`place-chart__swatch place-seg--${s.slot}`} aria-hidden="true" />
              {names.get(s.agencyId)}
            </li>
          ))}
        </ul>
      )}
      <div className="place-chart__frame">
        <span className="place-chart__y-title">{t("places.chart.y_title")}</span>
        <div className="place-chart__y" aria-hidden="true">
          {axis.ticks.map((tick) => (
            <span key={tick} className="place-chart__tick num" style={{ bottom: `${(tick / axis.top) * 100}%` }}>
              {tick}
            </span>
          ))}
        </div>
        <div className="place-chart__plot" role="group" aria-label={t("places.chart.aria", { from: hourLabel(bars[0].hour), to: hourLabel(bars[bars.length - 1].hour) })}>
          {axis.ticks.map((tick) => (
            <i key={tick} className="place-chart__grid" aria-hidden="true" style={{ bottom: `${(tick / axis.top) * 100}%` }} />
          ))}
          <div className="place-chart__bars">
            {bars.map((bar) => {
              const label = barLabel(bar, names, stacked, t);
              return (
                <Tooltip key={bar.hour} label={label}>
                  <button type="button" className="place-chart__col" aria-label={label} data-testid="place-bar" data-hour={bar.hour}>
                    <span className="place-chart__bar" style={{ height: `${(bar.departures / axis.top) * 100}%` }}>
                      {bar.segments.map((s) => (
                        <i
                          key={s.slot}
                          className={`place-chart__seg ${stacked ? `place-seg--${s.slot}` : "place-seg--single"}`}
                          style={{ flexGrow: s.departures }}
                        />
                      ))}
                    </span>
                  </button>
                </Tooltip>
              );
            })}
          </div>
        </div>
        <div className="place-chart__x" aria-hidden="true">
          {bars.map((bar, i) => (
            <span key={bar.hour} className="place-chart__x-label num">
              {i % labelEvery === 0 ? bar.hour : ""}
            </span>
          ))}
        </div>
        <span className="place-chart__x-title">{t("places.chart.x_title")}</span>
      </div>
    </figure>
  );
}
