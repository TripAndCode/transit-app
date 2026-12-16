import type { TFunction } from "i18next";
import type { ConvMessage, ToolResult } from "../../api/types";
import { RichResult } from "./RichResult";
import type { NextStepAction } from "./nextStepChips";
import "./messageList.css";

export function MessageList({
  messages,
  formatRoute,
  t,
  onChip,
  agencyId,
}: {
  messages: ConvMessage[];
  formatRoute: (rc: string | null | undefined) => string;
  t: TFunction;
  /** Forwarded to each message's evidence card next-step chips. When
   *  omitted the chips still render, but every action is a no-op. */
  onChip?: (action: NextStepAction) => void;
  /** Forwarded to each evidence card, which links to its question's screen. */
  agencyId?: number | null;
}) {
  return (
    <>
      {messages.map((m) => (
        <Bubble key={m.message_id} msg={m} formatRoute={formatRoute} t={t} onChip={onChip} agencyId={agencyId} />
      ))}
    </>
  );
}

function Bubble({
  msg,
  formatRoute,
  t,
  onChip,
  agencyId,
}: {
  msg: ConvMessage;
  formatRoute: (rc: string | null | undefined) => string;
  t: TFunction;
  onChip?: (action: NextStepAction) => void;
  agencyId?: number | null;
}) {
  const isUser = msg.role === "user";
  const result = msg.result as ToolResult | null;
  const wide = !isUser && (result?.kind === "table" || result?.kind === "series");

  return (
    <div className={isUser ? "msg-row msg-row--user" : "msg-row msg-row--assistant"}>
      <div
        className={isUser ? "msg-bubble msg-bubble--user" : "msg-bubble msg-bubble--assistant"}
        style={{
          maxWidth: wide ? "100%" : "85%",
          width: wide ? "100%" : undefined,
          whiteSpace: isUser ? "pre-wrap" : undefined,
        }}
      >
        {result ? (
          <RichResult
            result={result}
            fallbackText={msg.rendered_summary ?? ""}
            formatRoute={formatRoute}
            t={t}
            tool={msg.tool}
            args={msg.args}
            conditions={msg.conditions}
            definition={msg.definition}
            onChip={onChip}
            agencyId={agencyId}
          />
        ) : (
          <span style={{ whiteSpace: "pre-wrap" }}>{msg.rendered_summary ?? msg.tool}</span>
        )}
      </div>
    </div>
  );
}
