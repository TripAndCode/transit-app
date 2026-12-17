import { useTranslation } from "react-i18next";
import type { ControlProps } from "../../components/scope/scopeControls";
import { Segmented } from "../../components/ui/Segmented";
import { SUPPLY_DAY_TYPES } from "../../tabs/supply/supplyApi";
import { dayTypeOfDow, placeDow } from "./placeDays";

type DayTypeNote = "places.planned.day_type_note" | "corridors.planned.day_type_note";

/** The three timetable day types a screen counts its planned service from, in
 *  place of the scope's free pick of days. */
export function DayTypeControl({ scope, update, note }: ControlProps & { note: DayTypeNote }) {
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
      <p className="scope-note">{t(note)}</p>
    </div>
  );
}

export function PlaceDaysControl(props: ControlProps) {
  return <DayTypeControl {...props} note="places.planned.day_type_note" />;
}
