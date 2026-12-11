import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiDelete, apiGet, apiPatch, apiPost, apiPostFile } from "./client";
import { useLocalizedQuery } from "./hooks";

/** What `admin_audit.before`/`after` can hold: one row's column map, or the
 *  rows of a policy table replaced wholesale. Both shapes are stored. */
export type AuditSnapshot = Record<string, unknown> | Record<string, unknown>[] | null;

export type AdminUser = {
  user_id: number;
  email: string;
  name: string | null;
  avatar_url: string | null;
  role: "user" | "admin";
  suspended_at: string | null;
  /** Set by an admin soft-delete, which is final: the server refuses any
   *  further change to the row, so the UI offers none. */
  deleted_at: string | null;
  llm_approved: boolean;
  created_at: string;
};

type AdminUserList = { users: AdminUser[]; total: number };

export type UserPatchBody = { role?: string; suspended?: boolean; llm_approved?: boolean };

/** Paginated/filterable admin user list (q, role, suspended, llmApproved, limit/offset). */
export function useAdminUsers(params: {
  q?: string;
  role?: string;
  suspended?: string;
  llmApproved?: string;
  limit?: number;
  offset?: number;
}) {
  const qs = new URLSearchParams();
  if (params.q) qs.set("q", params.q);
  if (params.role) qs.set("role", params.role);
  if (params.suspended) qs.set("suspended", params.suspended);
  if (params.llmApproved) qs.set("llm_approved", params.llmApproved);
  if (params.limit != null) qs.set("limit", String(params.limit));
  if (params.offset != null) qs.set("offset", String(params.offset));
  return useQuery({
    queryKey: ["adminUsers", params],
    queryFn: ({ signal }) => apiGet<AdminUserList>(`/api/admin/users?${qs}`, { signal }),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
}

async function patchUser(uid: number, body: UserPatchBody) {
  return apiPatch<AdminUser>(`/api/admin/users/${uid}`, body);
}

async function deleteUser(uid: number) {
  await apiDelete(`/api/admin/users/${uid}`);
}

async function bulkPatchUsers(ids: number[], patch: UserPatchBody) {
  return apiPatch<AdminUser[]>("/api/admin/users/bulk", { ids, patch });
}

/** Server-side effects of a user mutation beyond the user rows: a suspend or a
 *  delete ends the user's sessions, and an approval, a suspend or a delete
 *  changes the board's pending-approvals count. */
function invalidateUserEffects(qc: ReturnType<typeof useQueryClient>) {
  qc.invalidateQueries({ queryKey: ["adminUserSessions"] });
  qc.invalidateQueries({ queryKey: ["adminBoard"] });
}

/** Mutation: PATCH a user's role/suspended flag. */
export function usePatchUser() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ uid, body }: { uid: number; body: UserPatchBody }) => patchUser(uid, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["adminUsers"] });
      // Prefix match — at most one detail query is ever mounted, so this is
      // cheap, and it doesn't depend on the detail page's uid key staying a
      // string (unlike reconstructing ["adminUser", String(uid)] here).
      qc.invalidateQueries({ queryKey: ["adminUser"] });
      invalidateUserEffects(qc);
    },
  });
}

/** Mutation: PATCH one patch across many users in a single transaction. The undo flow
 * (AdminUsersPage) re-invokes this with the inverse patch over the same ids. */
export function useBulkPatchUsers() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ ids, patch }: { ids: number[]; patch: UserPatchBody }) => bulkPatchUsers(ids, patch),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["adminUsers"] });
      qc.invalidateQueries({ queryKey: ["adminUser"] });
      invalidateUserEffects(qc);
    },
  });
}

/** Mutation: soft-delete a user. */
export function useDeleteUser() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (uid: number) => deleteUser(uid),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["adminUsers"] });
      // Evict rather than invalidate: the caller navigates away from the
      // detail page on delete, so refetching the just-deleted row first
      // would only be a wasted request.
      qc.removeQueries({ queryKey: ["adminUser"] });
      invalidateUserEffects(qc);
    },
  });
}

// ── Agency admin types ────────────────────────────────────────────────────

export type AdminAgency = {
  agency_id: number;
  agency_name: string;
  feed_url: string;
  static_url: string | null;
  /** How the timetable is fetched from `static_url`; a reload needs both. */
  static_strategy: string | null;
  ingest_strategy: string | null;
  trip_id_pattern: string | null;
  /** The agency's GTFS-RT Service Alerts feed, fetched by the server; null when none. */
  alerts_url: string | null;
  deleted_at: string | null;
};

type AgencyCreate = {
  agency_name: string;
  feed_url: string;
  static_url?: string | null;
  static_strategy?: string | null;
  ingest_strategy?: string | null;
  trip_id_pattern?: string | null;
  alerts_url?: string | null;
};

type AgencyPatch = Partial<Omit<AgencyCreate, "agency_name"> & { agency_name: string }>;

// ── Agency admin hooks ───────────────────────────────────────────────────

/** Re-reads the health snapshot and diagnostics bundle after any change to
 *  what they report. Repointing a feed discards its recorded RT-coverage
 *  verdicts, a new agency has no health row until the snapshot is re-read,
 *  and the health list carries deleted agencies too. */
function invalidateAgencyDiagnostics(qc: ReturnType<typeof useQueryClient>) {
  qc.invalidateQueries({ queryKey: ["adminAgencyDiagnostics"] });
  qc.invalidateQueries({ queryKey: ["adminAgenciesHealth"] });
}

/** Admin list of ALL agencies including soft-deleted. */
export function useAdminAgencies() {
  return useQuery({
    queryKey: ["adminAgencies"],
    queryFn: ({ signal }) => apiGet<AdminAgency[]>("/api/admin/agencies", { signal }),
  });
}

