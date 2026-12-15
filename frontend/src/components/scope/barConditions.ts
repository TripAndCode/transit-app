import type { Scope } from "../../api/scope";
import { conditionUsed, tokenChanged, type ConditionKey, type ScopeApplied } from "./scopePhrases";

export type BarLayout = {
  /** The scope the bar shows: an hour the screen reads as its band is left out. */
  shown: Scope;
  conditions: { key: ConditionKey; unused: boolean; changed: boolean; locked?: true }[];
  /** The scope holds an hour the screen does not take, though it reads the band. */
  unusedHour: boolean;
  /** The routes are exactly the route page's own route. */
  onPageRoute: boolean;
};

const BAR_ORDER: readonly ConditionKey[] = ["period", "days", "service", "time", "routes", "stop", "dir", "tolerance", "early"];

/** Whether the bar has this condition at all: what `scopeTokens` names, and
 *  the timetable even at "all", so every screen that counts by timetable
 *  says which one its figures cover. */
function present(key: ConditionKey, scope: Scope): boolean {
  switch (key) {
    case "stop":
      return Boolean(scope.stop);
    case "dir":
      return scope.dir != null;
    case "early":
      return scope.early != null;
    default:
      return true;
  }
}

/** Which conditions the scope bar shows, and how. A condition the screen does
 *  not use stays only while it differs from its default, greyed, so the reader
 *  can see and reset it; left at its default it is hidden. Before the screen's
 *  first answer (`applied` unknown) every condition counts as used. A locked
 *  condition is one the screen fixes itself: always shown, at the screen's
 *  value, whatever the scope holds. */
export function barConditions(
  scope: Scope,
  applied: ScopeApplied,
  resetPeriod: Pick<Scope, "from" | "to"> | null,
  pageRoute: string | null,
  locked: ReadonlySet<ConditionKey> = new Set(),
): BarLayout {
  const onPageRoute = pageRoute != null && scope.routes.length === 1 && scope.routes[0] === pageRoute;
  const unusedHour = !locked.has("time") && scope.hour != null && applied?.hour === false && applied?.time_band !== false;
  const shown = unusedHour ? { ...scope, hour: null } : scope;
  const conditions = BAR_ORDER.filter((key) => locked.has(key) || present(key, shown)).flatMap((key) => {
    if (locked.has(key)) return [{ key, unused: false, changed: false, locked: true as const }];
    const used = conditionUsed(key, applied);
    const changed = key === "routes" && onPageRoute ? false : tokenChanged(key, shown, resetPeriod);
    return used || changed ? [{ key, unused: !used, changed }] : [];
  });
  return { shown, conditions, unusedHour, onPageRoute };
}
