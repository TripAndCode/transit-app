import { useTranslation } from "react-i18next";
import { useRouteNames } from "../api/useRouteNames";
import { buildCardTemplates, cardArgs, type CardTemplate } from "./askCardTemplates";
import { ParamStrip } from "./ParamStrip";
import { CardTemplateIcon } from "./CardTemplateIcon";

type QuestionDockProps = {
  agencyId: number;
  busy: boolean;
  /** Called when the user taps 実行. Caller is responsible for thread
   *  creation and appendMsg dispatch; call onRunComplete once that settles
   *  (or immediately, matching the prior fire-and-forget behavior). */
  onSubmit: (payload: {
    tool: string;
    args: Record<string, unknown>;
    user_summary: string;
  }) => void | Promise<void>;
  /** Which template is currently composing (or null if idle). Owned by the
   *  caller, whose disclosure around the dock opens while one is. */
  composingId: string | null;
  /** Current param values for the composing template. */
  values: Record<string, unknown>;
  /** A toolbar chip tapped. */
  onChipTap: (tpl: CardTemplate) => void;
  onValueChange: (name: string, next: unknown) => void;
  /** Called after Run dispatches, so the caller resets composingId/values. */
  onRunComplete: () => void;
};

export function QuestionDock({
  agencyId,
  busy,
  onSubmit,
  composingId,
  values,
  onChipTap,
  onValueChange,
  onRunComplete,
}: QuestionDockProps) {
  const { t } = useTranslation();
  const routeNames = useRouteNames(agencyId);
  // buildCardTemplates() returns static title_key/param specs (i18n-agnostic;
  // labels are translated later via t()), so it's cheap and safe to call
  // directly on every render — no useMemo (see AGENTS.md).
  const templates = buildCardTemplates();

  const composing = templates.find((tpl) => tpl.id === composingId) ?? null;

  function handleRun() {
    if (!composing) return;
    const args = cardArgs(composing, values);
    const summary = composing.buildSummary(values, t, routeNames.format);
    onSubmit({ tool: composing.tool, args, user_summary: summary });
    onRunComplete();
  }

  const missing = composing
    ? composing.params
        .filter((p) => p.kind === "route" && p.required && !values[p.name])
        .map((p) => p.name)
    : [];

  return (
    <div
      style={{
        flexShrink: 0,
        padding: "10px 16px 14px",
        background: "var(--bg-surface, white)",
        borderTop: "1px solid var(--border-soft, rgba(0,0,0,0.06))",
      }}
    >
      <div
        style={{
          border: "1px solid var(--border-soft, rgba(0,0,0,0.08))",
          borderRadius: 12,
          padding: "10px 12px",
          boxShadow: composing ? "var(--el-1)" : "none",
          transition: "box-shadow var(--transition)",
        }}
      >
        {composing && (
          <ParamStrip
            template={composing}
            agencyId={agencyId}
            values={values}
            onChange={onValueChange}
            onSubmit={handleRun}
            busy={busy}
            missing={missing}
          />
        )}

        <div
          role="toolbar"
          aria-label={t("ask.dock.chip_strip_aria")}
          style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}
        >
          {templates.map((tpl) => {
            const active = composingId === tpl.id;
            return (
              <button
                key={tpl.id}
                type="button"
                onClick={() => onChipTap(tpl)}
                disabled={busy && !active}
                aria-disabled={busy && !active}
                aria-pressed={active}
                style={{
                  background: active ? "var(--accent)" : "var(--bg-soft)",
                  color: active ? "var(--on-accent)" : "var(--text-primary)",
                  border: "1px solid",
                  borderColor: active
                    ? "var(--accent)"
                    : "var(--border-soft, rgba(0,0,0,0.08))",
                  borderRadius: 999,
                  padding: "5px 14px",
                  fontSize: 13,
                  cursor: busy && !active ? "not-allowed" : "pointer",
                  opacity: busy && !active ? 0.6 : 1,
                  transition: "background var(--transition), color var(--transition)",
                }}
                title={t(tpl.title_key)}
              >
                <CardTemplateIcon icon={tpl.icon} /> {t(tpl.title_key)}
              </button>
            );
          })}
          {!composing && (
            <span
              style={{
                fontSize: "var(--text-xs)",
                color: "var(--text-tertiary, #999)",
                marginLeft: 6,
              }}
            >
              {t("ask.dock.chip_strip_idle_hint")}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