/** Mutation: create an agency via POST /api/agencies. */
export function useCreateAgencyAdmin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: AgencyCreate) => apiPost<AdminAgency>("/api/agencies", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["adminAgencies"] });
      qc.invalidateQueries({ queryKey: ["agencies"] });
      invalidateAgencyDiagnostics(qc);
    },
  });
}

/** Mutation: PATCH an agency. */
export function usePatchAgency() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: AgencyPatch }) =>
      apiPatch<AdminAgency>(`/api/agencies/${id}`, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["adminAgencies"] });
      qc.invalidateQueries({ queryKey: ["agencies"] });
      invalidateAgencyDiagnostics(qc);
    },
  });
}

/** Mutation: soft-delete an agency. */
export function useDeleteAgency() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => apiDelete(`/api/agencies/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["adminAgencies"] });
      qc.invalidateQueries({ queryKey: ["agencies"] });
      invalidateAgencyDiagnostics(qc);
    },
  });
}

/** Mutation: restore a soft-deleted agency. */
export function useRestoreAgency() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => apiPost<AdminAgency>(`/api/agencies/${id}/restore`, {}),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["adminAgencies"] });
      qc.invalidateQueries({ queryKey: ["agencies"] });
      invalidateAgencyDiagnostics(qc);
    },
  });
}

// ── Ops health ────────────────────────────────────────────────────────────

export type AgencyFreshnessItem = {
  agency_id: number;
  agency_name: string;
  last_analyzed_at: string | null;
  analyze_age_hours: number | null;
  agg_fresh: boolean;
  agg_behind_days: number;
  is_stale: boolean;
  data_to: string | null;
  clamp_pct: number | null;
};

type OpsHealth = {
  migrations: { applied: string | null; latest: string | null; behind: number } | null;
  agencies: AgencyFreshnessItem[];
  // False only when the agencies sub-check itself failed — distinguishes
  // "checked, zero agencies" from "check failed" (both give an empty array).
  agencies_ok: boolean;
  // The newest release `schema-up` recorded. Null with deploys_ok true means
  // none recorded yet; deploys_ok false means the lookup itself failed.
  last_deploy: { deployed_at: string; git_sha: string | null; migrations_applied: string[] } | null;
  deploys_ok: boolean;
};

export function useAdminOps() {
  return useQuery({
    queryKey: ["adminOps"],
    queryFn: ({ signal }) => apiGet<OpsHealth>("/api/admin/ops", { signal }),
    staleTime: 30_000,
  });
}

// ── Architecture docs (developer/internal page) ─────────────────────────

type ArchitectureDocSummary = {
  slug: string;
  title: string;
};

type ArchitectureDoc = ArchitectureDocSummary & {
  content: string;
};

/** The `/admin/architecture` page's sidebar index of `docs/features/*.md`.
 * Enumerated server-side (fresh glob per request), never hardcoded here. */
export function useArchitectureDocs() {
  return useLocalizedQuery({
    queryKey: ["adminArchitectureDocs"],
    queryFn: ({ signal }) => apiGet<ArchitectureDocSummary[]>("/api/admin/architecture/docs", { signal }),
    staleTime: 30_000,
  });
}

/** One feature doc's full Markdown content, fetched only once a sidebar
 * entry is selected. `slug === null` (nothing selected yet) disables the
 * query instead of firing a request for a not-yet-known doc. */
export function useArchitectureDoc(slug: string | null) {
  return useLocalizedQuery({
    queryKey: ["adminArchitectureDoc", slug],
    queryFn: ({ signal }) =>
      apiGet<ArchitectureDoc>(`/api/admin/architecture/docs/${encodeURIComponent(slug ?? "")}`, { signal }),
    enabled: slug != null,
    staleTime: 30_000,
  });
}

// ── Control board ────────────────────────────────────────────────────────

export type BoardCollector = {
  key: string;
  /** Server-side fallback name, used when the UI has no translation for `key`. */
  label: string;
  status: "ok" | "warn" | "down" | "unknown";
  last_success_at: string | null;
  /** The collector's own reason text, verbatim; shown only on request. */
  detail: string | null;
  /** The status check itself failed, so the state is not known at all. */
  check_failed: boolean;
  /** 24 hourly cells, oldest first: 1 where the collector was still known good. */
  history: number[];
};

export type BoardFreshnessDay = {
  date: string;
  state: "fresh" | "stale" | "missing";
  clamp_pct: number | null;
};

type BoardFreshnessRow = {
  agency_id: number;
  agency_name: string;
  /** The realtime feed's host; rows arrive grouped by it, an unknown host last. */
  upstream_host: string | null;
  days: BoardFreshnessDay[];
};

export type BoardAlert = {
  level: "warn" | "info";
  /** Translated as `admin.board.alert.<code>`; `text` is the untranslated
   *  server summary, rendered as-is for a code this build doesn't know. */
  code: string;
  params: Record<string, unknown>;
  text: string;
  href: string | null;
  /** What an acknowledgement is stored under on the server. */
  key: string;
  /** Whether any admin acknowledged this alert within the last week. */
  acked: boolean;
};

/** One `pipeline_runs` row: an ingest, promote, analyze, weather, static,
 *  RT field-coverage probe or retention-prune job, from the CLI or the cron
 *  path, including the ones the advisory lock displaced. */
export type PipelineRun = {
  run_id: number;
  /** `update` is the agencies page's chained update: its steps are rows of
   *  the other kinds. */
  kind: "ingest" | "promote" | "analyze" | "weather" | "static" | "update" | "probe" | "retention" | "places";
  /** Null for a fleet-wide job, and for one displaced before it resolved
   *  which agency it was for. */
  agency_id: number | null;
  agency_name: string | null;
  started_at: string;
  /** Null while `status` is `running`. */
  finished_at: string | null;
  /** `unchanged`: the job ran and found nothing newer to do (a timetable
   *  check that loaded no zip). */
  status: "running" | "ok" | "skipped" | "error" | "unchanged";
  rows: number | null;
  /** What the non-blocking lock acquire cost, for a run displaced by it. A
   *  probe round trip, not time queued -- there is no queue. */
  lock_probe_ms: number | null;
  error: string | null;
  requested_by: number | null;
  /** An analyze run's headline before and after a rebuild that a method
   *  version or fingerprint change forced; null on every other run. */
  rebuild_headline: RebuildHeadline | null;
};

/** One side of a rebuild's headline. A figure is null when no departure
 *  counted towards it. */
type HeadlineFigures = {
  on_time_pct: number | null;
  avg_delay_min: number | null;
  samples: number;
};

/** The agency's headline over the service dates it had built when the
 *  rebuild began (`first_day`–`last_day`), under the default on-time
 *  definition (`preset`), before and after the rebuild. */
export type RebuildHeadline = {
  first_day: string;
  last_day: string;
  preset: string | null;
  method_version: string;
  before: HeadlineFigures;
  after: HeadlineFigures;
};

export type AdminBoard = {
  collectors: BoardCollector[];
  freshness: BoardFreshnessRow[];
  migrations: { applied: string | null; latest: string | null; behind: number } | null;
  alerts: BoardAlert[];
  /** Today's runs (JST), so one poll covers the whole board. Empty both when
   *  nothing ran and when the table is unreadable. */
  runs: PipelineRun[];
};

type AdminRuns = { date: string; runs: PipelineRun[] };

/** The `/admin` entry page's single snapshot. Polled rather than pushed: the
 *  collectors and the staleness check behind it are cached snapshots on the
 *  server, so a short poll is as fresh as the data can be. Each subscriber
 *  with an interval runs its own timer, so a second reader of the same
 *  snapshot (the header's alert center) names its own, or none. */
export function useAdminBoard({ refetchInterval = 10_000 }: { refetchInterval?: number | false } = {}) {
  return useQuery({
    queryKey: ["adminBoard"],
    queryFn: ({ signal }) => apiGet<AdminBoard>("/api/admin/board", { signal }),
    refetchInterval,
  });
}

/** Acknowledges a board alert for every admin, by its key. The cached board
 *  marks it at once, so the bell's count drops without waiting for the next
 *  poll; the refetch that follows confirms it. */
export function useAckBoardAlert() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (key: string) => apiPost<void>(`/api/admin/board/alerts/${key}/ack`, {}),
    onSuccess: (_data, key) => {
      qc.setQueryData<AdminBoard>(["adminBoard"], (board) =>
        board && { ...board, alerts: board.alerts.map((alert) => (alert.key === key ? { ...alert, acked: true } : alert)) },
      );
      qc.invalidateQueries({ queryKey: ["adminBoard"] });
    },
  });
}

