import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ErrorBanner } from "../../components/ErrorBanner";
import { DataTable, type DataTableColumn } from "../../components/admin/DataTable";
import { PageHeader } from "../../components/ui/PageHeader";
import { apiErrorDetail } from "../../api/client";
import { useAgencies, useRoutes } from "../../api/hooks";
import {
  useAdminExperiments,
  useDeleteExperiment,
  useSaveExperiment,
  type AdminExperiment,
  type ExperimentRouteInput,
} from "../../api/admin";
import { formatDateRange } from "../../utils/format";
import { usePlaceSearch } from "../places/placesApi";
import { AdminButton, StatusChip } from "./adminControls";

/** The API's bounds on an experiment: its routes, and its period, the
 *  longest range a report reads (api.range.MAX_RANGE_DAYS). */
const MAX_ROUTES = 20;
const MAX_DAYS = 365;

/** The form's starting pre-period: four weeks, a month of each weekday. */
const DEFAULT_PRE_DAYS = 28;

type Draft = {
  name: string;
  start_date: string;
  end_date: string;
  pre_days: string;
  post_days: string;
  /** `lost` marks a kept hub none of whose stops is in a place now. */
  hub: { place_id: string; name: string | null; lost: boolean } | null;
  /** The hub was picked from the search in this edit, so its stops are read
   *  again even under the same id. */
  refreshHub: boolean;
  routes: ExperimentRouteInput[];
  active: boolean;
};

const EMPTY: Draft = {
  name: "",
  start_date: "",
  end_date: "",
  pre_days: String(DEFAULT_PRE_DAYS),
  post_days: "",
  hub: null,
  refreshHub: false,
  routes: [],
  active: true,
};

function toDraft(e: AdminExperiment): Draft {
  return {
    name: e.name,
    start_date: e.start_date,
    end_date: e.end_date,
    pre_days: String(e.pre_days),
    post_days: e.post_days == null ? "" : String(e.post_days),
    // The hub as last written is saved back unchanged, which keeps its stops;
    // its name is the place holding them now.
    hub:
      e.hub_place_id == null
        ? null
        : { place_id: e.hub_place_id, name: e.hub?.name ?? null, lost: e.hub != null && e.hub.place_id == null },
    refreshHub: false,
    routes: e.routes,
    active: e.active,
  };
}

const FIELD = { display: "grid", gap: 4, fontSize: "var(--text-sm)", color: "var(--text-secondary)" } as const;

