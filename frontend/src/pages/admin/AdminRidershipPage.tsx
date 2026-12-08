import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { ErrorBanner } from "../../components/ErrorBanner";
import { DataTable, type DataTableColumn } from "../../components/admin/DataTable";
import { PageHeader } from "../../components/ui/PageHeader";
import { apiErrorField, formatApiError } from "../../api/client";
import { useAgencies } from "../../api/hooks";
import {
  useCommitRidershipImport,
  useDeleteRidershipImport,
  useRidershipCoverage,
  useRidershipImports,
  useRidershipPreview,
  type RidershipImport,
  type RidershipPreview,
  type RidershipProvenance,
  type RidershipRejection,
  type RidershipRouteCoverage,
  type RidershipSourceKind,
} from "../../api/admin";
import { formatDateRange, formatDateTime } from "../../utils/format";
import { AdminButton } from "./adminControls";

const SOURCE_KINDS: readonly RidershipSourceKind[] = ["ic", "survey", "estimate"];

type Draft = { agency_id: string; source_kind: RidershipSourceKind; label: string; period_start: string; period_end: string };

const EMPTY: Draft = { agency_id: "", source_kind: "survey", label: "", period_start: "", period_end: "" };

const FIELD = { display: "grid", gap: 4, fontSize: "var(--text-sm)", color: "var(--text-secondary)" } as const;
const NOTE = { margin: 0, fontSize: "var(--text-sm)", color: "var(--text-secondary)" } as const;

/** The API's longest period, the server's bound on an import. */
const MAX_PERIOD_DAYS = 366;

/** Why the period cannot be sent, as the server's refusal code would name it. */
function periodProblem(d: Draft): "bad_period" | "period_too_long" | null {
  if (!d.period_start || !d.period_end) return null;
  const days = Math.round((Date.parse(d.period_end) - Date.parse(d.period_start)) / 86_400_000) + 1;
  if (days <= 0) return "bad_period";
  return days > MAX_PERIOD_DAYS ? "period_too_long" : null;
}

function toProvenance(d: Draft): RidershipProvenance | null {
  if (!d.agency_id || !d.label.trim() || !d.period_start || !d.period_end || periodProblem(d) != null) return null;
  return { ...d, agency_id: Number(d.agency_id), label: d.label.trim() };
}