// ── Agency diagnostics (admin agency page) ───────────────────────────────

/** One entry of `rt_field_coverage_probes`. `probed` separates "never
 *  measured" from "measured and refuted"; `expired` marks a verdict past its
 *  TTL, which the read-side gate treats exactly like a missing one. */
export type RtFieldCoverage = {
  present: boolean;
  coverage_pct: number | null;
  sample_size: number | null;
  probed_at: string | null;
  expired: boolean;
  probed: boolean;
};

export type AgencyClampDay = { date: string; clamp_pct: number | null };

type AgencyStaticVersion = {
  version: string;
  /** When analyze last summarized this version, restamped by every run while
   *  it is current; not when the timetable was loaded. */
  analyzed_at: string | null;
  trips: number | null;
  vehicle_km: number | null;
  /** Null for a superseded version: the raw static rows a route count needs
   *  are replaced wholesale on every load, so only the current one has them. */
  routes: number | null;
  calendar_until: string | null;
  is_current: boolean;
};

export type AgencyStandard = {
  route_code: string;
  metric_type: string;
  threshold_value: number;
  bonus_malus_rate: number;
};

/** A `route_code` of null is the agency's default weight row. */
export type AgencyWeight = { route_code: string | null; weight: number };

/** Why a scorecard figure is null (pipeline/feed_quality.py's `Missing`). */
export type FeedQualityMissing =
  | "coverage_unknown"
  | "no_plan_observed"
  | "no_plan"
  | "no_stop_plan"
  | "no_data"
  | "archive_stamped"
  | "no_header"
  | "feed_cannot_report"
  | "not_recorded"
  | "not_validated"
  | "undated_polls"
  | "no_service_hours"
  | "live_sampled"
  | "no_poll_interval"
  | "no_peer";

/** One GTFS-RT validator rule's counts over a month's validated days. */
type ValidatorRule = {
  severity: string;
  title: string;
  occurrences: number;
  files_with_rule: number;
  days: number;
};

/** A criterion of the month's grade (pipeline/feed_quality_grade.py's `CRITERIA`). */
type FeedQualityCriterion = "rt_completeness" | "stale_polls" | "clamp" | "field_coverage";

/** A field the RT field-coverage probe judges (pipeline/strategies/static_join.py's `RT_COVERAGE_FIELDS`). */
type RtCoverageField = "stop_id" | "arr_delay" | "schedule_relationship_trip" | "schedule_relationship_stop";

/** One month of an agency's feed-quality scorecard. Each figure is null
 *  exactly when its `*_missing` reason is set. The grade is null exactly
 *  when `grade_missing` names a criterion whose figure the month lacks. The
 *  validator and poll figures are all null, reasons included, for a month
 *  built before they existed, and never enter the grade. */
