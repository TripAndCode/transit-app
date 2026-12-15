import type { TFunction } from "i18next";
import { DELAY_RAMP_STEPS } from "../../styles/tokens";
import { roundTenth } from "../../utils/format";

/** The minutes from `from` up to `to`, worded as the delay ramp's legend
 *  words them: no `from` is the lightest step, no `to` the heaviest. */
export function delayRangeLabel(t: TFunction, from: number | null, to: number | null): string {
  // A cut is a whole or half minute, so it reads as written ("5", "1.5").
  const minutesText = (minutes: number) => String(roundTenth(minutes));
  if (from == null) return t("delay_scale.below", { to: minutesText(to ?? Infinity) });
  if (to == null) return t("delay_scale.at_least", { from: minutesText(from) });
  return t("delay_scale.between", { from: minutesText(from), to: minutesText(to) });
}

/** Each step of the shared delay ramp with the minutes it holds, read off
 *  the same cuts `delayRampVar` colours by. */
export function delayScaleSteps(t: TFunction): { color: string; label: string }[] {
  return DELAY_RAMP_STEPS.map((step, i) => {
    const from = i === 0 ? null : DELAY_RAMP_STEPS[i - 1].below;
    const to = Number.isFinite(step.below) ? step.below : null;
    return { color: step.color, label: delayRangeLabel(t, from, to) };
  });
}
