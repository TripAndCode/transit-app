import { useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { ConvMessage } from "../../api/types";
import { downloadCsv } from "../../components/analysis/csv";
import { ExportMenu, type ExportMenuItem } from "../../components/ExportMenu";
import { useAgencyCredit } from "../../components/useAgencyCredit";
import { MessageList } from "./MessageList";
import { investigationSteps } from "./investigationSteps";
import type { NextStepAction } from "./nextStepChips";
import { resultConditionTags } from "./resultConditions";
import { downloadSnapshot, resultTableCsv } from "./resultSnapshot";
import { stopEvidence, type StopFocus } from "./stopEvidence";
import { StopEvidenceChart } from "./StopEvidenceChart";
import { StopPatternResult } from "./StopPatternResult";
import { Tooltip } from "../../components/Tooltip";
import "./investigation.css";

export function InvestigationCanvas({ agencyId, agencyName = "", routeGroup, messages, formatRoute, onStepChange, onChip, children }: {
  agencyId: number;
  agencyName?: string;
  /** The line a route code belongs to, so a whole line's routes read as one tag. */
  routeGroup?: (code: string) => string | undefined;
  messages: ConvMessage[];
  formatRoute: (code: string | null | undefined) => string;
  onStepChange?: () => void;
  /** Forwarded to every rendered evidence card's next-step chips — see
   *  RichResult/nextStepChips. The owning AskTab implements the actual
   *  filter/map/compare-previous behavior; this component only threads it
   *  through to whichever message list is on screen. */
  onChip?: (action: NextStepAction) => void;
  children?: ReactNode | ((context: { messages: ConvMessage[]; focus: StopFocus | null }) => ReactNode);
}) {
  const { t } = useTranslation();
  const credit = useAgencyCredit(agencyId);
  const chartRef = useRef<HTMLDivElement>(null);
  const steps = investigationSteps(messages);
  const latest = steps.at(-1);
  const [selection, setSelection] = useState<{ id: number; latestId: number } | null>(null);
  const [logOpen, setLogOpen] = useState(false);
  const [recordedOpen, setRecordedOpen] = useState(false);
  const [focusEdit, setFocusEdit] = useState<{ stepId: number; focus: StopFocus | null } | null>(null);
  function selectStep(next: { id: number; latestId: number } | null) {
    setSelection(next);
    onStepChange?.();
  }
  const followsLatest = selection?.latestId === latest?.id;
  const selected = followsLatest ? steps.find((step) => step.id === selection?.id) ?? latest : latest;
  if (!selected || !latest) return null;
  const isLatest = selected.id === latest.id;
  const focus = focusEdit?.stepId === selected.id ? focusEdit.focus : null;
  const answers = selected.messages.filter((message) => message.role === "assistant");
  const sourceId = answers.find((message) => typeof message.args?.context_message_id === "number")?.args?.context_message_id;
  const source = messages.find((message) => message.message_id === sourceId);
  const visibleAnswers = source && stopEvidence(source) ? [source, ...answers] : answers;
  const tagged = [...answers].reverse().find((message) => message.conditions) ?? answers.at(-1);
  const tags = resultConditionTags(tagged, { t, agencyName, routeLabel: formatRoute, routeGroup });
  const chart = answers.find((message) => message.result?.kind === "series" && Array.isArray(message.result.series) && message.result.series.length > 0);
  const tables = selected.messages.flatMap((message) => {
    const rows = resultTableCsv(agencyId, message, credit);
    return rows ? [{ id: message.message_id, rows }] : [];
  });
  const exportItems: ExportMenuItem[] = answers.length === 0 ? [] : [
    ...tables.map((table, index) => ({
      id: `csv-${table.id}`,
      label: t("ask.workspace.export_csv", { index: index + 1 }),
      onSelect: () => downloadCsv(`ask-${agencyId}-${table.id}`, table.rows),
    })),
    { id: "json", label: t("ask.workspace.export_snapshot"), onSelect: () => downloadSnapshot(agencyId, selected) },
  ];

  return (
    <section className="investigation" aria-label={t("ask.workspace.title")}>
      <header className="investigation-heading">
        <div className="investigation-heading-text">
          <Tooltip label={selected.question || t("ask.workspace.retained_result")}>
            <h2
              // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- heading, not a control; keyboard-focusable only so the tooltip revealing the untruncated question is reachable
              tabIndex={0}
            >
              {selected.question.split("\n")[0] || t("ask.workspace.retained_result")}
            </h2>
          </Tooltip>
          {tags.length > 0 && (
            <ul className="investigation-conditions" aria-label={t("ask.workspace.conditions_label")}>
              {tags.map((tag, index) => <li key={`${index}:${tag}`}>{tag}</li>)}
            </ul>
          )}
        </div>
        {exportItems.length > 0 && (
          <ExportMenu
            showShareLink={false}
            showPrint={false}
            svgContainerRef={chart ? chartRef : undefined}
            pngFilenameBase={chart ? `ask-${agencyId}-${chart.message_id}` : undefined}
            items={exportItems}
          />
        )}
      </header>
      <details className="investigation-history">
        <summary>{t("ask.workspace.steps")} · {t("ask.workspace.step_count", { count: steps.length })}</summary>
      <nav className="investigation-steps" aria-label={t("ask.workspace.steps")}>
        {steps.map((step, index) => (
          <Tooltip key={step.id} label={step.question || t("ask.workspace.retained_result")}>
            <button
              type="button"
              aria-current={step.id === selected.id ? "step" : undefined}
              onClick={() => selectStep({ id: step.id, latestId: latest.id })}
            >
              <span className="clamp-2">
                {index + 1}. {step.question.split("\n")[0] || t("ask.workspace.retained_result")}
              </span>
            </button>
          </Tooltip>
        ))}
      </nav>
      </details>
      {!isLatest && (
        <div className="investigation-history-notice">
          <span>{t("ask.workspace.historical")}</span>
          <button type="button" onClick={() => selectStep(null)}>{t("ask.workspace.return_latest")}</button>
        </div>
      )}
      <p className="investigation-caption">{t("ask.workspace.saved_result_notice")}</p>
      {visibleAnswers.map((message) => {
        const points = stopEvidence(message);
        if (points && message.tool === "route_stop_patterns") return <StopPatternResult
          key={`${selected.id}:${message.message_id}`} messageId={message.message_id} points={points}
          message={message} onFocus={(next) => setFocusEdit({ stepId: selected.id, focus: next })} />;
        return points ? <StopEvidenceChart key={`${selected.id}:${message.message_id}`} messageId={message.message_id} points={points}
          message={message} onFocus={(next) => setFocusEdit({ stepId: selected.id, focus: next })} />
          : <div key={message.message_id} ref={message.message_id === chart?.message_id ? chartRef : undefined}>
            <MessageList messages={[message]} formatRoute={formatRoute} t={t} onChip={onChip} agencyId={agencyId} />
          </div>;
      })}
      <details
        className="investigation-log"
        open={recordedOpen}
        onToggle={(event) => setRecordedOpen(event.currentTarget.open)}
      >
        <summary>{t("ask.evidence.recorded")}</summary>
        {recordedOpen && <MessageList messages={selected.messages.filter((message) => message.role !== "user")} formatRoute={formatRoute} t={t} onChip={onChip} agencyId={agencyId} />}
      </details>
      {isLatest && (typeof children === "function" ? children({ messages, focus }) : children)}
      <details
        className="investigation-log"
        open={logOpen}
        onToggle={(event) => setLogOpen(event.currentTarget.open)}
      >
        <summary>{t("ask.workspace.full_log")}</summary>
        {logOpen && <MessageList messages={messages} formatRoute={formatRoute} t={t} onChip={onChip} agencyId={agencyId} />}
      </details>
    </section>
  );
}