export type AgencyFeedQualityMonth = {
  month: string;
  through_date: string;
  covered_days: number;
  window_days: number;
  observed_trips: number | null;
  planned_trips: number | null;
  rt_completeness_pct: number | null;
  rt_completeness_missing: FeedQualityMissing | null;
  observed_stop_events: number | null;
  planned_stop_events: number | null;
  stop_plan_days: number;
  stop_completeness_pct: number | null;
  stop_completeness_missing: FeedQualityMissing | null;
  message_age_polls: number;
  message_age_undated_polls: number;
  message_age_stale_polls: number | null;
  message_age_stale_pct: number | null;
  message_age_p50_sec: number | null;
  message_age_p95_sec: number | null;
  message_age_missing: FeedQualityMissing | null;
  raw_samples: number;
  clamp_count: number;
  clamp_pct: number | null;
  clamp_missing: FeedQualityMissing | null;
  stop_time_updates: number;
  stop_id_pct: number | null;
  arr_delay_pct: number | null;
  schedule_relationship_trip_pct: number | null;
  schedule_relationship_stop_pct: number | null;
  field_coverage_missing: FeedQualityMissing | null;
  vehicle_positions_available: boolean | null;
  vehicle_positions_missing: FeedQualityMissing | null;
  validator_ok_days: number | null;
  validator_failed_days: number | null;
  validator_files_validated: number | null;
  validator_rules: Record<string, ValidatorRule> | null;
  validator_missing: FeedQualityMissing | null;
  validator_ingested_at: string | null;
  poll_days: number | null;
  in_service_min: number | null;
  poll_interval_sec: number | null;
  polls_in_service: number | null;
  polls_expected: number | null;
  poll_success_pct: number | null;
  /** Outage minutes inside service the feed is answerable for. */
  feed_outage_min: number | null;
  feed_outage_longest_min: number | null;
  /** Outage minutes no agency was polled in for more than 5 minutes: the collector's, not the feed's. */
  collector_outage_min: number | null;
  collector_outage_longest_min: number | null;
  polls_missing: FeedQualityMissing | null;
  outage_missing: FeedQualityMissing | null;
  peer_rows: number | null;
  grade: "A" | "B" | "C" | "D" | "F" | null;
  grade_failing: FeedQualityCriterion[];
  grade_missing: { criterion: FeedQualityCriterion; reason: FeedQualityMissing }[];
  /** The fields `field_coverage` fails on, when it fails on any. */
  grade_failing_fields: RtCoverageField[];
};

type AgencyDiagnostics = {
  agency_id: number;
  agency_name: string;
  feed_url: string;
  static_url: string | null;
  ingest_strategy: string | null;
  deleted_at: string | null;
  freshness: "fresh" | "stale" | "unknown";
  last_analyzed_at: string | null;
  latest_data_date: string | null;
  last_capture_at: string | null;
  rt_coverage: { fields: Record<string, RtFieldCoverage>; complete: boolean; last_probed_at: string | null };
  static_versions: AgencyStaticVersion[];
  clamp_history: AgencyClampDay[];
  weather_station: { station_id: string; station_name: string; source: string; note: string | null } | null;
  standards: AgencyStandard[];
  standards_count: number;
  weights: AgencyWeight[];
  weights_coverage: { routes_with_weights: number; routes_total: number };
  /** Newest month first, up to six. */
  feed_quality: AgencyFeedQualityMonth[];
};

/** One step of an operator's run, as the server reads it from the step rows
 *  filed under the run. `pending`: the run has not reached it yet;
 *  `not_run`: the run ended before it; `unchanged`: a timetable check that
 *  loaded nothing newer. */
export type AgencyRunStep = {
  step: "static" | "ingest" | "analyze";
  status: "pending" | "running" | "ok" | "unchanged" | "skipped" | "error" | "not_run";
  started_at: string | null;
  finished_at: string | null;
  /** Routes in the loaded timetable for `static`; realtime rows for `ingest`. */
  rows: number | null;
  error: string | null;
};

/** An agency's newest operator-triggered run: a chained update (`update`), a
 *  timetable reload (`static`), or a re-aggregation (`ingest`/`analyze`). */
export type AgencyRun = {
  run_id: number;
  kind: string;
  /** `unchanged`: a timetable reload on its own that loaded nothing newer. */
  status: "running" | "ok" | "unchanged" | "skipped" | "error";
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  steps: AgencyRunStep[];
};

export type AgencyHealthRow = {
  agency_id: number;
  agency_name: string;
  feed_url: string;
  ingest_strategy: string | null;
  deleted_at: string | null;
  freshness: "fresh" | "stale" | "unknown";
  latest_data_date: string | null;
  last_analyzed_at: string | null;
  last_capture_at: string | null;
  rt_coverage: {
    complete: boolean;
    present_count: number;
    field_count: number;
    probed: boolean;
    last_probed_at: string | null;
  };
  clamp_history: AgencyClampDay[];
  static_version: { version: string; analyzed_at: string | null } | null;
  /** JST day (`YYYY-MM-DD`) the current timetable was loaded, when known. */
  static_loaded_on: string | null;
  /** A job is working on this agency; a new run would be refused. */
  in_flight: boolean;
  latest_run: AgencyRun | null;
};

/** How often the health snapshot is re-read while an operator's run is in
 *  flight: often enough that a step finishing shows within a few seconds. */
const RUN_POLL_MS = 3_000;

/** How often it is re-read while only some other job (a cron sweep) is
 *  working on an agency: just often enough to re-enable the buttons it holds. */
const BUSY_POLL_MS = 30_000;

/** The health query's poll interval, on only while some agency has a job in
 *  flight, so an idle page makes no requests. `in_flight` is the server's own
 *  rule (the one a press is refused by), so a run row left `running` by a
 *  process that died stops counting when the server stops counting it. */
export function healthRefetchInterval(rows: readonly AgencyHealthRow[] | undefined): number | false {
  const inFlight = (rows ?? []).filter((row) => row.in_flight);
  if (inFlight.length === 0) return false;
  return inFlight.some((row) => row.latest_run?.status === "running") ? RUN_POLL_MS : BUSY_POLL_MS;
}

