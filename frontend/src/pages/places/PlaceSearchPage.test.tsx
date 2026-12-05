import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { UseQueryResult } from "@tanstack/react-query";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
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
        <Route
          path="/places"
          element={
            <>
              <PlaceSearchPage />
              <Link to="/places">to the empty search</Link>
              <Link to="/places?q=紙屋">to the search for 紙屋</Link>
            </>
          }
        />
      </Routes>
    </MemoryRouter>,
  );
}

describe("PlaceSearchPage", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("en");
  });
  afterEach(() => vi.restoreAllMocks());

  it("passes on only the period the URL states, never a default one", async () => {
    stubSearch(hits);
    renderSearch("/places?q=紙屋&from=2026-02-02&to=2026-02-27");
    expect(await screen.findByRole("link", { name: "紙屋町" })).toHaveAttribute(
      "href",
      "/places/86319b5721cea2b6?from=2026-02-02&to=2026-02-27",
    );
  });

  it("lists the places a name finds, each linking to its page with its operators", async () => {
    const hook = stubSearch(hits);
    renderSearch();
    expect(screen.queryByRole("link", { name: "紙屋町" })).not.toBeInTheDocument();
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

  it("shows the URL's search after a navigation that keeps the page mounted", async () => {
    stubSearch(hits);
    renderSearch();
    const box = screen.getByRole("searchbox", { name: "Stop name" });
    await userEvent.type(box, "紙屋");
    expect(await screen.findByRole("link", { name: "紙屋町" })).toBeInTheDocument();
    // The sidebar's link to the empty search clears the box with the list.
    await userEvent.click(screen.getByRole("link", { name: "to the empty search" }));
    expect(box).toHaveValue("");
    expect(screen.queryByRole("link", { name: "紙屋町" })).not.toBeInTheDocument();
    // Back to the search for 紙屋: the box says what the list shows.
    await userEvent.click(screen.getByRole("link", { name: "to the search for 紙屋" }));
    expect(box).toHaveValue("紙屋");
    expect(screen.getByRole("link", { name: "紙屋町" })).toBeInTheDocument();
  });

  it("drops a draft typed against another search when the URL moves", async () => {
    stubSearch(hits);
    renderSearch("/places?q=紙屋");
    const box = screen.getByRole("searchbox", { name: "Stop name" });
    fireEvent.change(box, { target: { value: "八丁堀" } });
    expect(box).toHaveValue("八丁堀");
    await userEvent.click(screen.getByRole("link", { name: "to the empty search" }));
    expect(box).toHaveValue("");
    await new Promise((resolve) => setTimeout(resolve, 400));
    expect(box).toHaveValue("");
  });

  it("says when nothing matches", () => {
    stubSearch([]);
    renderSearch("/places?q=zzz");
    expect(screen.getByText("No place matches that name.")).toBeInTheDocument();
  });
});