/** Admin control room: the experiments the experiment screen reads. */
export function AdminExperimentsPage() {
  const { t } = useTranslation();
  const experiments = useAdminExperiments();
  const save = useSaveExperiment();
  const remove = useDeleteExperiment();
  const agencies = useAgencies();
  const [editing, setEditing] = useState<number | null>(null);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [search, setSearch] = useState("");
  const [agencyId, setAgencyId] = useState<number | null>(null);
  const [routeCode, setRouteCode] = useState("");
  const [role, setRole] = useState<ExperimentRouteInput["role"]>("treated");
  const hits = usePlaceSearch(search);
  const routes = useRoutes(agencyId);
  const agencyName = new Map((agencies.data ?? []).map((a) => [a.agency_id, a.agency_name]));

  const reset = () => {
    setEditing(null);
    setDraft(EMPTY);
    setSearch("");
    save.reset();
  };
  const set = (patch: Partial<Draft>) => setDraft((prev) => ({ ...prev, ...patch }));
  const routeLabel = (r: ExperimentRouteInput) => `${agencyName.get(r.agency_id) ?? r.agency_id} ${r.route_code}`;

  const columns: DataTableColumn<AdminExperiment>[] = [
    { key: "name", header: t("admin.experiments.col_name"), render: (e) => <span style={{ fontWeight: 500 }}>{e.name}</span> },
    { key: "period", header: t("admin.experiments.col_period"), render: (e) => formatDateRange(e.start_date, e.end_date) },
    {
      key: "routes",
      header: t("admin.experiments.col_routes"),
      render: (e) =>
        e.routes.map((r) => t(`admin.experiments.route_${r.role}`, { route: routeLabel(r) })).join(t("places.list_separator")),
    },
    {
      key: "state",
      header: t("admin.experiments.col_state"),
      render: (e) => (
        <StatusChip tone={e.active ? "good" : "neutral"}>{t(e.active ? "admin.experiments.active" : "admin.experiments.inactive")}</StatusChip>
      ),
    },
    {
      key: "actions",
      header: t("admin.experiments.col_actions"),
      render: (e) => (
        <span style={{ display: "inline-flex", gap: 8 }}>
          <AdminButton
            variant="secondary"
            onClick={() => {
              save.reset();
              setEditing(e.id);
              setDraft(toDraft(e));
            }}
          >
            {t("admin.experiments.edit")}
          </AdminButton>
          <AdminButton
            variant="secondary"
            disabled={remove.isPending}
            onClick={() => {
              if (!window.confirm(t("admin.experiments.delete_confirm", { name: e.name }))) return;
              remove.mutate({ id: e.id }, { onSuccess: () => (editing === e.id ? reset() : undefined) });
            }}
          >
            {t("admin.experiments.delete")}
          </AdminButton>
        </span>
      ),
    },
  ];

  const canAdd =
    agencyId != null &&
    routeCode !== "" &&
    draft.routes.length < MAX_ROUTES &&
    !draft.routes.some((r) => r.agency_id === agencyId && r.route_code === routeCode);
  const spanDays =
    draft.start_date !== "" && draft.end_date !== ""
      ? Math.round((Date.parse(draft.end_date) - Date.parse(draft.start_date)) / 86_400_000) + 1
      : 0;
  const tooLong = spanDays > MAX_DAYS;
  const canSave =
    !save.isPending &&
    draft.name.trim() !== "" &&
    spanDays > 0 &&
    !tooLong &&
    draft.routes.some((r) => r.role === "treated");
  const title = t(editing == null ? "admin.experiments.new_title" : "admin.experiments.edit_title");
  return (
    <div style={{ padding: 24, maxWidth: 1000 }}>
      <PageHeader title={t("admin.experiments.title")} subtitle={t("admin.experiments.subtitle")} />
      {experiments.error != null && <ErrorBanner error={experiments.error} onRetry={() => void experiments.refetch()} />}
      {remove.error != null && <ErrorBanner error={remove.error} message={t("admin.experiments.delete_error")} />}
      <DataTable
        caption={t("admin.experiments.table_label")}
        rows={experiments.data ?? []}
        columns={columns}
        rowKey={(e) => String(e.id)}
        emptyLabel={t("admin.experiments.empty")}
        settled={experiments.data != null}
      />
      <form
        aria-label={title}
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(
            {
              id: editing,
              body: {
                name: draft.name,
                start_date: draft.start_date,
                end_date: draft.end_date,
                pre_days: Number(draft.pre_days),
                post_days: draft.post_days === "" ? null : Number(draft.post_days),
                hub_place_id: draft.hub?.place_id ?? null,
                routes: draft.routes,
                active: draft.active,
                ...(editing == null ? {} : { refresh_hub: draft.refreshHub }),
              },
            },
            { onSuccess: reset },
          );
        }}
        style={{ display: "grid", gap: 12, marginTop: 24 }}
      >
        <h2 style={{ margin: 0, fontSize: "var(--text-lg)" }}>{title}</h2>
        <label style={FIELD}>
          {t("admin.experiments.name")}
          <input value={draft.name} maxLength={120} onChange={(e) => set({ name: e.target.value })} />
        </label>
        <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
          <label style={FIELD}>
            {t("admin.experiments.start_date")}
            <input type="date" value={draft.start_date} onChange={(e) => set({ start_date: e.target.value })} />
          </label>
          <label style={FIELD}>
            {t("admin.experiments.end_date")}
            <input type="date" value={draft.end_date} onChange={(e) => set({ end_date: e.target.value })} />
          </label>
          <label style={FIELD}>
            {t("admin.experiments.pre_days")}
            <input type="number" min={7} max={366} value={draft.pre_days} onChange={(e) => set({ pre_days: e.target.value })} />
          </label>
          <label style={FIELD}>
            {t("admin.experiments.post_days")}
            <input type="number" min={7} max={366} value={draft.post_days} onChange={(e) => set({ post_days: e.target.value })} />
          </label>
        </div>
        {tooLong && (
          <p role="status" style={{ margin: 0, fontSize: "var(--text-sm)", color: "var(--color-warning-text)" }}>
            {t("admin.experiments.too_long", { max: MAX_DAYS })}
          </p>
        )}
        <fieldset style={{ border: "1px solid var(--border-soft)", borderRadius: "var(--radius)", padding: 12, display: "grid", gap: 8 }}>
          <legend>{t("admin.experiments.routes_legend", { max: MAX_ROUTES })}</legend>
          {draft.routes.length === 0 ? (
            <p style={{ margin: 0, ...FIELD }}>{t("admin.experiments.no_routes")}</p>
          ) : (
            <ul aria-label={t("admin.experiments.routes_label")} style={{ margin: 0, paddingInlineStart: 18, display: "grid", gap: 6 }}>
              {draft.routes.map((r) => (
                <li key={`${r.agency_id}:${r.route_code}`}>
                  <span style={{ marginInlineEnd: 8 }}>{t(`admin.experiments.route_${r.role}`, { route: routeLabel(r) })}</span>
                  <AdminButton
                    variant="secondary"
                    aria-label={t("admin.experiments.remove_route", { route: routeLabel(r) })}
                    onClick={() => set({ routes: draft.routes.filter((x) => x !== r) })}
                  >
                    {t("admin.experiments.remove")}
                  </AdminButton>
                </li>
              ))}
            </ul>
          )}
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "end" }}>
            <label style={FIELD}>
              {t("admin.experiments.agency")}
              <select
                value={agencyId ?? ""}
                onChange={(e) => {
                  setAgencyId(e.target.value === "" ? null : Number(e.target.value));
                  setRouteCode("");
                }}
              >
                <option value="">{t("admin.experiments.choose")}</option>
                {(agencies.data ?? []).map((a) => (
                  <option key={a.agency_id} value={a.agency_id}>
                    {a.agency_name}
                  </option>
                ))}
              </select>
            </label>
            <label style={FIELD}>
              {t("admin.experiments.route")}
              <select value={routeCode} disabled={agencyId == null} onChange={(e) => setRouteCode(e.target.value)}>
                <option value="">{t("admin.experiments.choose")}</option>
                {(routes.data ?? [])
                  .filter((r) => r.route_code != null)
                  .map((r) => (
                    <option key={r.route_id} value={r.route_code ?? ""}>
                      {[r.route_short_name, r.route_long_name].filter(Boolean).join(" ") || r.route_code}
                    </option>
                  ))}
              </select>
            </label>
            <label style={FIELD}>
              {t("admin.experiments.role")}
              <select value={role} onChange={(e) => setRole(e.target.value as ExperimentRouteInput["role"])}>
                <option value="treated">{t("experiments.role.treated")}</option>
                <option value="control">{t("experiments.role.control")}</option>
              </select>
            </label>
            <AdminButton
              variant="secondary"
              disabled={!canAdd}
              onClick={() => {
                if (agencyId == null) return;
                set({ routes: [...draft.routes, { agency_id: agencyId, route_code: routeCode, role }] });
                setRouteCode("");
              }}
            >
              {t("admin.experiments.add_route")}
            </AdminButton>
          </div>
        </fieldset>
        <fieldset style={{ border: "1px solid var(--border-soft)", borderRadius: "var(--radius)", padding: 12, display: "grid", gap: 8 }}>
          <legend>{t("admin.experiments.hub_legend")}</legend>
          {draft.hub == null ? (
            <p style={{ margin: 0, ...FIELD }}>{t("admin.experiments.no_hub")}</p>
          ) : (
            <p style={{ margin: 0 }}>
              {draft.hub.lost ? (
                <span role="status" style={{ marginInlineEnd: 8, color: "var(--color-warning-text)" }}>
                  {t("admin.experiments.hub_lost")}
                </span>
              ) : (
                <span style={{ marginInlineEnd: 8 }}>{draft.hub.name ?? draft.hub.place_id}</span>
              )}
              <AdminButton variant="secondary" onClick={() => set({ hub: null })}>
                {t("admin.experiments.remove")}
              </AdminButton>
            </p>
          )}
          <label style={FIELD}>
            {t("admin.experiments.hub_search")}
            <input type="search" value={search} maxLength={64} onChange={(e) => setSearch(e.target.value)} autoComplete="off" />
          </label>
          {(hits.data?.places ?? []).length > 0 && search.trim() !== "" && (
            <ul aria-label={t("admin.experiments.hits_label")} style={{ margin: 0, paddingInlineStart: 18, display: "grid", gap: 4 }}>
              {(hits.data?.places ?? []).map((h) => (
                <li key={h.place_id} style={{ fontSize: "var(--text-sm)" }}>
                  <AdminButton variant="secondary" onClick={() => set({ hub: { place_id: h.place_id, name: h.name, lost: false }, refreshHub: true })}>
                    {t("admin.experiments.choose_hub", { name: h.name ?? h.place_id })}
                  </AdminButton>{" "}
                  <span style={{ color: "var(--text-secondary)" }}>{h.agencies.join(t("places.list_separator"))}</span>
                </li>
              ))}
            </ul>
          )}
        </fieldset>
        <label style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
          <input type="checkbox" checked={draft.active} onChange={(e) => set({ active: e.target.checked })} />
          {t("admin.experiments.active")}
        </label>
        {save.error != null && (
          <p role="alert" style={{ margin: 0, fontSize: "var(--text-sm)", color: "var(--color-warning-text)" }}>
            {apiErrorDetail(save.error) ?? t("admin.experiments.save_error")}
          </p>
        )}
        <div style={{ display: "flex", gap: 8 }}>
          <AdminButton variant="primary" type="submit" disabled={!canSave}>
            {t(editing == null ? "admin.experiments.create" : "admin.experiments.save")}
          </AdminButton>
          {editing != null && (
            <AdminButton variant="secondary" onClick={reset}>
              {t("common.cancel")}
            </AdminButton>
          )}
        </div>
      </form>
    </div>
  );
}