/** Health columns for every agency in one request — the list must not cost one
 *  diagnostics call per row. Each row also carries the agency's latest run,
 *  which is why the query polls while one is in flight. */
export function useAgenciesHealth() {
  return useQuery({
    queryKey: ["adminAgenciesHealth"],
    queryFn: ({ signal }) => apiGet<AgencyHealthRow[]>("/api/admin/agencies/health", { signal }),
    staleTime: 30_000,
    refetchInterval: (query) => healthRefetchInterval(query.state.data),
  });
}

/** The full diagnostics bundle for one agency, fetched only once its drawer
 *  is open. `runFinishedAt` is the agency's latest run's end: a run that
 *  finishes while the drawer is open changes what the bundle reports (the
 *  timetable version, the data's last day), so it re-reads it. */
export function useAgencyDiagnostics(agencyId: number | null, runFinishedAt: string | null = null) {
  return useQuery({
    queryKey: ["adminAgencyDiagnostics", agencyId, runFinishedAt],
    queryFn: ({ signal }) =>
      apiGet<AgencyDiagnostics>(`/api/admin/agencies/${agencyId}/diagnostics`, { signal }),
    enabled: agencyId != null,
    // The same agency's previous bundle stays up while the re-read is in
    // flight, so a run ending does not blank the drawer; another agency's
    // never stands in for this one's.
    placeholderData: (previous, previousQuery) =>
      previousQuery?.queryKey[1] === agencyId ? previous : undefined,
    staleTime: 30_000,
  });
}

type StandardsPatch = { upsert?: AgencyStandard[]; delete?: AgencyStandard[] };
type WeightsPatch = { upsert?: AgencyWeight[]; delete?: AgencyWeight[] };

/** Mutation: replace/remove `route_performance_standards` rows for an agency. */
export function usePatchAgencyStandards() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: StandardsPatch }) =>
      apiPatch<AgencyStandard[]>(`/api/admin/agencies/${id}/standards`, body),
    onSuccess: () => invalidateAgencyDiagnostics(qc),
  });
}

/** Mutation: replace/remove `ridership_weights` rows for an agency. */
export function usePatchAgencyWeights() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: WeightsPatch }) =>
      apiPatch<AgencyWeight[]>(`/api/admin/agencies/${id}/weights`, body),
    onSuccess: () => invalidateAgencyDiagnostics(qc),
  });
}

/** Mutation: run one live RT field-coverage probe and record the verdict. */
export function useProbeAgencyFeed() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) =>
      apiPost<{ status: string; sample_size: number | null; fields: Record<string, boolean> }>(
        `/api/admin/agencies/${id}/probe`,
        {}
      ),
    onSuccess: () => invalidateAgencyDiagnostics(qc),
  });
}

/** Mutation: re-run ingest + analyze for this agency alone, in the background.
 *  The health snapshot is re-read on success so the run shows at once. */
export function useReanalyzeAgency() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => apiPost<{ status: string }>(`/api/admin/agencies/${id}/reanalyze`, {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["adminAgenciesHealth"] }),
  });
}

type RunStarted = { status: string; run_id: number };

/** Mutation: reload this agency's timetable (static GTFS), in the background. */
export function useRefreshAgencyStatic() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => apiPost<RunStarted>(`/api/admin/agencies/${id}/refresh-static`, {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["adminAgenciesHealth"] }),
  });
}

/** Mutation: reload the timetable, then ingest and analyze, as one
 *  background job. */
export function useUpdateAgency() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => apiPost<RunStarted>(`/api/admin/agencies/${id}/update`, {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["adminAgenciesHealth"] }),
  });
}

// ── User drawer: sessions ─────────────────────────────────────────────────

type AdminSession = {
  sid_prefix: string;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  user_agent: string | null;
  ip: string | null;
};

/** Active sessions for one user, identified only by a display-safe prefix
 * -- the full session id is a bearer credential and is never fetched. */
export function useUserSessions(uid: number) {
  return useQuery({
    queryKey: ["adminUserSessions", uid],
    queryFn: ({ signal }) => apiGet<AdminSession[]>(`/api/admin/users/${uid}/sessions`, { signal }),
  });
}

export type UserActivityTotal = {
  route: string;
  method: string;
  agency_id: number | null;
  requests: number;
  errors: number;
};

export function useUserActivity(uid: number) {
  return useQuery({
    queryKey: ["adminUserActivity", uid],
    queryFn: ({ signal }) => apiGet<UserActivityTotal[]>(`/api/admin/users/${uid}/activity?days=30`, { signal }),
  });
}

export type AdminUsageRoute = {
  route: string;
  method: string;
  signed_out: number;
  signed_in: number;
  errors: number;
};

export type AdminUsageDay = { day: string; signed_out: number; signed_in: number };

export type AdminUsage = {
  from: string;
  to: string;
  routes: AdminUsageRoute[];
  days: AdminUsageDay[];
};

/** Requests per route template, split signed-out/signed-in, over the
 *  trailing window -- the cookie-free reader signal, since readers never
 *  sign in and the server keeps no visitor identity to count by. */
export function useAdminUsage(params: { days: number; agencyId?: number }) {
  const qs = new URLSearchParams({ days: String(params.days) });
  if (params.agencyId != null) qs.set("agency_id", String(params.agencyId));
  return useQuery({
    queryKey: ["adminUsage", params],
    queryFn: ({ signal }) => apiGet<AdminUsage>(`/api/admin/usage?${qs}`, { signal }),
  });
}

/** Mutation: revoke one session by its prefix; refetches the session list
 *  either way, since a failure is usually a 404 for a session that already
 *  ended (expired, signed out, or ended by a suspend). */
