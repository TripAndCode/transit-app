import { useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { ConvMessage, ToolResult } from "../../api/types";
import { downloadCsv } from "../../components/analysis/csv";
import { ExportMenu, type ExportMenuItem } from "../../components/ExportMenu";
import { useAgencyCredit } from "../../components/useAgencyCredit";
import { MessageList } from "./MessageList";
import { EvidenceCard } from "./RichResult";
import { investigationSteps } from "./investigationSteps";
import { askedFrom, type NextStepAction } from "./nextStepChips";
import { resultConditionTags } from "./resultConditions";
import { downloadSnapshot, resultTableCsv } from "./resultSnapshot";
import { stopEvidence, type StopFocus } from "./stopEvidence";
import { StopEvidenceChart } from "./StopEvidenceChart";
import { StopPatternResult } from "./StopPatternResult";
import { ResultProvenance } from "./ResultProvenance";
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
  onChip?: (action: NextStepAction) => void;
  children?: ReactNode | ((context: { messages: ConvMessage[]; focus: StopFocus | null }) => ReactNode);
}) {
  const { t } = useTranslation();
  const credit = useAgencyCredit(agencyId);
  const chartRef = useRef<HTMLDivElement>(null);
  const steps = investigationSteps(messages);
  const latest = steps.at(-1);
  const [selection, setSelection] = useState<{ id: number; latestId: number } | null>(null);
  const [focusEdit, setFocusEdit] = useState<{ stepId: number; focus: StopFocus | null } | null>(null);
  function selectStep(next: { id: number; latestId: number } | null) {
    setSelection(next);
    onStepChange?.();
  }
  const followsLatest = selection?.latestId === latest?.id;
  const selected = followsLatest ? steps.find((step) => step.id === selection?.id) ?? latest : latest;
  if (!selected || !latest) return null;
  const isLatest = selected.id === latest.id;
  const onStepChip = onChip && ((action: NextStepAction) => onChip(askedFrom(action, selected.question, t)));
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
      {!isLatest && (
        <div className="investigation-history-notice">
          <span>{t("ask.workspace.historical")}</span>
          <button type="button" onClick={() => selectStep(null)}>{t("ask.workspace.return_latest")}</button>
        </div>
      )}
      <p className="investigation-caption">{t("ask.workspace.saved_result_notice")}</p>
      {visibleAnswers.map((message) => {
        const points = stopEvidence(message);
        if (!points) return <div key={message.message_id} ref={message.message_id === chart?.message_id ? chartRef : undefined}>
          <MessageList messages={[message]} formatRoute={formatRoute} t={t} onChip={onStepChip} agencyId={agencyId} />
        </div>;
        const onFocus = (next: StopFocus | null) => setFocusEdit({ stepId: selected.id, focus: next });
        const stops = message.tool === "route_stop_patterns"
          ? <StopPatternResult key={`${selected.id}:${message.message_id}`} messageId={message.message_id} points={points} onFocus={onFocus} />
          : <StopEvidenceChart key={`${selected.id}:${message.message_id}`} messageId={message.message_id} points={points} onFocus={onFocus} />;
        // A source carried over from an earlier step is context for this step's
        // answer; its own next steps belong to the step that asked for it.
        if (message === source || !message.result) return stops;
        return <EvidenceCard key={`${selected.id}:${message.message_id}`} result={message.result as ToolResult} tool={message.tool}
          args={message.args} conditions={message.conditions} definition={message.definition}
          onChip={onStepChip} agencyId={agencyId} t={t}>
          {stops}
        </EvidenceCard>;
      })}
      <ResultProvenance steps={steps} selectedId={selected.id} answers={visibleAnswers} t={t}
        onSelect={(id) => selectStep({ id, latestId: latest.id })} />
      {isLatest && (typeof children === "function" ? children({ messages, focus }) : children)}
    </section>
  );
}
