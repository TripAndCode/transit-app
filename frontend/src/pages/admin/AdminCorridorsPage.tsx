import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ErrorBanner } from "../../components/ErrorBanner";
import { DataTable, type DataTableColumn } from "../../components/admin/DataTable";
import { PageHeader } from "../../components/ui/PageHeader";
import { apiErrorDetail } from "../../api/client";
import { useAdminCorridors, useDeleteCorridor, useSaveCorridor, type AdminCorridor } from "../../api/admin";
import { usePlaceSearch } from "../places/placesApi";
import { AdminButton, StatusChip } from "./adminControls";

/** The API's bounds on a corridor's places. */
const MIN_PLACES = 2;
const MAX_PLACES = 30;

type DraftPlace = { place_id: string; name: string | null };
/** `dropped` is the 1-based positions of the points the form left out. */
type Draft = { name: string; places: DraftPlace[]; active: boolean; dropped: number[] };

const EMPTY: Draft = { name: "", places: [], active: true, dropped: [] };

/** A corridor as its form edits it: the places it reads now, so a place a
 *  rebuild has moved is saved under its current id. A merged point is its
 *  neighbour and goes silently; a point that reads no place, or repeats an
 *  earlier one, is left out and named, since saving drops its stops. */
function toDraft(c: AdminCorridor): Draft {
  const places = c.points.filter((p) => p.state === "ok" && p.place_id != null).map((p) => ({ place_id: p.place_id as string, name: p.name }));
  const dropped = c.points.filter((p) => p.state === "unresolved" || p.state === "repeated").map((p) => p.position + 1);
  return { name: c.name, places, active: c.active, dropped };
}

function move<T>(items: T[], from: number, to: number): T[] {
  const next = [...items];
  const [item] = next.splice(from, 1);
  next.splice(to, 0, item);
  return next;
}

const FIELD = { display: "grid", gap: 4, fontSize: "var(--text-sm)", color: "var(--text-secondary)" } as const;

