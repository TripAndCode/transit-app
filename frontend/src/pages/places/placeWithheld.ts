import type { TFunction } from "i18next";
import type { ComparabilityThresholds } from "../../api/types";
import { formatNumber } from "../../utils/format";
import { withheldWhy } from "./observedFigures";
import type { PlaceOperator } from "./placesApi";

type Group = { names: string[]; why: string | null; low: boolean };

/** One sentence per reason the gate withheld operators' figures, naming the
 *  operators it covers, in the order they are listed. Low coverage is the
 *  common case and reads as one sentence whatever each operator's own
 *  coverage, which the table prints; any other reason is grouped only with
 *  the operators whose reason reads the same. */
export function withheldNotes(
  operators: readonly Pick<PlaceOperator, "agency_name" | "observed">[],
  comparability: ComparabilityThresholds,
  t: TFunction,
): string[] {
  const groups = new Map<string, Group>();
  for (const { agency_name, observed } of operators) {
    if (observed.shown) continue;
    const low = observed.reason === "coverage_low";
    const why = low ? null : withheldWhy(observed, comparability, t);
    const key = low ? "coverage_low" : `why:${why ?? ""}`;
    const group = groups.get(key) ?? { names: [], why, low };
    group.names.push(agency_name);
    groups.set(key, group);
  }
  return [...groups.values()].map(({ names: list, why, low }) => {
    const names = list.join(t("places.list_separator"));
    if (low) return t("places.observed.withheld_low", { names, min: formatNumber(comparability.min_coverage_pct) });
    return why == null ? t("places.observed.withheld_bare", { names }) : t("places.observed.withheld_for", { names, why });
  });
}