export function useRevokeSession(uid: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (sidPrefix: string) => apiDelete(`/api/admin/users/${uid}/sessions/${sidPrefix}`),
    onSettled: () => qc.invalidateQueries({ queryKey: ["adminUserSessions", uid] }),
  });
}

// ── Unified audit log ────────────────────────────────────────────────────

export type AdminAuditFilters = {
  actor?: string;
  target?: string;
  action?: string;
  from?: string;
  to?: string;
};

export type AdminAuditItem = {
  at: string;
  actor_id: number | null;
  action: string;
  target_type: string;
  target_id: string | null;
  before: AuditSnapshot;
  after: AuditSnapshot;
  reason: string | null;
  ip: string | null;
};

type AdminAuditPage = { items: AdminAuditItem[]; next_cursor: string | null };

const AUDIT_PAGE_SIZE = 50;

function auditQueryString(filters: AdminAuditFilters, cursor: string | null): string {
  const qs = new URLSearchParams();
  if (filters.actor) qs.set("actor", filters.actor);
  if (filters.target) qs.set("target", filters.target);
  if (filters.action) qs.set("action", filters.action);
  if (filters.from) qs.set("from", filters.from);
  if (filters.to) qs.set("to", filters.to);
  qs.set("limit", String(AUDIT_PAGE_SIZE));
  if (cursor) qs.set("cursor", cursor);
  return qs.toString();
}

/** One page of the merged admin_audit + login_events timeline. */
export function useAdminAudit(filters: AdminAuditFilters, cursor: string | null) {
  return useQuery({
    queryKey: ["adminAudit", filters, cursor],
    queryFn: ({ signal }) => apiGet<AdminAuditPage>(`/api/admin/audit?${auditQueryString(filters, cursor)}`, { signal }),
    placeholderData: keepPreviousData,
    staleTime: 15_000,
  });
}

/** Fetches every page matching `filters` for CSV export, up to `maxPages`
 * (an internal audit log can be very long; this keeps a click from firing
 * an unbounded number of requests). `truncated` is true when the cap was hit
 * while older rows remained, so the caller can say the export is partial. */
export async function fetchAllAdminAudit(
  filters: AdminAuditFilters,
  maxPages = 40,
): Promise<{ items: AdminAuditItem[]; truncated: boolean }> {
  const items: AdminAuditItem[] = [];
  let cursor: string | null = null;
  for (let i = 0; i < maxPages; i++) {
    const result: AdminAuditPage = await apiGet<AdminAuditPage>(
      `/api/admin/audit?${auditQueryString(filters, cursor)}`,
    );
    items.push(...result.items);
    cursor = result.next_cursor;
    if (!cursor) break;
  }
  return { items, truncated: cursor != null };
}

// ── Feature flags ────────────────────────────────────────────────────────

export type FeatureFlag = {
  key: string;
  label_key: string;
  value: boolean;
  source: "env" | "override";
  env_default: boolean;
  updated_by: number | null;
  updated_at: string | null;
  reason: string | null;
};

/** Every registered kill switch, resolved (DB override, else env). */
export function useFeatureFlags() {
  return useQuery({
    queryKey: ["adminFlags"],
    queryFn: ({ signal }) => apiGet<FeatureFlag[]>("/api/admin/flags", { signal }),
  });
}

/** Mutation: PATCH one flag's override. `reason` is mandatory server-side —
 * see `AdminFlagsPage`'s reason dialog, the only caller. */
export function usePatchFeatureFlag() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ key, value, reason }: { key: string; value: boolean; reason: string }) =>
      apiPatch<FeatureFlag>(`/api/admin/flags/${key}`, { value, reason }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["adminFlags"] });
      qc.invalidateQueries({ queryKey: ["config"] });
    },
  });
}

/** Mutation: DELETE one flag's override, returning it to its env value.
 *  Takes no reason — there is nothing to justify beyond "stop overriding",
 *  and the server records the clear in the admin audit trail regardless. */
