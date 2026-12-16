import type { TFunction } from "i18next";

type ProvenancePath = "sql" | "llm";

/** A dispatch-free assistant message (no `tool`) only ever comes from the
 *  LLM-grounded follow-up path -- every card/builder dispatch always
 *  carries the tool it ran, and never calls the LLM. */
export function provenancePath(message: { tool: string | null }): ProvenancePath {
  return message.tool ? "sql" : "llm";
}

// Card-alias tool names (see pipeline/query/tools.py's dispatch()
// `_TOOL_ALIASES`) map to the canonical tool whose label this reuses.
const TOOL_ALIASES: Record<string, string> = {
  trend: "time_series",
  cmp_service: "compare_segments",
  on_time: "on_time_rate",
};

// Tools whose labels the card templates already carry -- reused rather than
// re-translated.
const BUILD_LABEL_TOOLS = new Set([
  "top_n",
  "time_series",
  "compare_segments",
  "route_stats",
  "route_meta",
  "describe_data",
  "capabilities",
]);

/** Human label for a message's `tool`, for the result's provenance
 *  disclosure. `null` when there is no tool to label (the LLM
 *  follow-up path). Falls back to the raw tool name for one this repo adds
 *  later without updating this map. */
export function toolLabel(tool: string | null, t: TFunction): string | null {
  if (!tool) return null;
  const canonical = TOOL_ALIASES[tool] ?? tool;
  if (BUILD_LABEL_TOOLS.has(canonical)) return t(`ask.build_labels.tools.${canonical}`);
  const key = `ask.evidence.tool_label.${canonical}`;
  const label = t(key);
  return label === key ? tool : label;
}

/** How many rows the result displays (series points count as rows) --
 *  `null` for a kv/text/empty result, which carries no row-level count. This
 *  is the size of the answer, not the number of readings behind it. */
export function resultRowCount(result: { rows?: unknown[] | null; series?: unknown } | null): number | null {
  if (!result) return null;
  if (Array.isArray(result.rows)) return result.rows.length;
  if (Array.isArray(result.series)) return result.series.length;
  return null;
}
