import type { ReactNode } from "react";
import type { ReferenceJudgement } from "../overview/storySentence";

/** One arrow convention for every judgement chip: it describes the delay, so
 *  a lower on-time rate points up like a longer mean delay does. */
const REFERENCE_ARROW: Record<ReferenceJudgement, string> = {
  worse: "↑",
  better: "↓",
  flat: "→",
};

/** A judgement against a trailing reference: muted colour, an arrow and the
 *  word. The word carries the meaning and the arrow is hidden from readers. */
export function ReferenceChip({
  judgement,
  className = "reference-chip",
  tabIndex,
  children,
}: {
  judgement: ReferenceJudgement;
  className?: string;
  tabIndex?: number;
  children: ReactNode;
}) {
  return (
    <span className={`${className} reference-chip--${judgement}`} tabIndex={tabIndex}>
      <span className="reference-chip__arrow" aria-hidden="true">
        {REFERENCE_ARROW[judgement]}
      </span>
      {children}
    </span>
  );
}
