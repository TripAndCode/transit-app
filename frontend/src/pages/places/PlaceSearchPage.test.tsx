import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen } from "@testing-library/react";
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
    const box = screen.getByRole("searchbox", { name: "Stop name" });
    expect(box).toHaveAttribute("maxLength", "64");
    await userEvent.type(box, "紙屋");
    expect(await screen.findByRole("link", { name: "紙屋町" })).toHaveAttribute("href", "/places/86319b5721cea2b6");
    // Asked for once the typing settled, not for every keystroke.
    expect(hook).toHaveBeenLastCalledWith("紙屋");
    expect(hook).not.toHaveBeenCalledWith("紙");
    expect(screen.getByText("A交通, B電鉄 · 15 stops")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Unnamed stop" })).toBeInTheDocument();
  });

  it("asks for nothing while a word is still being composed", async () => {
    const hook = stubSearch(hits);
    renderSearch();
    const box = screen.getByRole("searchbox", { name: "Stop name" });
    fireEvent.compositionStart(box);
    fireEvent.change(box, { target: { value: "かみや" } });
    await new Promise((resolve) => setTimeout(resolve, 400));
    expect(hook).not.toHaveBeenCalledWith("かみや");
    fireEvent.change(box, { target: { value: "紙屋町" } });
    fireEvent.compositionEnd(box);
    expect(await screen.findByRole("link", { name: "紙屋町" })).toBeInTheDocument();
    expect(hook).toHaveBeenLastCalledWith("紙屋町");
  });

  it("says when nothing matches", () => {
    stubSearch([]);
    renderSearch("/places?q=zzz");
    expect(screen.getByText("No place matches that name.")).toBeInTheDocument();
  });
});
