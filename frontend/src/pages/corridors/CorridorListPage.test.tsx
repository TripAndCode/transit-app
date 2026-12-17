import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import type { UseQueryResult } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import i18n from "../../i18n";
import * as corridorsApi from "./corridorsApi";
import type { CorridorSummary } from "./corridorsApi";
import { CorridorListPage } from "./CorridorListPage";

function stub(corridors: CorridorSummary[]) {
  vi.spyOn(corridorsApi, "useCorridors").mockReturnValue({
    data: { corridors },
    error: null,
    refetch: vi.fn(),
  } as unknown as UseQueryResult<{ corridors: CorridorSummary[] }>);
}

function renderPage() {
  renderWithProviders(
    <MemoryRouter>
      <CorridorListPage />
    </MemoryRouter>,
  );
}

describe("CorridorListPage", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("en");
  });
  afterEach(() => vi.restoreAllMocks());

  it("links each corridor and names its places in order", () => {
    stub([
      {
        id: 3,
        name: "広島駅–紙屋町",
        points: [
          { position: 0, place_id: "p0", state: "ok", name: "広島駅", lat: null, lon: null },
          { position: 1, place_id: null, state: "unresolved", name: null, lat: null, lon: null },
          { position: 2, place_id: "p2", state: "ok", name: "紙屋町", lat: null, lon: null },
        ],
      },
    ]);
    renderPage();
    expect(screen.getByRole("link", { name: "広島駅–紙屋町" })).toHaveAttribute("href", "/corridors/3");
    expect(screen.getByText("広島駅 → A place that can no longer be found → 紙屋町")).toBeInTheDocument();
  });

  it("says why the list is empty and offers the place search as the one way on", () => {
    stub([]);
    renderPage();
    expect(screen.getByRole("note")).toHaveTextContent(
      "No corridor has been defined yet. Once an admin sets out a run of places in order, it is listed here.",
    );
    expect(screen.queryByRole("heading", { name: /No corridor/ })).not.toBeInTheDocument();
    expect(screen.getAllByRole("link")).toHaveLength(1);
    expect(screen.getByRole("link", { name: "Find a place" })).toHaveAttribute("href", "/places");
  });

  it("leaves pilot evaluations to the sidebar", () => {
    stub([]);
    renderPage();
    expect(screen.queryByRole("link", { name: /pilot/i })).not.toBeInTheDocument();
  });

  it("lists corridors without the empty note or the place search", () => {
    stub([{ id: 1, name: "A–B", points: [] }]);
    renderPage();
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Find a place" })).not.toBeInTheDocument();
  });
});
