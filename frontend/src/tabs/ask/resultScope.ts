import type { TFunction } from "i18next";
import type { DefinitionMeta, ToolResult } from "../../api/types";
import { dedupSentence, exclusionSentence, methodSentence, onTimeSentence, valueBasisSentence } from "../../components/definitionSentences";

/** How many observations a result's figures rest on: its `samples` column,
 *  or its series points' `samples`, summed. Zero when it carries neither. */
function observationCount(result: ToolResult): number {
  if (result.kind === "table" && result.rows && result.columns) {
    const column = result.columns.indexOf("samples");
    if (column < 0) return 0;
    return result.rows.reduce((sum, row) => sum + (typeof row[column] === "number" ? row[column] : 0), 0);
  }
  if (result.kind === "series" && Array.isArray(result.series)) {
    return result.series.reduce((sum, point) => sum + (typeof point.samples === "number" ? point.samples : 0), 0);
  }
  return 0;
}

function showsOnTimeRates(result: ToolResult): boolean {
  return result.kind === "table" && (result.columns ?? []).includes("on_time_pct");
}

/** The result's basis in one line under its summary: how much data it rests
 *  on, what the values are, what counts as on time when the figures are
 *  on-time rates, which readings were dropped, how a stop event seen by
 *  several polls counts, and the method stamp. The period and the
 *  conditions are the heading's tags, so the line does not repeat them.
 *  `null` when there is nothing to say. */
export function resultScopeSentence(
  { result, definition }: { result: ToolResult; definition?: DefinitionMeta | null },
  t: TFunction,
): string | null {
  const sentences: string[] = [];
  const count = observationCount(result);
  if (count > 0) sentences.push(t("ask.evidence.scope_samples", { count }));
  if (definition != null) {
    sentences.push(valueBasisSentence(definition, t));
    const onTime = showsOnTimeRates(result) ? onTimeSentence(definition, t) : null;
    if (onTime) sentences.push(onTime);
    sentences.push(exclusionSentence(definition, t), dedupSentence(definition, t), methodSentence(definition, t));
  }
  return sentences.length > 0 ? sentences.join(t("definitionMeta.sentence_separator")) : null;
}