export function useClearFeatureFlag() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ key }: { key: string }) => apiDelete<FeatureFlag>(`/api/admin/flags/${key}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["adminFlags"] });
      qc.invalidateQueries({ queryKey: ["config"] });
    },
  });
}

/** Mutation: ask the server to run the ingest+analyze sweep now.
 *
 *  The 202 carries the run row the server has already opened, so the caller
 *  can draw its bar at once instead of waiting out a poll interval; the
 *  board's own poll then takes over and shows the run finishing. */
export function useTriggerRun() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { kind: "ingest" | "analyze"; agency_id?: number }) =>
      apiPost<AdminRuns>("/api/admin/runs", body),
    onSuccess: (started) => {
      qc.setQueryData(["adminBoard"], (board: AdminBoard | undefined) => {
        if (board == null) return board;
        // Keyed by run_id rather than appended blindly: a poll that landed
        // between the request and its response already carries the row.
        const merged = new Map(board.runs.map((run) => [run.run_id, run]));
        for (const run of started.runs) merged.set(run.run_id, run);
        return { ...board, runs: [...merged.values()] };
      });
      qc.invalidateQueries({ queryKey: ["adminBoard"] });
    },
  });
}

// ── Ask ops (query log, route funnel) ─────────────────────────────────────
//
// "route" here is the Ask pipeline stage that answered a question (rules ->
// nn (retired embedding stage; historic rows only) -> rag (LLM)), not a
// transit route/line. `no_history` is
// the router's own early-exit case (a follow-up with nothing to continue).
// The card routes and `followup` are the notebook paths that skip the router.
// There is no "user" field and `providers` below is always null because
// ask_query_log carries neither identity nor a per-query provider column
// (api.routers.admin_ask).

export type AskRoute = "rules" | "nn" | "rag" | "no_history" | "card_signed_in" | "card_signed_out" | "followup";
type AskStatus = "ok" | "error";

export type AskQueryLogRow = {
  id: number;
  agency_id: number;
  agency_name: string;
  question: string;
  route: AskRoute;
  tool: string | null;
  status: AskStatus;
  cache_outcome: string | null;
  numeric_guard_triggered: boolean | null;
  created_at: string;
};

type AskQueryLogPage = { rows: AskQueryLogRow[]; next_cursor: string | null };

export function useAdminAskQueries(params: {
  route?: string;
  status?: string;
  agencyId?: number;
  from?: string;
  to?: string;
  cursor?: string | null;
}) {
  const qs = new URLSearchParams();
  if (params.route) qs.set("route", params.route);
  if (params.status) qs.set("status", params.status);
  if (params.agencyId != null) qs.set("agency_id", String(params.agencyId));
  if (params.from) qs.set("from", params.from);
  if (params.to) qs.set("to", params.to);
  if (params.cursor) qs.set("cursor", params.cursor);
  return useQuery({
    queryKey: ["adminAskQueries", params],
    queryFn: ({ signal }) => apiGet<AskQueryLogPage>(`/api/admin/ask/queries?${qs}`, { signal }),
    placeholderData: keepPreviousData,
  });
}

export type AskToolUsage = {
  tool: string | null;
  signed_in: number;
  signed_out: number;
  followups: number;
  failed: number;
  avg_latency_ms: number | null;
  avg_followup_latency_ms: number | null;
};

/** Notebook card runs and follow-ups per tool over the response's window. */
export function useAdminAskToolUsage() {
  return useQuery({
    queryKey: ["adminAskToolUsage"],
    queryFn: ({ signal }) =>
      apiGet<{ from_date: string; to_date: string; tools: AskToolUsage[] }>("/api/admin/ask/tools", { signal }),
  });
}

type AskFunnelRoute = { route: AskRoute; count: number; success_count: number };
type AskFunnel = { by_route: AskFunnelRoute[]; total: number; providers: null };

export function useAdminAskFunnel(params: { agencyId?: number; from?: string; to?: string }) {
  const qs = new URLSearchParams();
  if (params.agencyId != null) qs.set("agency_id", String(params.agencyId));
  if (params.from) qs.set("from", params.from);
  if (params.to) qs.set("to", params.to);
  return useQuery({
    queryKey: ["adminAskFunnel", params],
    queryFn: ({ signal }) => apiGet<AskFunnel>(`/api/admin/ask/funnel?${qs}`, { signal }),
  });
}

/** A hub transfer's whole definition, as an admin writes it. Each side names
 *  its own operator's stop ids; a null direction takes both directions. */
export type TransferPairInput = {
  name: string;
  from_agency_id: number;
  from_route_code: string;
  from_direction: 0 | 1 | null;
  from_stop_ids: string[];
  to_agency_id: number;
  to_route_code: string;
  to_direction: 0 | 1 | null;
  to_stop_ids: string[];
  /** Null for a walk left blank, which the server refuses. */
  walk_sec: number | null;
  day_types: ("weekday" | "saturday" | "sunday_holiday")[];
  active: boolean;
};

export type AdminTransferPair = Omit<TransferPairInput, "walk_sec"> & {
  walk_sec: number;
  id: number;
  created_at: string;
  updated_at: string;
};

/** Every transfer pair, inactive ones included. */
export function useAdminTransferPairs() {
  return useQuery({
    queryKey: ["adminTransferPairs"],
    queryFn: ({ signal }) => apiGet<AdminTransferPair[]>("/api/admin/transfer-pairs", { signal }),
  });
}

/** Mutation: create a pair, or replace one's whole definition when `id` is set. */
export function useSaveTransferPair() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number | null; body: TransferPairInput }) =>
      id == null
        ? apiPost<AdminTransferPair>("/api/admin/transfer-pairs", body)
        : apiPatch<AdminTransferPair>(`/api/admin/transfer-pairs/${id}`, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["adminTransferPairs"] });
      qc.invalidateQueries({ queryKey: ["transfer-pairs"] });
      qc.invalidateQueries({ queryKey: ["transfer-reliability"] });
    },
  });
}

export function useDeleteTransferPair() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id }: { id: number }) => apiDelete(`/api/admin/transfer-pairs/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["adminTransferPairs"] });
      qc.invalidateQueries({ queryKey: ["transfer-pairs"] });
      qc.invalidateQueries({ queryKey: ["transfer-reliability"] });
    },
  });
}

/** A corridor's whole definition, as an admin writes it: its places in order. */
export type CorridorInput = {
  name: string;
  place_ids: string[];
  active: boolean;
};

export type AdminCorridor = CorridorInput & {
  id: number;
  created_at: string;
  updated_at: string;
  /** The points as read now; `place_ids` is the list as last written, which
   *  a rebuild of the places can leave behind. */
  points: { position: number; place_id: string | null; state: "ok" | "merged" | "repeated" | "unresolved"; name: string | null }[];
};

/** Every corridor, inactive ones included. */
export function useAdminCorridors() {
  return useQuery({
    queryKey: ["adminCorridors"],
    queryFn: ({ signal }) => apiGet<AdminCorridor[]>("/api/admin/corridors", { signal }),
  });
}

/** Mutation: create a corridor, or replace one's whole definition when `id` is set. */
export function useSaveCorridor() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number | null; body: CorridorInput }) =>
      id == null ? apiPost<AdminCorridor>("/api/admin/corridors", body) : apiPatch<AdminCorridor>(`/api/admin/corridors/${id}`, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["adminCorridors"] });
      qc.invalidateQueries({ queryKey: ["corridors"] });
      qc.invalidateQueries({ queryKey: ["corridor"] });
    },
  });
}

