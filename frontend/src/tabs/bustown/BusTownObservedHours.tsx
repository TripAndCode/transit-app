import { useId } from "react";
import { useTranslation } from "react-i18next";
import type { ReplayHour } from "../../api/types";
import { niceAxis } from "../../components/charts/niceAxis";
import { formatNumber } from "../../utils/format";
import { busiestSlot, hourTicks, observedHourSlots } from "./busTownModel";

type Props = {
  hours: readonly ReplayHour[];
  dayLabel: string;
  agencyName?: string;
};

/**
 * What an unreplayable day still holds: its observations per service hour,
 * read from the hourly aggregate rather than the raw records a replay needs.
 * Grey, not the delay scale, because the bars count observations and say
 * nothing about lateness. Renders nothing when no hour has an observation.
 */
export function BusTownObservedHours({ hours, dayLabel, agencyName }: Props) {
  const { t } = useTranslation();
  const headingId = useId();
  const slots = observedHourSlots(hours);
  const peak = busiestSlot(slots);
  if (!peak) return null;

  const first = slots[0].hour;
  const last = slots[slots.length - 1].hour;
  const total = slots.reduce((sum, slot) => sum + slot.departures, 0);
  const gridlines = niceAxis(0, peak.departures, 3).ticks.filter(
    (value) => Number.isInteger(value) && value <= peak.departures,
  );
  const heightOf = (value: number) => `${(value / peak.departures) * 100}%`;
  const centreOf = (hour: number) => `${((hour - first + 0.5) / slots.length) * 100}%`;
  const scope = agencyName
    ? t("busTown.observed_hours_scope", { agency: agencyName, day: dayLabel, total: formatNumber(total) })
    : t("busTown.observed_hours_scope_no_agency", { day: dayLabel, total: formatNumber(total) });

  return (
    <section className="bus-town-observed" aria-labelledby={headingId}>
      <h3 id={headingId}>{t("busTown.observed_hours_title", { day: dayLabel })}</h3>
      <p className="bus-town-observed-lede">
        {t("busTown.observed_hours_peak", { hour: peak.hour, observations: formatNumber(peak.departures) })}
      </p>
      <div
        className="bus-town-observed-chart"
        role="img"
        aria-label={t("busTown.observed_hours_aria", { first, last })}
      >
        <div className="bus-town-observed-grid">
          {gridlines.map((value) => (
            <span key={value} style={{ bottom: heightOf(value) }}>
              <i className="num">{formatNumber(value)}</i>
            </span>
          ))}
        </div>
        <div className="bus-town-observed-bars">
          {slots.map((slot) => (
            <div key={slot.hour} className="bus-town-observed-slot">
              <div
                className="bus-town-observed-bar"
                title={t("busTown.observed_hours_bar", { hour: slot.hour, observations: formatNumber(slot.departures) })}
                style={{ height: heightOf(slot.departures) }}
              >
                {slot.hour === peak.hour && (
                  <span className="bus-town-observed-peak num">{formatNumber(slot.departures)}</span>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
      <div className="bus-town-observed-ticks" aria-hidden="true">
        {hourTicks(first, last).map((hour) => (
          <span key={hour} className="num" style={{ left: centreOf(hour) }}>
            {t("busTown.observed_hours_tick", { hour })}
          </span>
        ))}
      </div>
      <p className="bus-town-observed-scope">
        {scope + t("definitionMeta.sentence_separator") + t("busTown.observed_hours_unit")}
      </p>
    </section>
  );
}
