import { parseScope } from "../../api/scope";
import type { ConvMessage } from "../../api/types";
import type { PhraseCtx } from "../../components/scope/scopePhrases";
import { answeredParams } from "./cardHome";
import { threadConditionLabels } from "./notebookConditions";

// Stands in for a period the record does not hold; its token is dropped.
const NO_PERIOD = { from: "2000-01-01", to: "2000-01-01" };

/** The conditions an answer was computed under, as tags beside its heading:
 *  the operator, then what the card's dispatch recorded, in the scope bar's
 *  order. A period or routes the record does not hold are left out rather
 *  than shown at a default the answer may not have used, and a reply no card
 *  dispatch answered names only the operator. */
export function resultConditionTags(message: ConvMessage | undefined, ctx: PhraseCtx): string[] {
  if (!message) return [];
  const { conditions } = message;
  if (!conditions) return ctx.agencyName ? [ctx.agencyName] : [];
  const args = message.args ?? {};
  const params = answeredParams(args, conditions);
  const hasPeriod = params.has("from") && params.has("to");
  const hasRoutes = conditions.routes !== undefined || typeof args.route === "string" || typeof args.route_code === "string";
  return threadConditionLabels(parseScope(params, NO_PERIOD), ctx)
    .filter((part) => (part.key !== "period" || hasPeriod) && (part.key !== "routes" || hasRoutes))
    .map((part) => part.label);
}
