import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import type { UseQueryResult } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import i18n from "../../i18n";
import * as experimentsApi from "./experimentsApi";
import type { ExperimentSummary } from "./experimentsApi";
import { ExperimentListPage } from "./ExperimentListPage";

function stub(experiments: ExperimentSummary[]) {
  vi.spyOn(experimentsApi, "useExperiments").mockReturnValue({
    data: { experiments },
    error: null,
    refetch: vi.fn(),
  } as unknown as UseQueryResult<{ experiments: ExperimentSummary[] }>);
}

function renderPage() {
  renderWithProviders(
    <MemoryRouter>
      <ExperimentListPage />
    </MemoryRouter>,
  );
}

describe("ExperimentListPage", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("en");
  });
  afterEach(() => vi.restoreAllMocks());

  it("links each experiment", () => {
    stub([{ id: 4, name: "Feeder pilot", start_date: "2026-11-20", end_date: "2026-11-26" }]);
    renderPage();
    expect(screen.getByRole("link", { name: "Feeder pilot" })).toHaveAttribute("href", "/experiments/4");
  });

  it("says when no experiment is defined", () => {
    stub([]);
    renderPage();
    expect(screen.getByText("No pilot has been defined yet.")).toBeInTheDocument();
  });
});
