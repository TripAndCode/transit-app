import type { TFunction } from "i18next";
import { isoDaysBefore } from "../../api/scope";
import type { CardConditions, FilterCtx } from "../../api/types";
import { windowDays } from "../../components/analysis/routeDossier";

export type NextStepAction =
  | {
      kind: "rerun";
      tool: string;
      args: Record<string, unknown>;
      conditions: CardConditions | null;
      patch: Partial<FilterCtx>;
      summary: string;
    }
  | { kind: "map"; route: string };

type NextStepChip = { id: string; label: string; action: NextStepAction };

/**
 * The "次の一手" (next move) chips for one dispatched Ask answer — each a
 * verb the user can tap immediately, never a question to type. Every chip
 * is optional and independently gated on whether it would actually change
 * anything: no morning-peak chip when already scoped to morning, no map
 * chip without a route in the result's own args, etc.
 *
 * The re-run chips ask the same analysis again under the conditions this
 * result was answered under rather than the thread's current ones, so the new
 * answer differs from this one only by the change. The comparison moves the
 * answered period back by its length rounded up to whole weeks, so the two
 * periods never overlap and cover the same weekdays: the answer's own dates
 * when it has them, which win over the thread's period at dispatch, otherwise
 * its conditions'.
 * Daily buckets have no chip: the series' home on the Time screen draws them.
 *
 * Returns nothing for a dispatch-free message (`tool` is null — the
 * LLM-grounded follow-up path): there is no tool/args to re-run with a
 * narrower filter, no persisted route, and no comparable date window.
 */
export function buildNextStepChips({
  tool,
  args,
  conditions,
  t,
}: {
  tool: string | null;
  args: Record<string, unknown> | null;
  conditions: CardConditions | null;
  t: TFunction;
}): NextStepChip[] {
  if (!tool) return [];
  const chips: NextStepChip[] = [];

  if (conditions?.time_band !== "morning") {
    const label = t("ask.evidence.chip.morning_peak");
    chips.push({
      id: "morning_peak",
      label,
      action: { kind: "rerun", tool, args: args ?? {}, conditions, patch: { time_band: "morning" }, summary: label },
    });
  }

  if (tool === "trend" || tool === "time_series") {
    const current = args?.granularity === "week" || args?.granularity === "month" ? args.granularity : "day";
    for (const granularity of ["week", "month"] as const) {
      if (granularity === current) continue;
      const label = t(`ask.evidence.chip.by_${granularity}`);
      chips.push({
        id: `by_${granularity}`,
        label,
        action: { kind: "rerun", tool, args: { ...args, granularity }, conditions, patch: {}, summary: label },
      });
    }
  }

  const route = args?.route ?? args?.route_code;
  if (typeof route === "string" && route) {
    chips.push({ id: "view_map", label: t("ask.evidence.chip.view_map"), action: { kind: "map", route } });
  }

  const ownDates = typeof args?.from_date === "string" && typeof args?.to_date === "string";
  const from = ownDates ? (args.from_date as string) : conditions?.from_date;
  const to = ownDates ? (args.to_date as string) : conditions?.to_date;
  if (from && to) {
    const shift = Math.ceil(windowDays(from, to) / 7) * 7;
    const earlier = { from_date: isoDaysBefore(from, shift), to_date: isoDaysBefore(to, shift) };
    const label = t("ask.evidence.chip.compare_previous");
    chips.push({
      id: "compare_previous",
      label,
      action: ownDates
        ? { kind: "rerun", tool, args: { ...args, ...earlier }, conditions, patch: {}, summary: label }
        : { kind: "rerun", tool, args: args ?? {}, conditions, patch: earlier, summary: label },
    });
  }

  return chips;
}

/**
 * A chip that asks again starts a new step, and the step is named by the
 * question it came from plus the change, so the thread reads as a path
 * rather than a list of bare changes.
 */
export function askedFrom(action: NextStepAction, question: string, t: TFunction): NextStepAction {
  const asked = question.split("\n")[0];
  if (action.kind === "map" || !asked) return action;
  return { ...action, summary: t("ask.evidence.asked_from", { question: asked, change: action.summary }) };
}
