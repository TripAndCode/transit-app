import { useTranslation } from "react-i18next";
import type { ControlProps } from "../../components/scope/scopeControls";
import { Segmented } from "../../components/ui/Segmented";
import { SUPPLY_DAY_TYPES } from "../../tabs/supply/supplyApi";
import { dayTypeOfDow, placeDow } from "./placeDays";

/** The three timetable day types the place counts departures from, in place
 *  of the scope's free pick of days. */
export function PlaceDaysControl({ scope, update }: ControlProps) {
  const { t } = useTranslation();
  const shown = dayTypeOfDow(scope.dow);
  return (
    <div className="scope-control">
      <Segmented
        aria-label={t("supply.day_type_label")}
        options={SUPPLY_DAY_TYPES.map((d) => ({ value: d, label: t(`supply.day_type.${d}`) }))}
        value={shown}
        onChange={(d) => {
          if (d !== shown) update({ dow: placeDow(d) });
        }}
      />
      <p className="scope-note">{t("places.planned.day_type_note")}</p>
    </div>
  );
}
