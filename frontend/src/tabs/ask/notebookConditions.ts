import type { Scope } from "../../api/scope";
import { barConditions } from "../../components/scope/barConditions";
import { scopeTokens, type PhraseCtx, type TokenKey } from "../../components/scope/scopePhrases";
import { translationT } from "../../utils/filterValueLabels";
import { THREAD_SCOPE_APPLIED } from "./filterCtx";

/** The sentence above the notebook naming the conditions the next analysis
 *  runs under: the operator, then what a thread stores, in the scope bar's
 *  order. A condition a thread does not store never runs, so it is never
 *  named here, even when the screen holds a value for it. */
export function notebookConditions(scope: Scope, ctx: PhraseCtx): string {
  const parts = threadConditionLabels(scope, ctx).map((part) => part.label);
  const separator = translationT(ctx.t, "ask.landing.condition_separator");
  return translationT(ctx.t, "ask.landing.conditions", { scope: parts.join(separator) });
}

/** The operator, then each condition a thread stores, as words in the scope
 *  bar's order. */
export function threadConditionLabels(scope: Scope, ctx: PhraseCtx): { key: TokenKey; label: string }[] {
  const layout = barConditions(scope, THREAD_SCOPE_APPLIED, null, null);
  const labels = new Map(scopeTokens(layout.shown, ctx).map((token) => [token.key, token.label]));
  const conditions = layout.conditions
    .filter((c) => !c.unused)
    .flatMap((c) => {
      const label = labels.get(c.key);
      return label ? [{ key: c.key, label }] : [];
    });
  return ctx.agencyName ? [{ key: "agency", label: ctx.agencyName }, ...conditions] : conditions;
}
