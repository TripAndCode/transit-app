import { useState, type CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import { apiErrorDetail } from "../../api/client";
import { useDeleteNote, useSaveNote, type NoteInput } from "../../api/annotations";
import type { Annotation } from "../../api/types";
import { formatDate, formatDateRange } from "../../utils/format";
import { explainingAnnotations } from "./chartAnnotations";
import "./chartAnnotations.css";

/** The API's bounds on a note's text (api/routers/admin_annotations.py). */
const TITLE_MAX = 120;
const BODY_MAX = 2000;

const BUTTON: CSSProperties = {
  minHeight: 24,
  padding: "2px 12px",
  borderRadius: 999,
  border: "1px solid var(--border-subtle)",
  background: "var(--bg-soft)",
  color: "var(--text-secondary)",
  fontSize: "var(--text-xs)",
  cursor: "pointer",
};

const FIELD: CSSProperties = { display: "grid", gap: 4, fontSize: "var(--text-xs)", color: "var(--text-secondary)" };

type Draft = NoteInput & { id: number | null };

/**
 * An admin's notes for the day picked on a chart: the notes covering it, each
 * editable, and a form for a new one dated that day and scoped to the route in
 * view. Mounted only for an admin, and keyed on the day by its caller, so a
 * new pick starts a fresh form.
 */
export function AnnotationNotePanel({
  agencyId,
  date,
  route,
  annotations,
  notesUnavailable,
  onClose,
}: {
  agencyId: number;
  date: string;
  /** The single route the chart is scoped to, if any. */
  route: string | null;
  annotations: readonly Annotation[];
  /** The notes could not be read. Nothing is offered then: a note written
   *  blind could duplicate one the admin cannot see. */
  notesUnavailable: boolean;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const save = useSaveNote();
  const remove = useDeleteNote();
  const [draft, setDraft] = useState<Draft | null>(null);
  const notes = explainingAnnotations(
    annotations.filter((a) => a.kind === "note"),
    date,
    date,
  );

  const startNew = () => {
    save.reset();
    setDraft({
      id: null,
      scope: route ? "route" : "agency",
      scope_id: route,
      start_date: date,
      end_date: date,
      title: "",
      body: "",
    });
  };
  const startEdit = (a: Annotation) => {
    save.reset();
    setDraft({
      id: a.id,
      scope: a.scope,
      scope_id: a.scope_id,
      start_date: a.start_date,
      end_date: a.end_date,
      title: a.title ?? "",
      body: a.body ?? "",
    });
  };
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!draft) return;
    const { id, ...body } = draft;
    save.mutate({ id, agencyId, body }, { onSuccess: () => setDraft(null) });
  };

  return (
    <section data-testid="annotation-note-panel" className="chart-annotation-panel" aria-label={t("annotations.panel.aria", { date: formatDate(date) })}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <strong style={{ fontSize: "var(--text-sm)" }}>{t("annotations.panel.title", { date: formatDate(date, { year: false, weekday: true }) })}</strong>
        <button type="button" style={BUTTON} onClick={onClose}>
          {t("annotations.panel.close")}
        </button>
      </div>
      {notesUnavailable && (
        <p role="status" className="chart-annotation-note">
          {t("annotations.panel.notes_unavailable")}
        </p>
      )}
      {!notesUnavailable && notes.length > 0 && (
        <ul style={{ margin: "6px 0 0", padding: 0, listStyle: "none", display: "grid", gap: 4 }}>
          {notes.map((a) => (
            <li key={a.id} style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", fontSize: "var(--text-xs)" }}>
              <span>
                {a.title} · {formatDateRange(a.start_date, a.end_date, { year: false })}
                {a.scope === "route" && <> · {t("annotations.panel.scope_route_short")}</>}
              </span>
              <button type="button" style={BUTTON} onClick={() => startEdit(a)}>
                {t("annotations.panel.edit")}
              </button>
              <button
                type="button"
                style={BUTTON}
                disabled={remove.isPending}
                onClick={() => {
                  if (a.id != null && window.confirm(t("annotations.panel.delete_confirm", { title: a.title ?? "" }))) remove.mutate({ id: a.id });
                }}
              >
                {t("annotations.panel.delete")}
              </button>
            </li>
          ))}
        </ul>
      )}
      {notesUnavailable ? null : draft == null ? (
        <button type="button" style={{ ...BUTTON, marginTop: 6 }} onClick={startNew}>
          {t("annotations.panel.add")}
        </button>
      ) : (
        <form onSubmit={submit} style={{ display: "grid", gap: 8, marginTop: 8, maxWidth: 520 }}>
          <label style={FIELD}>
            {t("annotations.panel.field_title")}
            <input
              required
              maxLength={TITLE_MAX}
              value={draft.title}
              onChange={(e) => setDraft({ ...draft, title: e.target.value })}
            />
          </label>
          <label style={FIELD}>
            {t("annotations.panel.field_body")}
            <textarea maxLength={BODY_MAX} rows={2} value={draft.body} onChange={(e) => setDraft({ ...draft, body: e.target.value })} />
          </label>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <label style={FIELD}>
              {t("annotations.panel.field_start")}
              <input
                type="date"
                required
                value={draft.start_date}
                onChange={(e) => setDraft({ ...draft, start_date: e.target.value })}
              />
            </label>
            <label style={FIELD}>
              {t("annotations.panel.field_end")}
              <input
                type="date"
                required
                min={draft.start_date}
                value={draft.end_date}
                onChange={(e) => setDraft({ ...draft, end_date: e.target.value })}
              />
            </label>
            {(route || draft.scope === "route") && (
              <label style={FIELD}>
                {t("annotations.panel.field_scope")}
                <select
                  value={draft.scope}
                  onChange={(e) =>
                    setDraft(
                      e.target.value === "route"
                        ? { ...draft, scope: "route", scope_id: draft.scope_id ?? route }
                        : { ...draft, scope: "agency", scope_id: null },
                    )
                  }
                >
                  <option value="agency">{t("annotations.panel.scope_agency")}</option>
                  <option value="route">{t("annotations.panel.scope_route")}</option>
                </select>
              </label>
            )}
          </div>
          <p className="chart-annotation-note">{t("annotations.panel.public_notice")}</p>
          {save.error && (
            <p role="alert" className="chart-annotation-note">
              {apiErrorDetail(save.error) ?? t("annotations.panel.save_failed")}
            </p>
          )}
          <div style={{ display: "flex", gap: 8 }}>
            <button type="submit" style={BUTTON} disabled={save.isPending}>
              {t("annotations.panel.save")}
            </button>
            <button type="button" style={BUTTON} onClick={() => setDraft(null)}>
              {t("annotations.panel.cancel")}
            </button>
          </div>
        </form>
      )}
      {remove.error && (
        <p role="alert" className="chart-annotation-note">
          {apiErrorDetail(remove.error) ?? t("annotations.panel.delete_failed")}
        </p>
      )}
    </section>
  );
}
