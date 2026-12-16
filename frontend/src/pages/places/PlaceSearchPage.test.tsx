import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { UseQueryResult } from "@tanstack/react-query";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import i18n from "../../i18n";
import * as placesApi from "./placesApi";
import type { PlaceHit, PlaceSearch } from "./placesApi";
import { PlaceSearchPage } from "./PlaceSearchPage";

const hits: PlaceHit[] = [
  { place_id: "86319b5721cea2b6", name: "紙屋町", agencies: ["A交通", "B電鉄"], operators: 2, stops: 15 },
  { place_id: "0f00000000000000", name: null, agencies: ["A交通"], operators: 1, stops: 1 },
];

function stubSearch(places: PlaceHit[], { truncated = false, isPlaceholderData = false } = {}) {
  return vi.spyOn(placesApi, "usePlaceSearch").mockImplementation(
    (text) =>
      ({
        data: text.trim() ? { places, truncated } : undefined,
        error: null,
        isPlaceholderData,
      }) as unknown as UseQueryResult<PlaceSearch>,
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
    expect(screen.getByRole("link", { name: "Unnamed stop" })).toBeInTheDocument();
  });

  it("puts the places several operators serve in a table and the rest under their operator", () => {
    stubSearch([
      { place_id: "a", name: "紙屋町", agencies: ["A交通", "B電鉄"], operators: 2, stops: 15 },
      { place_id: "b", name: "八丁堀", agencies: ["B電鉄"], operators: 1, stops: 2 },
      { place_id: "c", name: "本通", agencies: ["A交通"], operators: 1, stops: 1 },
      { place_id: "d", name: null, agencies: ["A交通"], operators: 1, stops: 3 },
    ]);
    renderSearch("/places?q=紙屋");
    const shared = screen.getByRole("table", { name: "Served by more than one operator" });
    const [header, row] = within(shared).getAllByRole("row");
    expect(within(header).getAllByRole("columnheader").map((c) => c.textContent)).toEqual(["Place", "Operators", "Stops"]);
    expect(within(row).getAllByRole("cell").map((c) => c.textContent)).toEqual(["紙屋町", "A交通, B電鉄", "15"]);
    expect(within(shared).queryByRole("link", { name: "八丁堀" })).not.toBeInTheDocument();

    const single = screen.getByRole("region", { name: "Served by one operator" });
    expect(within(single).getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["A交通", "B電鉄"]);
    const [a, b] = within(single).getAllByRole("list");
    expect(within(a).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["本通1 stop", "Unnamed stop3 stops"]);
    expect(within(b).getByRole("link", { name: "八丁堀" })).toHaveAttribute("href", "/places/b");
  });

  it("reads two operators of one name as a place several operators serve", () => {
    stubSearch([{ place_id: "a", name: "紙屋町", agencies: ["A交通"], operators: 2, stops: 4 }]);
    renderSearch("/places?q=紙屋");
    const shared = screen.getByRole("table", { name: "Served by more than one operator" });
    expect(within(shared).getByRole("link", { name: "紙屋町" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Served by one operator" })).not.toBeInTheDocument();
  });

  it("leaves out the table when no place found is served by more than one operator", () => {
    stubSearch([{ place_id: "c", name: "本通", agencies: ["A交通"], operators: 1, stops: 1 }]);
    renderSearch("/places?q=本通");
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Served by one operator" })).toBeInTheDocument();
    expect(screen.getByText(/Each count is the number of stops/)).toBeInTheDocument();
  });

  it("says how many places it shows and what each count counts", () => {
    stubSearch(hits);
    renderSearch("/places?q=紙屋");
    expect(screen.getByRole("status")).toHaveTextContent("2 places with “紙屋” in their name or a stop's name.");
    expect(screen.getByText(/Each count is the number of stops \(boarding points\) at the place/)).toBeInTheDocument();
  });

  it("asks for a little more text when the search stopped at its limit", () => {
    stubSearch(hits, { truncated: true });
    renderSearch("/places?q=駅");
    expect(screen.getByRole("status")).toHaveTextContent(
      "Showing the first 2 places with “駅” in their name or a stop's name. Type a little more to narrow them down.",
    );
  });

  it("quotes only as much of the text as was searched for", () => {
    stubSearch(hits);
    const searched = "紙".repeat(64);
    renderSearch(`/places?q=${searched}屋`);
    expect(screen.getByRole("status")).toHaveTextContent(`“${searched}” in their name`);
  });

  it("says nothing about the count while the list still shows the previous search", () => {
    stubSearch(hits, { isPlaceholderData: true });
    renderSearch("/places?q=紙屋町");
    expect(screen.getByRole("link", { name: "紙屋町" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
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
    expect(screen.getByRole("status")).toHaveTextContent("No place matches that name.");
  });
});