/** Minutes on the timetable's clock as HH:MM, past 24:00 after midnight. */
function clock(minutes: number): string {
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

/** A refused upload's reason, from the server's machine code where it gives one. */
function uploadError(t: TFunction, err: unknown, fallback: string): string {
  const code = apiErrorField(err, "code");
  if (code) return t(`admin.ridership.error.${code}`, { columns: apiErrorField(err, "columns") ?? "", defaultValue: fallback });
  return formatApiError(err) || fallback;
}

function PreviewPanel({
  preview,
  committing,
  onCommit,
}: {
  preview: RidershipPreview;
  committing: boolean;
  onCommit: () => void;
}) {
  const { t } = useTranslation();
  const columns: DataTableColumn<RidershipRejection>[] = [
    { key: "row", header: t("admin.ridership.col_row"), render: (r) => r.row },
    { key: "column", header: t("admin.ridership.col_column"), render: (r) => r.column ?? "" },
    { key: "value", header: t("admin.ridership.col_value"), render: (r) => r.value ?? "" },
    {
      key: "reason",
      header: t("admin.ridership.col_reason"),
      render: (r) => t(`admin.ridership.reject.${r.code}`, { value: r.value ?? "", defaultValue: r.code }),
    },
  ];
  return (
    <section aria-label={t("admin.ridership.preview_title")} style={{ display: "grid", gap: 8, marginTop: 16 }}>
      <h3 style={{ margin: 0, fontSize: "var(--text-md)" }}>{t("admin.ridership.preview_title")}</h3>
      <p style={{ margin: 0 }}>
        {t("admin.ridership.preview_counts", {
          accepted: preview.accepted,
          suppressed: preview.suppressed,
          rejected: preview.rejected,
        })}
      </p>
      <p style={NOTE}>{t("admin.ridership.preview_encoding", { encoding: preview.encoding })}</p>
      {preview.ignored_columns.length > 0 && (
        <p style={NOTE}>{t("admin.ridership.ignored_columns", { columns: preview.ignored_columns.join(", ") })}</p>
      )}
      {preview.rejections.length > 0 && (
        <>
          <DataTable
            caption={t("admin.ridership.rejections_caption")}
            rows={preview.rejections}
            columns={columns}
            rowKey={(r) => String(r.row)}
            emptyLabel=""
            settled
          />
          {preview.rejected > preview.rejections.length && (
            <p style={NOTE}>
              {t("admin.ridership.rejections_more", { shown: preview.rejections.length, total: preview.rejected })}
            </p>
          )}
        </>
      )}
      <div>
        <AdminButton
          variant="primary"
          disabled={committing || preview.accepted + preview.suppressed === 0}
          onClick={onCommit}
        >
          {t("admin.ridership.commit")}
        </AdminButton>
      </div>
    </section>
  );
}

function CoveragePanel({ item }: { item: RidershipImport }) {
  const { t } = useTranslation();
  const coverage = useRidershipCoverage(item.id);
  const columns: DataTableColumn<RidershipRouteCoverage>[] = [
    { key: "route", header: t("admin.ridership.col_route"), render: (r) => r.route_name ?? r.route_code },
    { key: "stops", header: t("admin.ridership.col_stops"), render: (r) => r.stops },
    {
      key: "counted",
      header: t("admin.ridership.col_counted"),
      render: (r) =>
        r.share == null
          ? t("admin.ridership.no_stops")
          : t("admin.ridership.counted_value", { count: r.stops_counted, share: `${Math.round(r.share * 100)}%` }),
    },
    {
      key: "withheld",
      header: t("admin.ridership.col_withheld"),
      render: (r) => (r.stops_withheld > 0 ? t("admin.ridership.withheld_value", { count: r.stops_withheld }) : "—"),
    },
    { key: "no_data", header: t("admin.ridership.col_no_data"), render: (r) => r.stops_without_data },
    {
      key: "bands",
      header: t("admin.ridership.col_bands"),
      render: (r) =>
        r.bands
          .map((b) => {
            const band = `${clock(b.start_min)}–${clock(b.end_min)}`;
            return b.stops_withheld > 0 ? t("admin.ridership.band_withheld", { band, count: b.stops_withheld }) : band;
          })
          .join(", "),
    },
  ];
  return (
    <section style={{ display: "grid", gap: 8, marginTop: 24 }}>
      <h2 style={{ margin: 0, fontSize: "var(--text-lg)" }}>{t("admin.ridership.coverage_title", { label: item.label })}</h2>
      <p style={NOTE}>{t("admin.ridership.coverage_note")}</p>
      {coverage.error != null && <ErrorBanner error={coverage.error} onRetry={() => void coverage.refetch()} />}
      <DataTable
        caption={t("admin.ridership.coverage_caption")}
        rows={coverage.data?.routes ?? []}
        columns={columns}
        rowKey={(r) => r.route_code}
        emptyLabel={t("admin.ridership.coverage_empty")}
        settled={coverage.data != null}
      />
    </section>
  );
}

/** Admin control room: aggregate ridership uploads, checked before they are
 *  stored, and how much of each route each one covers. */
export function AdminRidershipPage() {
  const { t } = useTranslation();
  const imports = useRidershipImports();
  const agencies = useAgencies();
  const preview = useRidershipPreview();
  const commit = useCommitRidershipImport();
  const remove = useDeleteRidershipImport();
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [file, setFile] = useState<File | null>(null);
  const [fileInputKey, setFileInputKey] = useState(0);
  const [shownId, setShownId] = useState<number | null>(null);
  const provenance = toProvenance(draft);
  const period = periodProblem(draft);
  const shown = (imports.data ?? []).find((i) => i.id === shownId) ?? null;

  const changed = () => {
    preview.reset();
    commit.reset();
  };
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => {
    changed();
    setDraft((prev) => ({ ...prev, [key]: value }));
  };

  const columns: DataTableColumn<RidershipImport>[] = [
    { key: "label", header: t("admin.ridership.col_label"), render: (i) => <span style={{ fontWeight: 500 }}>{i.label}</span> },
    { key: "agency", header: t("admin.ridership.col_agency"), render: (i) => i.agency_name },
    { key: "source", header: t("admin.ridership.col_source"), render: (i) => t(`admin.ridership.source.${i.source_kind}`) },
    { key: "period", header: t("admin.ridership.col_period"), render: (i) => formatDateRange(i.period_start, i.period_end) },
    {
      key: "rows",
      header: t("admin.ridership.col_rows"),
      render: (i) =>
        t("admin.ridership.rows_value", {
          accepted: i.accepted_rows,
          suppressed: i.suppressed_rows,
          rejected: i.rejected_rows,
        }),
    },
    {
      key: "uploaded",
      header: t("admin.ridership.col_uploaded"),
      render: (i) =>
        i.uploaded_by_name
          ? t("admin.ridership.uploaded_value", { when: formatDateTime(i.uploaded_at), who: i.uploaded_by_name })
          : formatDateTime(i.uploaded_at),
    },
    {
      key: "actions",
      header: t("admin.ridership.col_actions"),
      render: (i) => (
        <span style={{ display: "inline-flex", gap: 8 }}>
          <AdminButton variant="secondary" onClick={() => setShownId(i.id)}>
            {t("admin.ridership.show_coverage")}
          </AdminButton>
          <AdminButton
            variant="secondary"
            disabled={remove.isPending}
            onClick={() => {
              if (window.confirm(t("admin.ridership.delete_confirm", { label: i.label }))) {
                remove.mutate({ id: i.id }, { onSuccess: () => setShownId((prev) => (prev === i.id ? null : prev)) });
              }
            }}
          >
            {t("admin.ridership.delete")}
          </AdminButton>
        </span>
      ),
    },
  ];

  const onCommit = () => {
    if (provenance == null || file == null) return;
    commit.mutate(
      { provenance, file },
      {
        onSuccess: (created) => {
          preview.reset();
          setFile(null);
          setFileInputKey((k) => k + 1);
          setShownId(created.id);
        },
      },
    );
  };

  return (
    <div style={{ padding: 24, maxWidth: 1100 }}>
      <PageHeader title={t("admin.ridership.title")} subtitle={t("admin.ridership.subtitle")} />
      <form
        aria-label={t("admin.ridership.upload_title")}
        onSubmit={(e) => {
          e.preventDefault();
          if (provenance != null && file != null) preview.mutate({ provenance, file });
        }}
        style={{ display: "grid", gap: 12 }}
      >
        <h2 style={{ margin: 0, fontSize: "var(--text-lg)" }}>{t("admin.ridership.upload_title")}</h2>
        <p style={NOTE}>{t("admin.ridership.format_hint")}</p>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12 }}>
          <label style={FIELD}>
            {t("admin.ridership.agency")}
            <select value={draft.agency_id} onChange={(e) => set("agency_id", e.target.value)}>
              <option value="">{t("admin.ridership.choose_agency")}</option>
              {(agencies.data ?? []).map((a) => (
                <option key={a.agency_id} value={a.agency_id}>
                  {a.agency_name}
                </option>
              ))}
            </select>
          </label>
          <label style={FIELD}>
            {t("admin.ridership.source_kind")}
            <select value={draft.source_kind} onChange={(e) => set("source_kind", e.target.value as RidershipSourceKind)}>
              {SOURCE_KINDS.map((k) => (
                <option key={k} value={k}>
                  {t(`admin.ridership.source.${k}`)}
                </option>
              ))}
            </select>
          </label>
          <label style={FIELD}>
            {t("admin.ridership.label")}
            <input value={draft.label} maxLength={120} onChange={(e) => set("label", e.target.value)} />
          </label>
          <label style={FIELD}>
            {t("admin.ridership.period_start")}
            <input type="date" value={draft.period_start} onChange={(e) => set("period_start", e.target.value)} />
          </label>
          <label style={FIELD}>
            {t("admin.ridership.period_end")}
            <input type="date" value={draft.period_end} onChange={(e) => set("period_end", e.target.value)} />
          </label>
          <label style={FIELD}>
            {t("admin.ridership.file")}
            <input
              key={fileInputKey}
              type="file"
              accept=".csv,text/csv"
              onChange={(e) => {
                changed();
                setFile(e.target.files?.[0] ?? null);
              }}
            />
          </label>
        </div>
        {period != null && (
          <p style={{ margin: 0, fontSize: "var(--text-sm)", color: "var(--color-warning-text)" }}>
            {t(`admin.ridership.error.${period}`)}
          </p>
        )}
        {preview.error != null && (
          <p role="alert" style={{ margin: 0, fontSize: "var(--text-sm)", color: "var(--color-warning-text)" }}>
            {uploadError(t, preview.error, t("admin.ridership.preview_error"))}
          </p>
        )}
        <div>
          <AdminButton variant="primary" type="submit" disabled={provenance == null || file == null || preview.isPending}>
            {t("admin.ridership.preview")}
          </AdminButton>
        </div>
      </form>
      {preview.data != null && (
        <PreviewPanel preview={preview.data} committing={commit.isPending} onCommit={onCommit} />
      )}
      {commit.error != null && (
        <p role="alert" style={{ margin: "8px 0 0", fontSize: "var(--text-sm)", color: "var(--color-warning-text)" }}>
          {uploadError(t, commit.error, t("admin.ridership.commit_error"))}
        </p>
      )}

      <h2 style={{ margin: "32px 0 8px", fontSize: "var(--text-lg)" }}>{t("admin.ridership.imports_title")}</h2>
      {imports.error != null && <ErrorBanner error={imports.error} onRetry={() => void imports.refetch()} />}
      {remove.error != null && <ErrorBanner error={remove.error} message={t("admin.ridership.delete_error")} />}
      <DataTable
        caption={t("admin.ridership.table_label")}
        rows={imports.data ?? []}
        columns={columns}
        rowKey={(i) => String(i.id)}
        emptyLabel={t("admin.ridership.empty")}
        settled={imports.data != null}
      />
      {shown != null && <CoveragePanel key={shown.id} item={shown} />}
    </div>
  );
}
