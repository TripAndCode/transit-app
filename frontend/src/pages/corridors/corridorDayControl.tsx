import type { ControlProps } from "../../components/scope/scopeControls";
import { DayTypeControl } from "../places/placeDayControl";

export function CorridorDaysControl(props: ControlProps) {
  return <DayTypeControl {...props} note="corridors.planned.day_type_note" />;
}