export function useDeleteCorridor() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id }: { id: number }) => apiDelete(`/api/admin/corridors/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["adminCorridors"] });
      qc.invalidateQueries({ queryKey: ["corridors"] });
      qc.invalidateQueries({ queryKey: ["corridor"] });
    },
  });
}

export type ExperimentRouteInput = { agency_id: number; route_code: string; role: "treated" | "control" };

/** An experiment's whole definition, as an admin writes it. */
export type ExperimentInput = {
  name: string;
  start_date: string;
  end_date: string;
  pre_days: number;
  post_days: number | null;
  hub_place_id: string | null;
  routes: ExperimentRouteInput[];
  active: boolean;
  /** A replacement only: read the named hub's stops again even under the id
   *  last written, rather than keep the stops kept then. */
  refresh_hub?: boolean;
};

export type AdminExperiment = ExperimentInput & {
  id: number;
  created_at: string;
  updated_at: string;
  /** The place holding most of the hub's kept stops now (null fields when
   *  none does); `hub_place_id` is the place as last written. */
  hub: { place_id: string | null; name: string | null } | null;
};

/** Every experiment, inactive ones included. */
export function useAdminExperiments() {
  return useQuery({
    queryKey: ["adminExperiments"],
    queryFn: ({ signal }) => apiGet<AdminExperiment[]>("/api/admin/experiments", { signal }),
  });
}

function invalidateExperiments(qc: ReturnType<typeof useQueryClient>) {
  qc.invalidateQueries({ queryKey: ["adminExperiments"] });
  qc.invalidateQueries({ queryKey: ["experiments"] });
  qc.invalidateQueries({ queryKey: ["experiment"] });
}

/** Mutation: create an experiment, or replace one's whole definition when `id` is set. */
export function useSaveExperiment() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number | null; body: ExperimentInput }) =>
      id == null
        ? apiPost<AdminExperiment>("/api/admin/experiments", body)
        : apiPatch<AdminExperiment>(`/api/admin/experiments/${id}`, body),
    onSuccess: () => invalidateExperiments(qc),
  });
}

export function useDeleteExperiment() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id }: { id: number }) => apiDelete(`/api/admin/experiments/${id}`),
    onSuccess: () => invalidateExperiments(qc),
  });
}

export type RidershipSourceKind = "ic" | "survey" | "estimate";

/** What an upload says about itself: whose counts, from what source, over which days. */
export type RidershipProvenance = {
  agency_id: number;
  source_kind: RidershipSourceKind;
  label: string;
  period_start: string;
  period_end: string;
};

/** One refused row; `row` is its spreadsheet row, the header being row 1. */
export type RidershipRejection = { row: number; code: string; column: string | null; value: string | null };

export type RidershipPreview = {
  encoding: string;
  accepted: number;
  /** Rows kept with a count below k withheld as unknown. */
  suppressed: number;
  rejected: number;
  /** The first rejections only; `rejected` is the full count. */
  rejections: RidershipRejection[];
};

export type RidershipImport = RidershipProvenance & {
  id: number;
  agency_name: string;
  uploaded_by: number | null;
  uploaded_by_name: string | null;
  uploaded_at: string;
  accepted_rows: number;
  suppressed_rows: number;
  rejected_rows: number;
};

type RidershipBandCoverage = { start_min: number; end_min: number; stops_counted: number; stops_withheld: number };

/** A route's stops, each counted, withheld (every count below k, so unknown)
 *  or without data. `share` is counted / stops, null for a route with no stops. */
export type RidershipRouteCoverage = {
  route_code: string;
  route_name: string | null;
  stops: number;
  stops_counted: number;
  stops_withheld: number;
  stops_without_data: number;
  share: number | null;
  bands: RidershipBandCoverage[];
};

export type RidershipCoverage = { import_id: number; agency_id: number; routes: RidershipRouteCoverage[] };

type RidershipUpload = { provenance: RidershipProvenance; file: Blob };

function ridershipQuery(p: RidershipProvenance): string {
  return new URLSearchParams({
    agency_id: String(p.agency_id),
    source_kind: p.source_kind,
    label: p.label,
    period_start: p.period_start,
    period_end: p.period_end,
  }).toString();
}

/** Mutation: a dry run of an upload, which stores nothing. */
export function useRidershipPreview() {
  return useMutation({
    mutationFn: ({ provenance, file }: RidershipUpload) =>
      apiPostFile<RidershipPreview>(`/api/admin/ridership/preview?${ridershipQuery(provenance)}`, file, "text/csv"),
  });
}

/** Mutation: store an upload's rows as one import. */
export function useCommitRidershipImport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ provenance, file }: RidershipUpload) =>
      apiPostFile<RidershipImport>(`/api/admin/ridership/imports?${ridershipQuery(provenance)}`, file, "text/csv"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["adminRidershipImports"] }),
  });
}

/** Every import, newest first. */
export function useRidershipImports() {
  return useQuery({
    queryKey: ["adminRidershipImports"],
    queryFn: ({ signal }) => apiGet<RidershipImport[]>("/api/admin/ridership/imports", { signal }),
  });
}

export function useDeleteRidershipImport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id }: { id: number }) => apiDelete(`/api/admin/ridership/imports/${id}`),
    onSuccess: (_data, { id }) => {
      qc.invalidateQueries({ queryKey: ["adminRidershipImports"] });
      qc.removeQueries({ queryKey: ["adminRidershipCoverage", id] });
    },
  });
}

/** Each route's coverage by one import; idle while no import is chosen. */
export function useRidershipCoverage(importId: number | null) {
  return useQuery({
    queryKey: ["adminRidershipCoverage", importId],
    queryFn: ({ signal }) => apiGet<RidershipCoverage>(`/api/admin/ridership/imports/${importId}/coverage`, { signal }),
    enabled: importId != null,
  });
}
