import { afterEach, describe, expect, it, vi } from "vitest";
import { within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import * as hooks from "../../api/hooks";
import type { Route as RouteRecord } from "../../api/types";
import { RouteDelayGroups } from "./RouteDelayGroups";

/** A route delay row: (route_code, service, avg_min, p50_min, p90_min, samples). */
const row = (code: string, avg: number | null, samples = 120): unknown[] => [code, null, avg, null, null, samples];

function render(rows: unknown[][], routes: RouteRecord[] = []) {
  vi.spyOn(hooks, "useRoutes").mockReturnValue({ data: routes, isLoading: false } as never);
  return renderWithProviders(
    <MemoryRouter initialEntries={["/agencies/1/analysis"]}>
      <Routes>
        <Route
          path="/agencies/:agencyId/analysis"
          element={<RouteDelayGroups rows={rows} minSamples={100} showStatistics={false} />}
        />
      </Routes>
    </MemoryRouter>,
  );
}

const groups = () => [...document.querySelectorAll<HTMLDetailsElement>("details.route-delay-group")];
const summaryOf = (group: HTMLDetailsElement) => group.querySelector("summary") as HTMLElement;

describe("RouteDelayGroups", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("folds the list into the delay ramp's bands, heaviest first, with only the heaviest open", () => {
    render([row("A", 1.2), row("B", 7.09), row("C", 3.0), row("D", 4.2), row("E", 5.6)]);
    expect(groups().map((g) => summaryOf(g).querySelector(".route-delay-group__range")?.textContent)).toEqual([
      "5 min or more",
      "3.5–5 min",
      "2.5–3.5 min",
      "under 2.5 min",
    ]);
    expect(groups().map((g) => g.open)).toEqual([true, false, false, false]);
  });

  it("says how many routes each band holds and which one runs latest", () => {
    render([row("A", 1.2), row("B", 7.09), row("E", 5.6), row("C", 3.0)]);
    const [heavy, , light] = groups();
    expect(summaryOf(heavy)).toHaveTextContent("2 routes");
    expect(summaryOf(heavy)).toHaveTextContent("Slowest: Unnamed route (ID B), avg 7.1 min.");
    expect(summaryOf(light)).toHaveTextContent("1 route");
    expect(summaryOf(light)).toHaveTextContent("Slowest: Unnamed route (ID A), avg 1.2 min.");
  });

  it("draws a closed band's rows only once the reader opens it", async () => {
    render([row("A", 6), row("B", 1.4)]);
    expect(groups()[1].querySelector("summary + *")).toBeNull();
    await userEvent.click(summaryOf(groups()[1]));
    expect(groups()[1].open).toBe(true);
    expect(within(groups()[1]).getAllByRole("row")).toHaveLength(2);
  });

  it("ranks a band's rows from where the band starts in the whole list", async () => {
    render([row("A", 6), row("B", 5.5), row("C", 4)]);
    await userEvent.click(summaryOf(groups()[1]));
    const second = groups()[1];
    const rank = within(second).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell")[0].textContent);
    expect(rank).toEqual(["3"]);
  });

  it("shows each route's observation count with the statistics hidden", () => {
    render([row("A", 6, 40)]);
    const heavy = groups()[0];
    expect(within(heavy).getByRole("columnheader", { name: "Observations" })).toBeInTheDocument();
    expect(within(heavy).queryByRole("columnheader", { name: /Median/ })).toBeNull();
    expect(within(heavy).getByText("40")).toBeInTheDocument();
    expect(within(heavy).getByText("few data")).toHaveClass("caveat-badge");
  });

  it("tells apart two routes that share a name by their route IDs", () => {
    const loop = { route_short_name: "横内環状線", route_long_name: null, origin_name: "青森駅", is_loop: true, trip_headsigns: [] };
    render(
      [row("18142", 6.2), row("18143", 5.4)],
      [
        { route_id: "a", route_code: "18142", ...loop },
        { route_id: "b", route_code: "18143", ...loop },
      ],
    );
    const ends = [...groups()[0].querySelectorAll(".route-label__ends")].map((el) => el.textContent);
    expect(ends).toEqual(["Loop from 青森駅 · (ID 18142)", "Loop from 青森駅 · (ID 18143)"]);
    expect(summaryOf(groups()[0])).toHaveTextContent("(ID 18142)");
  });

  it("draws nothing for no rows", () => {
    render([]);
    expect(groups()).toEqual([]);
  });
});