/** Admin control room: the corridors the corridor screen reads. */
export function AdminCorridorsPage() {
  const { t } = useTranslation();
  const corridors = useAdminCorridors();
  const save = useSaveCorridor();
  const remove = useDeleteCorridor();
  const [editing, setEditing] = useState<number | null>(null);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [search, setSearch] = useState("");
  const hits = usePlaceSearch(search);
  const chosen = new Set(draft.places.map((p) => p.place_id));

  const reset = () => {
    setEditing(null);
    setDraft(EMPTY);
    setSearch("");
    save.reset();
  };
  const setPlaces = (places: DraftPlace[]) => setDraft((prev) => ({ ...prev, places }));

  const columns: DataTableColumn<AdminCorridor>[] = [
    { key: "name", header: t("admin.corridors.col_name"), render: (c) => <span style={{ fontWeight: 500 }}>{c.name}</span> },
    {
      key: "places",
      header: t("admin.corridors.col_places"),
      render: (c) =>
        c.points.map((p) => (p.place_id == null ? t("admin.corridors.unresolved") : (p.name ?? p.place_id))).join(t("corridors.arrow")),
    },
    {
      key: "state",
      header: t("admin.corridors.col_state"),
      render: (c) => (
        <StatusChip tone={c.active ? "good" : "neutral"}>{t(c.active ? "admin.corridors.active" : "admin.corridors.inactive")}</StatusChip>
      ),
    },
    {
      key: "actions",
      header: t("admin.corridors.col_actions"),
      render: (c) => (
        <span style={{ display: "inline-flex", gap: 8 }}>
          <AdminButton
            variant="secondary"
            onClick={() => {
              save.reset();
              setEditing(c.id);
              setDraft(toDraft(c));
            }}
          >
            {t("admin.corridors.edit")}
          </AdminButton>
          <AdminButton
            variant="secondary"
            disabled={remove.isPending}
            onClick={() => {
              if (!window.confirm(t("admin.corridors.delete_confirm", { name: c.name }))) return;
              // A corridor deleted while its form is open leaves nothing to save.
              remove.mutate({ id: c.id }, { onSuccess: () => (editing === c.id ? reset() : undefined) });
            }}
          >
            {t("admin.corridors.delete")}
          </AdminButton>
        </span>
      ),
    },
  ];

  const title = t(editing == null ? "admin.corridors.new_title" : "admin.corridors.edit_title");
  return (
    <div style={{ padding: 24, maxWidth: 1000 }}>
      <PageHeader title={t("admin.corridors.title")} subtitle={t("admin.corridors.subtitle")} />
      {corridors.error != null && <ErrorBanner error={corridors.error} onRetry={() => void corridors.refetch()} />}
      {remove.error != null && <ErrorBanner error={remove.error} message={t("admin.corridors.delete_error")} />}
      <DataTable
        caption={t("admin.corridors.table_label")}
        rows={corridors.data ?? []}
        columns={columns}
        rowKey={(c) => String(c.id)}
        emptyLabel={t("admin.corridors.empty")}
        settled={corridors.data != null}
      />
      <form
        aria-label={title}
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(
            { id: editing, body: { name: draft.name, place_ids: draft.places.map((p) => p.place_id), active: draft.active } },
            { onSuccess: reset },
          );
        }}
        style={{ display: "grid", gap: 12, marginTop: 24 }}
      >
        <h2 style={{ margin: 0, fontSize: "var(--text-lg)" }}>{title}</h2>
        <label style={FIELD}>
          {t("admin.corridors.name")}
          <input value={draft.name} onChange={(e) => setDraft((prev) => ({ ...prev, name: e.target.value }))} />
        </label>
        {draft.dropped.length > 0 && (
          <p role="status" style={{ margin: 0, fontSize: "var(--text-sm)", color: "var(--color-warning-text)" }}>
            {t("admin.corridors.dropped", { positions: draft.dropped.join(", ") })}
          </p>
        )}
        <fieldset style={{ border: "1px solid var(--border-soft)", borderRadius: "var(--radius)", padding: 12, display: "grid", gap: 8 }}>
          <legend>{t("admin.corridors.places_legend", { min: MIN_PLACES, max: MAX_PLACES })}</legend>
          {draft.places.length === 0 ? (
            <p style={{ margin: 0, ...FIELD }}>{t("admin.corridors.no_places")}</p>
          ) : (
            <ol aria-label={t("admin.corridors.places_label")} style={{ margin: 0, paddingInlineStart: 22, display: "grid", gap: 6 }}>
              {draft.places.map((p, i) => (
                <li key={p.place_id}>
                  <span style={{ marginInlineEnd: 8 }}>{p.name ?? p.place_id}</span>
                  <span style={{ display: "inline-flex", gap: 6 }}>
                    <AdminButton
                      variant="secondary"
                      disabled={i === 0}
                      aria-label={t("admin.corridors.move_up", { name: p.name ?? p.place_id })}
                      onClick={() => setPlaces(move(draft.places, i, i - 1))}
                    >
                      ↑
                    </AdminButton>
                    <AdminButton
                      variant="secondary"
                      disabled={i === draft.places.length - 1}
                      aria-label={t("admin.corridors.move_down", { name: p.name ?? p.place_id })}
                      onClick={() => setPlaces(move(draft.places, i, i + 1))}
                    >
                      ↓
                    </AdminButton>
                    <AdminButton
                      variant="secondary"
                      aria-label={t("admin.corridors.remove_place", { name: p.name ?? p.place_id })}
                      onClick={() => setPlaces(draft.places.filter((_, j) => j !== i))}
                    >
                      {t("admin.corridors.remove")}
                    </AdminButton>
                  </span>
                </li>
              ))}
            </ol>
          )}
          <label style={FIELD}>
            {t("admin.corridors.search")}
            <input type="search" value={search} maxLength={64} onChange={(e) => setSearch(e.target.value)} autoComplete="off" />
          </label>
          {(hits.data?.places ?? []).length > 0 && search.trim() !== "" && (
            <ul aria-label={t("admin.corridors.hits_label")} style={{ margin: 0, paddingInlineStart: 18, display: "grid", gap: 4 }}>
              {(hits.data?.places ?? []).map((h) => (
                <li key={h.place_id} style={{ fontSize: "var(--text-sm)" }}>
                  <AdminButton
                    variant="secondary"
                    disabled={chosen.has(h.place_id) || draft.places.length >= MAX_PLACES}
                    onClick={() => setPlaces([...draft.places, { place_id: h.place_id, name: h.name }])}
                  >
                    {t("admin.corridors.add_place", { name: h.name ?? h.place_id })}
                  </AdminButton>{" "}
                  <span style={{ color: "var(--text-secondary)" }}>{h.agencies.join(t("places.list_separator"))}</span>
                </li>
              ))}
            </ul>
          )}
        </fieldset>
        <label style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
          <input type="checkbox" checked={draft.active} onChange={(e) => setDraft((prev) => ({ ...prev, active: e.target.checked }))} />
          {t("admin.corridors.active")}
        </label>
        {save.error != null && (
          <p role="alert" style={{ margin: 0, fontSize: "var(--text-sm)", color: "var(--color-warning-text)" }}>
            {apiErrorDetail(save.error) ?? t("admin.corridors.save_error")}
          </p>
        )}
        <div style={{ display: "flex", gap: 8 }}>
          <AdminButton variant="primary" type="submit" disabled={save.isPending || draft.places.length < MIN_PLACES}>
            {t(editing == null ? "admin.corridors.create" : "admin.corridors.save")}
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
