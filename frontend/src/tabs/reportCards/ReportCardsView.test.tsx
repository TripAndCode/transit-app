import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import * as client from "../../api/client";
import * as adminHook from "../../api/useIsAdmin";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import * as api from "../../components/reportCard/reportCardApi";
import type { ReportCardIssue, RouteCard } from "../../components/reportCard/reportCardApi";
import { ReportCardsView } from "./ReportCardsView";

const base: RouteCard = {
  route_code: "50",
  month: "2026-09",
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
  subscores: [
    { metric: "on_time_pct", value: 85, ci_low: 83, ci_high: 87, letter: "B", graded: true, missing: null },
    { metric: "ewt_min", value: null, ci_low: null, ci_high: null, letter: null, graded: false, missing: "not_measured" },
  ],
  raise_to: [],
};

const ISSUED: ReportCardIssue = { issue_id: 7, issued_at: "2026-10-05T01:00:00+00:00", method_version: "2026.11.20", live_sourced_days: 0, note: null };

function open(cards: RouteCard[], isPlaceholderData = false, issued: ReportCardIssue | null = null, isAdmin = false) {
  vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(isAdmin);
  vi.spyOn(api, "useReportCards").mockReturnValue({
    data: { month: "2026-09", latest_month: "2026-10", cards, rules: {} as never, definition: { value_basis: "feed_prediction" } as never, issued },
    error: null,
    isPlaceholderData,
    refetch: vi.fn(),
  } as never);
  const router = createMemoryRouter([{ path: "agencies/:agencyId/routes", element: <ReportCardsView /> }], {
    initialEntries: ["/agencies/9/routes?by=report_cards"],
  });
  renderWithProviders(<RouterProvider router={router} />);
}

