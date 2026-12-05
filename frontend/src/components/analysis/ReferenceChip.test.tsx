import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ReferenceChip } from "./ReferenceChip";

describe("ReferenceChip", () => {
  it.each([
    ["worse", "↑"],
    ["better", "↓"],
    ["flat", "→"],
  ] as const)("marks a %s judgement with its tone class and the arrow %s, hidden from readers", (judgement, arrow) => {
    render(<ReferenceChip judgement={judgement}>the word</ReferenceChip>);
    const chip = screen.getByText("the word");
    expect(chip).toHaveClass("reference-chip", `reference-chip--${judgement}`);
    const arrowEl = chip.querySelector(".reference-chip__arrow")!;
    expect(arrowEl).toHaveTextContent(arrow);
    expect(arrowEl).toHaveAttribute("aria-hidden", "true");
  });

  it("takes another base class and keeps the tone class", () => {
    render(<ReferenceChip judgement="worse" className="ov-hero-reference-chip">x</ReferenceChip>);
    expect(screen.getByText("x")).toHaveClass("ov-hero-reference-chip", "reference-chip--worse");
  });
});
