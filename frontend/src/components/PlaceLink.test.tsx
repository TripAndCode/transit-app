import { afterEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import type { UseQueryResult } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { DataEndContext } from "../api/scope";
import { renderWithProviders } from "../test/renderWithProviders";
import * as placesApi from "../pages/places/placesApi";
import { PlaceLink } from "./PlaceLink";

function stubPlaceOf(data: { place_id: string } | null | undefined) {
  return vi.spyOn(placesApi, "usePlaceOfStop").mockReturnValue({ data } as unknown as UseQueryResult<{ place_id: string } | null>);
}

describe("PlaceLink", () => {
  afterEach(() => vi.restoreAllMocks());

  it("links an operator's stop to its place", () => {
    const hook = stubPlaceOf({ place_id: "86319b5721cea2b6" });
    renderWithProviders(
      <MemoryRouter>
        <PlaceLink agencyId={1} stopId="50020 0" />
      </MemoryRouter>,
    );
    expect(hook).toHaveBeenCalledWith(1, "50020 0");
    const href = screen.getByRole("link", { name: "All operators at this place →" }).getAttribute("href")!;
    expect(href).toMatch(/^\/places\/86319b5721cea2b6\?from=\d{4}-\d\d-\d\d&to=\d{4}-\d\d-\d\d$/);
  });

  it("carries the period of the scope it sits in, which ends at the agency's data end", () => {
    stubPlaceOf({ place_id: "86319b5721cea2b6" });
    renderWithProviders(
      <MemoryRouter>
        <DataEndContext value="2026-02-27">
          <PlaceLink agencyId={1} stopId="K1" />
        </DataEndContext>
      </MemoryRouter>,
    );
    expect(screen.getByRole("link")).toHaveAttribute("href", "/places/86319b5721cea2b6?from=2026-01-29&to=2026-02-27");
  });

  it("carries the period the URL states over the default", () => {
    stubPlaceOf({ place_id: "86319b5721cea2b6" });
    renderWithProviders(
      <MemoryRouter initialEntries={["/x?from=2026-02-02&to=2026-02-10"]}>
        <PlaceLink agencyId={1} stopId="K1" />
      </MemoryRouter>,
    );
    expect(screen.getByRole("link")).toHaveAttribute("href", "/places/86319b5721cea2b6?from=2026-02-02&to=2026-02-10");
  });

  it("carries the context the reader set to the place", () => {
    stubPlaceOf({ place_id: "86319b5721cea2b6" });
    renderWithProviders(
      <MemoryRouter>
        <PlaceLink agencyId={1} stopId="K1" context={{ from: "2026-02-02", to: "2026-02-27", date: "" }} />
      </MemoryRouter>,
    );
    expect(screen.getByRole("link")).toHaveAttribute("href", "/places/86319b5721cea2b6?from=2026-02-02&to=2026-02-27");
  });

  it("shows nothing for a stop with no place", () => {
    stubPlaceOf(null);
    renderWithProviders(
      <MemoryRouter>
        <PlaceLink agencyId={1} stopId="x" />
      </MemoryRouter>,
    );
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });
});
