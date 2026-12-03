import { afterEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import type { UseQueryResult } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import type { RouteShapeStop } from "../../api/types";
import * as placesApi from "../../pages/places/placesApi";
import { SelectedStopAside } from "./RouteStopDelay";

const stop = { stop_sequence: 1, stop_name: "紙屋町", stop_id: "K1", lon: 132.45, lat: 34.39, avg_min: 1.2, samples: 40 } as RouteShapeStop;

function renderAside(agencyId: number | null) {
  renderWithProviders(
    <MemoryRouter>
      <SelectedStopAside
        agencyId={agencyId}
        placeContext={{ from: "2026-02-02", to: "2026-02-27" }}
        stops={[stop]} selected={stop} onSelect={() => undefined} />
    </MemoryRouter>,
  );
}

describe("SelectedStopAside", () => {
  afterEach(() => vi.restoreAllMocks());

  it("links the selected stop to its place on a route page", () => {
    const hook = vi.spyOn(placesApi, "usePlaceOfStop").mockReturnValue({
      data: { place_id: "86319b5721cea2b6" },
    } as unknown as UseQueryResult<{ place_id: string } | null>);
    renderAside(3);
    expect(hook).toHaveBeenCalledWith(3, "K1");
    expect(screen.getByRole("link", { name: "All operators at this place →" })).toHaveAttribute(
      "href",
      "/places/86319b5721cea2b6?from=2026-02-02&to=2026-02-27",
    );
  });

  it("leaves a frozen page without the link", () => {
    const hook = vi.spyOn(placesApi, "usePlaceOfStop");
    renderAside(null);
    expect(hook).not.toHaveBeenCalled();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });
});
