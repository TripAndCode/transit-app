import type { TFunction } from "i18next";
import type { Route } from "../api/types";
import type { RouteTerminals } from "../api/routeDisplayName";
import { routeTerminalsText, routeWhereText, type RouteNames } from "../api/useRouteNames";
import { searchKey } from "../utils/searchText";
import { scoreContains, scoreMatch } from "./commandPaletteMatch";

/** Puts a match on a route's destination or origin below every match on a
 *  route's name, whatever the two scores. */
const SECONDARY_PENALTY = 1000;

/** One palette row: the variants of one route name that the query found. */
export type RouteRow = { codes: string[]; label: string; sublabel?: string; badge?: string; score: number };

type MatchedPlace = { kind: "destination" | "origin"; value: string };
type VariantMatch = { score: number; place: MatchedPlace | null };

function variantMatch(query: string, label: string, route: Route): VariantMatch | null {
  const named = scoreMatch(query, label);
  if (named != null) return { score: named, place: null };
  const places: MatchedPlace[] = [
    ...[route.destination_name, ...(route.trip_headsigns ?? [])].map((value) => ({ kind: "destination" as const, value: value ?? "" })),
    { kind: "origin", value: route.origin_name ?? "" },
  ];
  let best: VariantMatch | null = null;
  for (const place of places) {
    if (!place.value) continue;
    const score = scoreContains(query, place.value);
    if (score != null && (best == null || score - SECONDARY_PENALTY > best.score)) {
      best = { score: score - SECONDARY_PENALTY, place };
    }
  }
  return best;
}

function routeLabel(code: string, names: RouteNames): string {
  return names.data.get(code) ?? names.format(code);
}

function oneWay(terminals: RouteTerminals | null): terminals is RouteTerminals & { to: string } {
  return terminals != null && !terminals.loop && terminals.to != null;
}

/** Where the row's variants run, and how many there are. A loop or a route
 *  without terminals never counts as sharing an end with another. */
function variantsText(codes: string[], names: RouteNames, t: TFunction): Pick<RouteRow, "sublabel" | "badge"> {
  if (codes.length === 1) {
    const parts = names.parts.get(codes[0]);
    return { sublabel: (parts && routeWhereText(parts, t)) ?? undefined };
  }
  const count = codes.length;
  const terminals = codes.map((code) => names.parts.get(code)?.terminals ?? null);
  if (terminals.every(oneWay)) {
    const origins = new Set(terminals.map((e) => e.from));
    const destinations = [...new Set(terminals.map((e) => e.to))];
    if (origins.size === 1 && destinations.length === 1) {
      return { sublabel: routeTerminalsText(terminals[0], t), badge: t("palette.route.variants", { count }) };
    }
    if (destinations.length === 1) {
      return { sublabel: t("palette.route.bound_for", { to: destinations[0] }), badge: t("palette.route.origins_differ", { count }) };
    }
    if (origins.size === 1) {
      const to = destinations.join(t("palette.route.destination_separator"));
      return { sublabel: t("common.route_ends", { from: terminals[0].from, to }), badge: t("palette.route.destinations_differ", { count }) };
    }
  }
  return { badge: t("palette.route.variants", { count }) };
}

function placeText(place: MatchedPlace, t: TFunction): string {
  return t(place.kind === "destination" ? "palette.route.matched_destination" : "palette.route.matched_origin", { name: place.value });
}

/**
 * The routes `query` finds, one row per route name. A route's name matches
 * as any palette label does; its destination, headsigns and origin match only
 * where they hold the query whole, and rank below every name match. A row
 * covers only the variants that matched, and says which place matched when
 * the name did not.
 */
export function routeRows(routes: Route[], names: RouteNames, query: string, t: TFunction): RouteRow[] {
  if (!searchKey(query)) return [];
  const groups = new Map<string, { codes: string[]; best: VariantMatch }>();
  for (const route of routes) {
    const code = route.route_code;
    if (!code) continue;
    const label = routeLabel(code, names);
    const match = variantMatch(query, label, route);
    if (!match) continue;
    const group = groups.get(label);
    if (!group) {
      groups.set(label, { codes: [code], best: match });
      continue;
    }
    if (!group.codes.includes(code)) group.codes.push(code);
    if (match.score > group.best.score) group.best = match;
  }
  return [...groups]
    .map(([label, { codes, best }]) => {
      const text = variantsText(codes, names, t);
      const sublabel = best.place ? placeText(best.place, t) : text.sublabel;
      return { codes, label, sublabel, badge: text.badge, score: best.score };
    })
    .sort((a, b) => b.score - a.score || a.label.localeCompare(b.label, "ja"));
}

/** A remembered row rebuilt from its codes, keeping those still in the
 *  agency's routes; null when none are. */
export function routeRowFor(codes: string[], routes: Route[], names: RouteNames, t: TFunction): RouteRow | null {
  const wanted = new Set(codes);
  const present = [...new Set(routes.flatMap((r) => (r.route_code && wanted.has(r.route_code) ? [r.route_code] : [])))];
  if (!present.length) return null;
  return { codes: present, label: routeLabel(present[0], names), ...variantsText(present, names, t), score: 0 };
}
