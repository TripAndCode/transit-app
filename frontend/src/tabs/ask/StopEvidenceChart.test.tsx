import { describe, it, expect, vi, afterEach } from "vitest";
import { fireEvent, screen } from "@testing-library/react";
import i18n from "../../i18n";
import { renderWithProviders } from "../../test/renderWithProviders";
import { StopEvidenceChart } from "./StopEvidenceChart";
import * as isAdmin from "../../api/useIsAdmin";
import type { StopEvidence } from "./stopEvidence";

const t = i18n.getFixedT("en");

const points: StopEvidence[] = [
  { sequence: 1, name: "Central", minutes: 4.2, samples: 30 },
  { sequence: 2, name: "North", minutes: 5.1, samples: 25 },
];

describe("StopEvidenceChart provenance", () => {
  it("leaves the source badge to the result's provenance disclosure", () => {
    renderWithProviders(<StopEvidenceChart messageId={1} points={points} />);
    expect(screen.queryByText(t("ask.evidence.badge.sql"))).not.toBeInTheDocument();
  });
});

describe("StopEvidenceChart stop bar tooltip", () => {
  it("replaces the native title with a keyboard-reachable Tooltip", () => {
    renderWithProviders(<StopEvidenceChart messageId={1} points={points} />);
    const bar = screen.getAllByRole("button")[0];
    expect(bar).not.toHaveAttribute("title");
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
    fireEvent.focusIn(bar);
    expect(screen.getByRole("tooltip")).toHaveTextContent("Central · #1");
    fireEvent.focusOut(bar);
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  });
});

describe("StopEvidenceChart detail placement", () => {
  it("re-measures once per frame while the strip scrolls", () => {
    const raf = vi.spyOn(window, "requestAnimationFrame").mockImplementation(() => 1);
    const { container } = renderWithProviders(<StopEvidenceChart messageId={1} points={points} />);
    fireEvent.click(screen.getAllByRole("button", { pressed: false })[0]);
    raf.mockClear();
    const strip = container.querySelector<HTMLElement>(".stop-evidence-scroll")!;
    for (let i = 0; i < 5; i++) fireEvent.scroll(strip);
    expect(raf).toHaveBeenCalledTimes(1);
    raf.mockRestore();
  });
});

describe("StopEvidenceChart raw stop id", () => {
  afterEach(() => vi.restoreAllMocks());
  const withId: StopEvidence[] = [{ sequence: 1, name: "Central", minutes: 4.2, samples: 30, stopId: "S-0042" }];

  it.each([
    [true, true],
    [false, false],
  ])("for admin=%s shows the GTFS stop id: %s", (admin, shown) => {
    vi.spyOn(isAdmin, "useIsAdmin").mockReturnValue(admin);
    renderWithProviders(<StopEvidenceChart messageId={1} points={withId} />);
    fireEvent.click(screen.getAllByRole("button", { pressed: false })[0]);
    expect(screen.queryByText("S-0042") !== null).toBe(shown);
  });
});
