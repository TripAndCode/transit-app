import { useTranslation } from "react-i18next";
import type { ControlProps } from "../../components/scope/scopeControls";
import { Segmented } from "../../components/ui/Segmented";
import { buildTimeBandOptions } from "../../components/timeBandOptions";
import type { Band } from "../../api/timeBands";
import { SLOW_ZONE_DAY_TYPES } from "./slowZonesApi";
import { slowZoneBand, slowZoneDayType } from "./slowZoneScope";

/** The two day types the slow zones are found for, in place of the scope's
 *  free pick of days. */
export function SlowZoneDaysControl({ scope, update }: ControlProps) {
  const { t } = useTranslation();
  return (
    <div className="scope-control">
      <Segmented
        aria-label={t("slow_zones.day_type_label")}
        options={SLOW_ZONE_DAY_TYPES.map((d) => ({ value: d, label: t(`slow_zones.day_type.${d}`) }))}
        value={slowZoneDayType(scope.dow)}
        onChange={(d) => update({ dow: d === "weekend_holiday" ? "weekend" : "weekday" })}
      />
    </div>
  );
}

/** The bands the slow zones are found for: every band but the whole day. */
export function SlowZoneTimeControl({ scope, update }: ControlProps) {
  const { t } = useTranslation();
  const bands = buildTimeBandOptions(t).filter((o): o is { value: Band; label: string } => o.value !== "all");
  return (
    <div className="scope-control">
      <Segmented
        aria-label={t("scope.popover.time")}
        options={bands}
        value={slowZoneBand(scope)}
        onChange={(band) => update({ time_band: band, hour: null })}
        columns={2}
      />
    </div>
  );
}
