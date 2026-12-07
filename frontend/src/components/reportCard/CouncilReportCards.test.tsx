import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, screen, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import * as client from "../../api/client";
import * as adminHook from "../../api/useIsAdmin";
import { renderWithProviders } from "../../test/renderWithProviders";
import { CouncilReportCards } from "./CouncilReportCards";
import type { CouncilReportCardsResponse, RouteCard } from "./reportCardApi";

const CARD: RouteCard = {
  route_code: "50",
  month: "2026-06",
  frequency: "low",
  grade: "C",
  not_graded: null,
  observations: 2000,
  floor: 100,
  trips_observed: 1000,
  planned_trips: 1000,
  coverage_pct: 100,
  on_time_ci_low: 83,
  on_time_ci_high: 87,
  missing: [],
  subscores: [],
  raise_to: [],
};

const ISSUED: CouncilReportCardsResponse = {
  state: "issued",
  month: "2026-06",
  issued: { issue_id: 7, issued_at: "2026-07-05T01:00:00+00:00", method_version: "2026.11.20", live_sourced_days: 0, note: null },
  cards: [CARD, { ...CARD, route_code: "51", grade: null, not_graded: "coverage_low", coverage_pct: 41 }],
  definition: { value_basis: "feed_prediction", exclusion_threshold_sec: 7200 } as never,
  rules: {} as never,
};

const COUNCIL_PATH = "/api/9/report-cards/council?from=2026-05-15&to=2026-06-10";

/** Answers the council read with *body* (or refuses it with *error*); every
 *  other read stays pending. */
function answer(body: CouncilReportCardsResponse | null, error?: Error) {
  return vi.spyOn(client, "apiGet").mockImplementation(((path: string) => {
    if (!path.includes("/report-cards/council")) return new Promise(() => {});
    return error ? Promise.reject(error) : Promise.resolve(body);
  }) as never);
}

function show({ admin = true, routes = [] as string[] } = {}) {
  vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(admin);
  const router = createMemoryRouter(
    [
      {
        path: "/agencies/:agencyId/analysis/:lens",
        element: <CouncilReportCards period={{ agencyId: 9, from: "2026-05-15", to: "2026-06-10", routes }} />,
      },
    ],
    { initialEntries: ["/agencies/9/analysis/reports?report=council_summary&from=2026-05-15&to=2026-06-10"] },
  );
  return renderWithProviders(<RouterProvider router={router} />);
}

const councilReads = (get: ReturnType<typeof answer>) => get.mock.calls.filter(([path]) => String(path).includes("/report-cards/council"));

describe("CouncilReportCards", () => {
  afterEach(() => vi.restoreAllMocks());

  it("lists an admin each route's grade for the issued month the period reaches, with its basis", async () => {
    const get = answer(ISSUED);
    show();
    const section = await screen.findByRole("region", { name: "Route grades, June 2026" });
    expect(get).toHaveBeenCalledWith(COUNCIL_PATH, expect.anything());
    expect(section).toHaveTextContent("Shown to admins only until the grades are published.");
    expect(section).toHaveTextContent("Grades are for the calendar month June 2026 as issued, not for the report's period.");
    expect(section).toHaveTextContent("Issued 2026-07-05");
    const [graded, gated] = within(section).getAllByRole("row").slice(1);
    expect(graded).toHaveTextContent("C");
    expect(gated).toHaveTextContent("N/A: observation coverage 41.0%");
    const link = within(graded).getByRole("link");
    expect(link.getAttribute("href")).toMatch(/^\/agencies\/9\/routes\/50\?/);
    expect(link.getAttribute("href")).toContain("card_month=2026-06");
    expect(link.getAttribute("href")).not.toContain("report=");
    // Only the route, its class and its grade: the figures stay on Routes.
    expect(within(section).getAllByRole("columnheader").map((th) => th.textContent)).toEqual(["Route", "Frequency", "Grade"]);
  });

  it("is hidden in print", async () => {
    answer(ISSUED);
    show();
    // styles/print.test.ts holds .print-hide to display: none in print.
    expect(await screen.findByRole("region", { name: "Route grades, June 2026" })).toHaveClass("print-hide");
  });

  it("lists only the routes the report is narrowed to, and says so", async () => {
    answer(ISSUED);
    show({ routes: ["51"] });
    const section = await screen.findByRole("region", { name: "Route grades, June 2026" });
    expect(section).toHaveTextContent("Lists only the routes the report is narrowed to.");
    const rows = within(section).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toHaveTextContent("51");
  });

  it("says when none of the routes the report is narrowed to has a card", async () => {
    answer(ISSUED);
    show({ routes: ["99"] });
    expect(await screen.findByText("None of the routes the report is narrowed to has a card in June 2026.")).toBeInTheDocument();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("names the month that is not issued yet and opens it on Routes' report cards", async () => {
    answer({ state: "not_issued", month: "2026-06", issued: null, cards: [], definition: null, rules: null });
    show();
    expect(await screen.findByText("June 2026 is not issued yet. The table appears here once that month's cards are issued.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Route grades" })).toBeInTheDocument();
    const href = screen.getByRole("link", { name: "Open June 2026 in Routes → Report cards" }).getAttribute("href") ?? "";
    const [path, query] = href.split("?");
    expect(path).toBe("/agencies/9/routes");
    const params = new URLSearchParams(query);
    expect(params.get("by")).toBe("report_cards");
    expect(params.get("card_month")).toBe("2026-06");
    expect(params.get("from")).toBe("2026-05-15");
    expect(params.has("report")).toBe(false);
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("says when the period reaches no closed month", async () => {
    answer({ state: "no_closed_month", month: null, issued: null, cards: [], definition: null, rules: null });
    show();
    expect(await screen.findByText("The report's period reaches no closed month yet, so there are no grades to show.")).toBeInTheDocument();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("names an issue that no longer reads instead of offering a retry", async () => {
    answer(null, new client.ApiError(422, JSON.stringify({ detail: { code: "issue_unreadable", issue_id: 7 } })));
    show();
    expect(await screen.findByText(/Issue #7's stored cards no longer read/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /retry/i })).toBeNull();
  });

  it("shows a reader who is not an admin nothing, and asks the server nothing", async () => {
    const get = answer(ISSUED);
    // An admin's view loads the table first, so only the admin check stands
    // between the next reader and the read.
    show();
    await screen.findByRole("region", { name: "Route grades, June 2026" });
    cleanup();
    get.mockClear();
    const { container } = show({ admin: false });
    await act(async () => {
      await Promise.resolve();
    });
    expect(container).toBeEmptyDOMElement();
    expect(councilReads(get)).toEqual([]);
  });
});
