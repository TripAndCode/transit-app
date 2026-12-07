import { useMutation, useQuery, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { ApiError, apiGet, apiPost } from "../../api/client";
import type { DefinitionMeta } from "../../api/types";
import type { ScopeApplied } from "../scope/scopePhrases";

export const GRADES = ["A", "B", "C", "D", "F"] as const;
export type Grade = (typeof GRADES)[number];

export type ReportCardMetric = "on_time_pct" | "early_pct" | "ewt_min" | "bunching_pct" | "service_delivered_pct";

/** Why a route-month has no letter: a gate it failed, or `not_judged` with
 *  each figure it lacks in `missing`. */
export type NotGradedReason =
  | "no_data"
  | "zero_delay_feed"
  | "too_few_observations"
  | "coverage_unknown"
  | "coverage_low"
  | "ci_wide"
  | "not_judged";

/** One figure on a card: rates in percent, excess wait in minutes, to a tenth
 *  as judged. `letter` is its band, or for the service-delivered rate the best
 *  letter it allows; `graded` whether the route's class is graded on it. */
interface SubScore {
  metric: ReportCardMetric;
  value: number | null;
  ci_low: number | null;
  ci_high: number | null;
  letter: Grade | null;
  graded: boolean;
  missing: string | null;
}

export interface RouteCard {
  route_code: string;
  month: string;
  frequency: "high" | "low";
  grade: Grade | null;
  not_graded: NotGradedReason | null;
  observations: number;
  floor: number;
  trips_observed: number | null;
  planned_trips: number | null;
  coverage_pct: number | null;
  on_time_ci_low: number | null;
  on_time_ci_high: number | null;
  missing: { metric: ReportCardMetric; reason: string }[];
  subscores: SubScore[];
  raise_to: { metric: ReportCardMetric; value: number; target: number }[];
}

interface GradingRules {
  ewt_min_edges: number[];
  bunching_pct_edges: number[];
  on_time_pct_edges: number[];
  early_pct_edges: number[];
  truancy_cap_pct: number;
  truancy_fail_pct: number;
  min_observations: number;
}

/** The issue a month's cards are served from: stored when an admin issued
 *  them, so they read the same after any later re-analysis.
 *  `live_sourced_days` counts the month's days whose observations came mostly
 *  from the live path, not the archive, when it was issued. */
export interface ReportCardIssue {
  issue_id: number;
  issued_at: string;
  method_version: string;
  live_sourced_days: number;
  note: string | null;
}

export interface RouteReportCardResponse {
  month: string;
  latest_month: string;
  /** Null when the route was neither observed nor planned that month. */
  card: RouteCard | null;
  /** The month and the ones before it, oldest first. */
  history: { month: string; grade: Grade | null; not_graded: NotGradedReason | null }[];
  rules: GradingRules;
  definition: DefinitionMeta;
  /** Null when the month is not issued, its cards computed from the current aggregates. */
  issued: ReportCardIssue | null;
  /** Every field false: a card reads its own month, none of the shared scope. */
  scope_applied?: ScopeApplied;
}

export interface ReportCardListResponse {
  month: string;
  latest_month: string;
  cards: RouteCard[];
  rules: GradingRules;
  definition: DefinitionMeta;
  /** Null when the month is not issued, its cards computed from the current aggregates. */
  issued: ReportCardIssue | null;
  /** Every field false: a card reads its own month, none of the shared scope. */
  scope_applied?: ScopeApplied;
}

/** The council report's route grades for its period: the stored cards of
 *  the newest issued month the period reaches; or, when none of those is
 *  issued, the newest of them, named; or no month, when the period reaches
 *  no closed month. A month is never computed for it. */
export type CouncilReportCardsResponse =
  | { state: "issued"; month: string; issued: ReportCardIssue; cards: RouteCard[]; definition: DefinitionMeta; rules: GradingRules }
  | { state: "not_issued"; month: string; issued: null; cards: []; definition: null; rules: null }
  | { state: "no_closed_month"; month: null; issued: null; cards: []; definition: null; rules: null };

function monthQuery(month: string | null): string {
  return month ? `?month=${encodeURIComponent(month)}` : "";
}

export function reportCardListPath(agencyId: number, month: string | null, csv = false): string {
  const params = new URLSearchParams();
  if (month) params.set("month", month);
  if (csv) params.set("format", "csv");
  const query = params.toString();
  return `/api/${agencyId}/report-cards${query ? `?${query}` : ""}`;
}

/** One route's card for *month*, the newest closed month when null. While
 *  another month of the same route loads, its last card stands in; another
 *  route's never does, so no route is shown under another's grade. */
export function useRouteReportCard(
  agencyId: number | null,
  route: string | null,
  month: string | null,
): UseQueryResult<RouteReportCardResponse> {
  return useQuery({
    queryKey: ["route-report-card", agencyId, route, month],
    queryFn: ({ signal }) =>
      apiGet<RouteReportCardResponse>(
        `/api/${agencyId}/routes/${encodeURIComponent(route ?? "")}/report-card${monthQuery(month)}`,
        { signal },
      ),
    enabled: agencyId != null && route != null,
    staleTime: 5 * 60 * 1000,
    placeholderData: (previous, previousQuery) =>
      previousQuery?.queryKey[1] === agencyId && previousQuery?.queryKey[2] === route ? previous : undefined,
  });
}

/** Every route's card for *month*, the newest closed month when null. While
 *  another month of the same agency loads, its last list stands in (the view
 *  dims it); another agency's never does. */
export function useReportCards(agencyId: number | null, month: string | null): UseQueryResult<ReportCardListResponse> {
  return useQuery({
    queryKey: ["report-cards", agencyId, month],
    queryFn: ({ signal }) => apiGet<ReportCardListResponse>(reportCardListPath(agencyId as number, month), { signal }),
    enabled: agencyId != null,
    staleTime: 5 * 60 * 1000,
    placeholderData: (previous, previousQuery) => (previousQuery?.queryKey[1] === agencyId ? previous : undefined),
  });
}

/** The council report's route grades for its resolved period *from* to *to*. */
export function useCouncilReportCards(agencyId: number, from: string, to: string): UseQueryResult<CouncilReportCardsResponse> {
  return useQuery({
    queryKey: ["council-report-cards", agencyId, from, to],
    queryFn: ({ signal }) =>
      apiGet<CouncilReportCardsResponse>(`/api/${agencyId}/report-cards/council?${new URLSearchParams({ from, to })}`, { signal }),
    staleTime: 5 * 60 * 1000,
  });
}

function issuesPath(agencyId: number): string {
  return `/api/admin/agencies/${agencyId}/report-card-issues`;
}

function useRefetchCards() {
  const qc = useQueryClient();
  return () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: ["report-cards"] }),
      qc.invalidateQueries({ queryKey: ["route-report-card"] }),
      qc.invalidateQueries({ queryKey: ["council-report-cards"] }),
    ]);
}

