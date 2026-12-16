import type { TFunction } from "i18next";
import type { DefinitionMeta } from "../api/types";
import { PRESET_NAMES } from "../api/onTimeDefault";
import { toJstISO } from "../api/scope";
import { formatDate, formatDuration } from "../utils/format";

/** What the figures are: the feed's prediction, not a measured departure. */
export function valueBasisSentence(definition: Pick<DefinitionMeta, "value_basis">, t: TFunction): string {
  return t(`definitionMeta.valueBasis.${definition.value_basis}`, { defaultValue: definition.value_basis });
}

/** What counts as on time: the late tolerance, and the early one when early
 *  departures are not all on time. `null` when the definition has no window. */
export function onTimeSentence(
  definition: Pick<DefinitionMeta, "preset" | "late_tolerance_sec" | "early_tolerance_sec">,
  t: TFunction,
): string | null {
  if (definition.late_tolerance_sec == null) return null;
  const late = formatDuration(definition.late_tolerance_sec);
  const preset = definition.preset != null && PRESET_NAMES.has(definition.preset) ? definition.preset : null;
  const named = preset == null ? "" : "_named";
  const values = { late, preset: preset == null ? "" : t(`definitionMeta.preset.${preset}`) };
  return definition.early_tolerance_sec == null
    ? t(`definitionMeta.on_time_late${named}`, values)
    : t(`definitionMeta.on_time_late_early${named}`, { ...values, early: formatDuration(definition.early_tolerance_sec) });
}

/** How a stop event reported by several polls is counted once. A rule this
 *  build has no words for is shown as the API sent it. */
export function dedupSentence(definition: Pick<DefinitionMeta, "dedup_rule">, t: TFunction): string {
  return t(`definitionMeta.dedupRule.${definition.dedup_rule}`, { defaultValue: definition.dedup_rule });
}

/** Which readings are dropped as implausible. */
export function exclusionSentence(
  definition: Pick<DefinitionMeta, "exclusion_threshold_sec">,
  t: TFunction,
): string {
  const exclusion = definition.exclusion_threshold_sec;
  return exclusion % 3600 === 0
    ? t("definitionMeta.exclusion_hours", { count: exclusion / 3600 })
    : t("definitionMeta.exclusion_limit", { limit: formatDuration(exclusion) });
}

/** The method version and the day its aggregates were last built: the JST
 *  day, the one every date in the app is, never the viewer's own. A live scan
 *  has no build day, which the stamp says rather than leaving it out, as it
 *  says when an aggregate view has no build recorded. */
export function methodSentence(
  definition: Pick<DefinitionMeta, "method_version" | "source" | "built_at">,
  t: TFunction,
): string {
  return t("definitionMeta.method_version", { version: definition.method_version, day: builtDay(definition, t) });
}

function builtDay(definition: Pick<DefinitionMeta, "source" | "built_at">, t: TFunction): string {
  if (definition.source === "live") return t("definitionMeta.built_day_live");
  const built = definition.built_at == null ? null : new Date(definition.built_at);
  if (built == null || isNaN(built.getTime())) return t("definitionMeta.built_day_unknown");
  return formatDate(toJstISO(built));
}
