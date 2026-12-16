import { useState } from "react";
import type { TFunction } from "i18next";
import type { ConvMessage } from "../../api/types";
import { DefinitionMetaBlock } from "../../components/DefinitionMetaBlock";
import { Tooltip } from "../../components/Tooltip";
import type { InvestigationStep } from "./investigationSteps";
import { provenancePath, resultRowCount, toolLabel } from "./provenance";
import "./resultProvenance.css";

/** Where the result on screen came from: the investigation's steps (the way
 *  back to an earlier one), then for each answer shown how it was computed,
 *  under which definition, and the arguments and data it recorded. Folded
 *  by default, after the result, so the result itself leads. */
export function ResultProvenance({ steps, selectedId, onSelect, answers, t }: {
  steps: InvestigationStep[];
  selectedId: number;
  onSelect: (stepId: number) => void;
  answers: ConvMessage[];
  t: TFunction;
}) {
  const recorded = answers.filter((message) => message.tool || message.result);
  return (
    <details className="result-provenance">
      <summary>
        {t("ask.evidence.disclosure_title")}
        <span className="result-provenance-subtitle">{t("ask.evidence.disclosure_subtitle")}</span>
      </summary>
      <h3>{t("ask.workspace.steps")} · {t("ask.workspace.step_count", { count: steps.length })}</h3>
      <nav className="investigation-steps" aria-label={t("ask.workspace.steps")}>
        {steps.map((step, index) => (
          <Tooltip key={step.id} label={step.question || t("ask.workspace.retained_result")}>
            <button
              type="button"
              aria-current={step.id === selectedId ? "step" : undefined}
              onClick={() => onSelect(step.id)}
            >
              <span className="clamp-2">
                {index + 1}. {step.question.split("\n")[0] || t("ask.workspace.retained_result")}
              </span>
            </button>
          </Tooltip>
        ))}
      </nav>
      {answers.map((message) => <AnswerProvenance key={message.message_id} message={message} t={t} />)}
      {recorded.length > 0 && <RecordedData recorded={recorded} t={t} />}
    </details>
  );
}

/** The raw arguments and result each answer recorded. A result can hold many
 *  rows, so it is serialized only once the reader opens it. */
function RecordedData({ recorded, t }: { recorded: ConvMessage[]; t: TFunction }) {
  const [open, setOpen] = useState(false);
  return (
    <details className="result-provenance-recorded" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>{t("ask.evidence.recorded")}</summary>
      {open && recorded.map((message) => (
        <pre key={message.message_id}>
          {JSON.stringify({ tool: message.tool, args: message.args, result: message.result }, null, 2)}
        </pre>
      ))}
    </details>
  );
}

function AnswerProvenance({ message, t }: { message: ConvMessage; t: TFunction }) {
  const path = provenancePath(message);
  const label = toolLabel(message.tool, t);
  const count = resultRowCount(message.result);
  return (
    <section className="result-provenance-answer">
      <div className="result-provenance-badges">
        <span className="result-provenance-path" data-path={path}>
          {t(path === "sql" ? "ask.evidence.badge.sql" : "ask.evidence.badge.llm")}
        </span>
        {count != null && <span>{t("ask.evidence.row_count", { count })}</span>}
      </div>
      <dl>
        {label && (
          <>
            <dt>{t("ask.evidence.disclosure_aggregation")}</dt>
            <dd>{label}</dd>
          </>
        )}
        <dt>{t("ask.evidence.disclosure_confidence")}</dt>
        <dd>{t(path === "sql" ? "ask.evidence.confidence.sql" : "ask.evidence.confidence.llm")}</dd>
      </dl>
      {message.definition && <DefinitionMetaBlock definition={message.definition} />}
    </section>
  );
}
