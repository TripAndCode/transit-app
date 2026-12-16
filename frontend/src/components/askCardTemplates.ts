import { Bus, Clock, MapPin, Rows3, Scale, Target, TrendingUp, type LucideIcon } from "lucide-react";
import type { TFunction } from "i18next";

export type ParamSpec =
  | { kind: "route"; name: string; required?: boolean }
  | {
      kind: "metric";
      name: string;
      options: Array<{ value: string; label_key: string }>;
      default?: string;
    }
  | { kind: "limit"; name: string; min?: number; max?: number; default?: number }
  | { kind: "granularity"; name: string; default?: "day" | "week" | "month" };

export type CardTemplate = {
  /** Unique slug, used in user_summary fallback. */
  id: string;
  /** i18n key under `ask.card.<id>.title` */
  title_key: string;
  /** A line icon from the app's set, shown before the card's label. */
  icon: LucideIcon;
  /** Tool slug to dispatch (e.g. "top_n", "trend"). */
  tool: string;
  /** Static args merged into the final args (e.g. {"metric": "avg_delay"} when not user-selectable). */
  fixed_args?: Record<string, unknown>;
  /** Parameter inputs to render. */
  params: ParamSpec[];
  /** Renders the user_summary from current values. It becomes the user's
   *  question in the thread and a new thread's title, so a route reads by
   *  `routeName` (the caller's `useRouteNames().format`); the args keep the
   *  route_code. */
  buildSummary: (values: Record<string, unknown>, t: TFunction, routeName: (code: string) => string) => string;
  /** i18n key for the one line under an instant-run card on the landing,
   *  saying what the analysis lists. It describes the analysis, never a
   *  result, so it names no route and no figure. */
  description_key?: string;
};

/**
 * Builds the parameterized question card templates for the Ask dashboard, in
 * the landing's order: the cards that run at once, then those that need a
 * route, most general first.
 * Each `buildSummary` closure receives `t` at call-site (from the card
 * component), so the template list itself is locale-independent — safe to
 * call directly on every render (see `QuestionDock.tsx`/`AskTab.tsx`);
 * translation happens later via `t()`, not here.
 */
export function buildCardTemplates(): CardTemplate[] {
  return [
    {
      id: "top_delay",
      title_key: "ask.card.top_delay.title",
      icon: Clock,
      tool: "top_n",
      fixed_args: { metric: "avg_delay" },
      params: [{ kind: "limit", name: "k", min: 3, max: 20, default: 5 }],
      buildSummary: (v, t) => t("ask.card.top_delay.summary", { k: v.k ?? 5 }),
      description_key: "ask.card.top_delay.description",
    },
    {
      id: "ontime_rank",
      title_key: "ask.card.ontime_rank.title",
      icon: Target,
      tool: "on_time",
      fixed_args: {},
      params: [
        { kind: "limit", name: "k", min: 3, max: 20, default: 5 },
        {
          kind: "metric",
          name: "best_first",
          options: [
            { value: "true", label_key: "ask.card.ontime_rank.best" },
            { value: "false", label_key: "ask.card.ontime_rank.worst" },
          ],
          default: "false",
        },
      ],
      buildSummary: (v, t) =>
        t(v.best_first === "true" ? "ask.card.ontime_rank.summary_best" : "ask.card.ontime_rank.summary_worst", {
          k: v.k ?? 5,
        }),
      description_key: "ask.card.ontime_rank.description",
    },
    {
      id: "route_overview",
      title_key: "ask.card.route_overview.title",
      icon: Bus,
      tool: "route_stats",
      fixed_args: {},
      params: [{ kind: "route", name: "route_code", required: true }],
      buildSummary: (v, t, routeName) =>
        v.route_code
          ? t("ask.card.route_overview.summary", { route: routeName(String(v.route_code)) })
          : t("ask.card.route_overview.placeholder"),
    },
    {
      id: "route_trend",
      title_key: "ask.card.route_trend.title",
      icon: TrendingUp,
      tool: "trend",
      fixed_args: { metric: "avg_delay" },
      params: [
        { kind: "route", name: "route_code", required: true },
        { kind: "granularity", name: "granularity", default: "week" },
      ],
      buildSummary: (v, t, routeName) =>
        v.route_code
          ? t("ask.card.route_trend.summary", {
              route: routeName(String(v.route_code)),
              gran: t(
                `ask.card.param.granularity.${(v.granularity as string) ?? "week"}`,
              ),
            })
          : t("ask.card.route_trend.placeholder"),
    },
    {
      id: "weekday_vs_weekend",
      title_key: "ask.card.weekday_vs_weekend.title",
      icon: Scale,
      tool: "cmp_service",
      fixed_args: { metric: "avg_delay" },
      params: [{ kind: "route", name: "route_code", required: true }],
      buildSummary: (v, t, routeName) =>
        v.route_code
          ? t("ask.card.weekday_vs_weekend.summary", { route: routeName(String(v.route_code)) })
          : t("ask.card.weekday_vs_weekend.placeholder"),
    },
    {
      id: "stop_hotspots",
      title_key: "ask.card.stop_hotspots.title",
      icon: MapPin,
      tool: "segment_hotspots",
      params: [{ kind: "route", name: "route", required: true }],
      buildSummary: (v, t, routeName) => v.route
        ? t("ask.card.stop_hotspots.summary", { route: routeName(String(v.route)) })
        : t("ask.card.stop_hotspots.title"),
    },
    {
      id: "stop_patterns",
      title_key: "ask.card.stop_patterns.title",
      icon: Rows3,
      tool: "route_stop_patterns",
      params: [{ kind: "route", name: "route", required: true }],
      buildSummary: (v, t, routeName) =>
        v.route ? t("ask.card.stop_patterns.summary", { route: routeName(String(v.route)) }) : t("ask.card.stop_patterns.title"),
    },
  ];
}

