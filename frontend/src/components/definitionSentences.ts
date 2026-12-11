import type { TFunction } from "i18next";
import type { DefinitionMeta } from "../api/types";
import { formatDuration } from "../utils/format";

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