describe("ReportCardsView", () => {
  afterEach(() => vi.restoreAllMocks());

  it("lists each route's grade or why it has none, linking to its card", async () => {
    open([base, { ...base, route_code: "51", grade: null, not_graded: "coverage_low", coverage_pct: 41 }]);
    expect(await screen.findByText("N/A: observation coverage 41.0%")).toBeInTheDocument();
    const link = screen.getAllByRole("link").find((a) => a.getAttribute("href")?.includes("/routes/50"));
    expect(link?.getAttribute("href")).toContain("card_month=2026-09");
    const [graded, gated] = screen.getAllByRole("row").slice(1);
    expect(graded).toHaveTextContent("85.0%");
    expect(graded).toHaveTextContent("C");
    expect(gated).toHaveTextContent("N/A");
    expect(screen.getByRole("link", { name: /CSV/ }).getAttribute("href")).toContain("report-cards?month=2026-09&format=csv");
  });

  it("says when no route has a card that month", async () => {
    open([]);
    expect(await screen.findByText(/No route was observed or planned/)).toBeInTheDocument();
  });

  it("dims the last month's rows while the picked month loads", async () => {
    open([base], true);
    expect(await screen.findByRole("table")).toHaveClass("report-card__stale");
  });

  it("says whether the month is issued, and offers no controls to a reader who is not an admin", async () => {
    open([base]);
    expect(await screen.findByText("Not issued: computed from the current aggregates.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Issue this month's cards" })).not.toBeInTheDocument();
  });

  it("lets an admin issue the month with a note once they confirm it", async () => {
    const post = vi.spyOn(client, "apiPost").mockResolvedValue({} as never);
    open([base], false, null, true);
    await userEvent.click(await screen.findByRole("button", { name: "Issue this month's cards" }));
    expect(screen.getByText(/stores the cards for September 2026/)).toBeInTheDocument();
    await userEvent.type(screen.getByRole("textbox", { name: "Note (optional)" }), "  for the council  ");
    await userEvent.click(screen.getByRole("button", { name: "Issue" }));
    expect(post).toHaveBeenCalledWith("/api/admin/agencies/9/report-card-issues", { month: "2026-09", note: "for the council" });
    await waitFor(() => expect(screen.getByRole("button", { name: "Issue this month's cards" })).toBeInTheDocument());
  });

  it("sends no note when the admin leaves it blank, and cancelling sends nothing", async () => {
    const post = vi.spyOn(client, "apiPost").mockResolvedValue({} as never);
    open([base], false, null, true);
    await userEvent.click(await screen.findByRole("button", { name: "Issue this month's cards" }));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(post).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Issue this month's cards" }));
    await userEvent.click(screen.getByRole("button", { name: "Issue" }));
    expect(post).toHaveBeenCalledWith("/api/admin/agencies/9/report-card-issues", { month: "2026-09", note: null });
  });

  it("names a month's issue that no longer reads instead of offering a retry", async () => {
    vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(true);
    const body = JSON.stringify({ detail: { code: "issue_unreadable", issue_id: 7 } });
    vi.spyOn(api, "useReportCards").mockReturnValue({
      data: undefined,
      error: new client.ApiError(422, body),
      isPlaceholderData: false,
      refetch: vi.fn(),
    } as never);
    const router = createMemoryRouter([{ path: "agencies/:agencyId/routes", element: <ReportCardsView /> }], {
      initialEntries: ["/agencies/9/routes?by=report_cards"],
    });
    renderWithProviders(<RouterProvider router={router} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Issue #7's stored cards no longer read");
    expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  });

  it("says why the server refused the issue", async () => {
    const body = JSON.stringify({ detail: { code: "aggregates_behind", built_through: "2026-09-28", month_end: "2026-09-30" } });
    vi.spyOn(client, "apiPost").mockRejectedValue(new client.ApiError(409, body));
    open([base], false, null, true);
    await userEvent.click(await screen.findByRole("button", { name: "Issue this month's cards" }));
    await userEvent.click(screen.getByRole("button", { name: "Issue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The aggregates reach only 2026-09-28.");
  });

  it("falls back to a plain failure for a refusal it does not know", async () => {
    vi.spyOn(client, "apiPost").mockRejectedValue(new client.ApiError(500, "boom"));
    open([base], false, null, true);
    await userEvent.click(await screen.findByRole("button", { name: "Issue this month's cards" }));
    await userEvent.click(screen.getByRole("button", { name: "Issue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not save. Try again.");
  });

  it("lets an admin withdraw an issued month only with a reason", async () => {
    const post = vi.spyOn(client, "apiPost").mockResolvedValue({} as never);
    open([base], false, ISSUED, true);
    expect(await screen.findByText(/Issued 2026-10-05 \(method 2026.11.20\)/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Issue this month's cards" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Withdraw" }));
    const submit = screen.getByRole("button", { name: "Withdraw the issue" });
    expect(submit).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox", { name: "Reason (required)" }), "   ");
    expect(submit).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox", { name: "Reason (required)" }), "timetable rebuilt ");
    expect(submit).toBeEnabled();
    await userEvent.click(submit);
    expect(post).toHaveBeenCalledWith("/api/admin/agencies/9/report-card-issues/7/withdraw", { reason: "timetable rebuilt" });
  });

  it("offers no controls while the picked month loads", async () => {
    open([base], true, null, true);
    expect(await screen.findByText("Not issued: computed from the current aggregates.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Issue this month's cards" })).not.toBeInTheDocument();
  });
});

function AgencyCards({ agencyId }: { agencyId: number }) {
  const { data } = api.useReportCards(agencyId, null);
  return <p>{data ? `cards:${data.cards.map((c) => c.route_code).join(",")}` : "loading"}</p>;
}

describe("useReportCards", () => {
  afterEach(() => vi.restoreAllMocks());

  it("never shows one agency's cards while another agency's load", async () => {
    vi.spyOn(client, "apiGet").mockImplementation((path: string) =>
      path.startsWith("/api/1/")
        ? Promise.resolve({ month: "2026-09", latest_month: "2026-10", cards: [base] } as never)
        : new Promise(() => {}),
    );
    const { rerender } = renderWithProviders(<AgencyCards agencyId={1} />);
    expect(await screen.findByText("cards:50")).toBeInTheDocument();
    rerender(<AgencyCards agencyId={2} />);
    await waitFor(() => expect(screen.getByText("loading")).toBeInTheDocument());
  });
});
