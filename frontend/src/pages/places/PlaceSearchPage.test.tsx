import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { UseQueryResult } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import i18n from "../../i18n";
import * as placesApi from "./placesApi";
import type { PlaceHit } from "./placesApi";
import { PlaceSearchPage } from "./PlaceSearchPage";

const hits: PlaceHit[] = [
  { place_id: "86319b5721cea2b6", name: "紙屋町", agencies: ["A交通", "B電鉄"], stops: 15 },
  { place_id: "0f00000000000000", name: null, agencies: ["A交通"], stops: 1 },
];

function stubSearch(places: PlaceHit[]) {
  return vi.spyOn(placesApi, "usePlaceSearch").mockImplementation(
    (text) => ({ data: text.trim() ? { places } : undefined, error: null }) as unknown as UseQueryResult<{ places: PlaceHit[] }>,
  );
}

function renderSearch(entry = "/places") {
  renderWithProviders(
    <MemoryRouter initialEntries={[entry]}>
      <Routes>
        <Route path="/places" element={<PlaceSearchPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("PlaceSearchPage", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("en");
  });
  afterEach(() => vi.restoreAllMocks());

  it("lists the places a name finds, each linking to its page with its operators", async () => {
    const hook = stubSearch(hits);
    renderSearch();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    await userEvent.type(screen.getByRole("searchbox", { name: "Stop name" }), "紙屋");
    expect(hook).toHaveBeenLastCalledWith("紙屋");
    expect(screen.getByRole("link", { name: "紙屋町" })).toHaveAttribute("href", "/places/86319b5721cea2b6");
    expect(screen.getByText("A交通, B電鉄 · 15 stops")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Unnamed stop" })).toBeInTheDocument();
  });

  it("says when nothing matches", () => {
    stubSearch([]);
    renderSearch("/places?q=zzz");
    expect(screen.getByText("No place matches that name.")).toBeInTheDocument();
  });
});