export function defaultsFor(tpl: CardTemplate): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const p of tpl.params) {
    if (p.kind === "limit") out[p.name] = p.default ?? 5;
    else if (p.kind === "granularity") out[p.name] = p.default ?? "week";
    else if (p.kind === "metric") out[p.name] = p.default ?? p.options[0].value;
    // route stays unset (null) — required check will surface it
  }
  return out;
}

/** True if this template requires a route pick before it can dispatch —
 *  used to split templates into instant-run cards vs. route-picker pills
 *  on the Ask tab's landing state. */
export function needsRoute(tpl: CardTemplate): boolean {
  return tpl.params.some((p) => p.kind === "route" && p.required);
}

/** One run of a card: the tool, its arguments, and the line the thread shows
 *  as the question. */
export type CardSubmission = { tool: string; args: Record<string, unknown>; user_summary: string };

/** The arguments a card sends to its tool: its fixed arguments under the
 *  chosen values. A metric picker holds its choice as a string, and the
 *  on-time ranking's tool takes its order as a boolean. */
export function cardArgs(tpl: CardTemplate, values: Record<string, unknown>): Record<string, unknown> {
  const args = { ...tpl.fixed_args, ...values };
  if (typeof args.best_first === "string") args.best_first = args.best_first === "true";
  return args;
}

/** One run of a card with the chosen values. */
export function cardSubmission(
  tpl: CardTemplate,
  values: Record<string, unknown>,
  t: TFunction,
  routeName: (code: string) => string,
): CardSubmission {
  return { tool: tpl.tool, args: cardArgs(tpl, values), user_summary: tpl.buildSummary(values, t, routeName) };
}

/** The route a route analysis runs on. The scope bar's routes bound every
 *  analysis, and some route tools intersect the pick with them while others
 *  replace them, so a pick outside the scope would make the analyses disagree:
 *  it counts as no pick, and a scope of one route is that route. */
export function effectiveRoute(picked: string | null, scopeRoutes: readonly string[]): string | null {
  if (scopeRoutes.length === 0) return picked;
  if (picked != null && scopeRoutes.includes(picked)) return picked;
  return scopeRoutes.length === 1 ? scopeRoutes[0] : null;
}

/** A card's values with each route argument bounded by {@link effectiveRoute}. */
export function scopedValues(
  tpl: CardTemplate,
  values: Record<string, unknown>,
  scopeRoutes: readonly string[],
): Record<string, unknown> {
  if (scopeRoutes.length === 0) return values;
  const out = { ...values };
  for (const p of tpl.params) {
    if (p.kind !== "route") continue;
    const v = values[p.name];
    out[p.name] = effectiveRoute(typeof v === "string" && v ? v : null, scopeRoutes);
  }
  return out;
}