/** Issue *month*'s cards, so the list, each route's card and the council
 *  report's grades serve them as issued. */
export function useIssueReportCards(agencyId: number) {
  const refetch = useRefetchCards();
  return useMutation({
    mutationFn: ({ month, note }: { month: string; note: string }) =>
      apiPost(issuesPath(agencyId), { month, note: note.trim() || null }),
    onSuccess: refetch,
  });
}

/** Withdraw an issue, for a reason the request must give; its month is computed again. */
export function useWithdrawReportCardIssue(agencyId: number) {
  const refetch = useRefetchCards();
  return useMutation({
    mutationFn: ({ issueId, reason }: { issueId: number; reason: string }) =>
      apiPost(`${issuesPath(agencyId)}/${issueId}/withdraw`, { reason }),
    onSuccess: refetch,
  });
}

/** The `code` a report-card refusal names, with the date the aggregates
 *  reach for `aggregates_behind` and the issue for `issue_unreadable`; null
 *  for any other failure. */
export function issueRefusal(err: unknown): { code: string; builtThrough: string | null; issueId: number | null } | null {
  if (!(err instanceof ApiError)) return null;
  try {
    const detail: unknown = JSON.parse(err.body)?.detail;
    if (!detail || typeof detail !== "object" || typeof (detail as { code?: unknown }).code !== "string") return null;
    const { code, built_through, issue_id } = detail as { code: string; built_through?: unknown; issue_id?: unknown };
    return {
      code,
      builtThrough: typeof built_through === "string" ? built_through : null,
      issueId: typeof issue_id === "number" ? issue_id : null,
    };
  } catch {
    return null;
  }
}
