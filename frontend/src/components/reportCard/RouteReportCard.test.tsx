import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import * as client from "../../api/client";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../test/renderWithProviders";
import type { RouteCard, RouteReportCardResponse } from "./reportCardApi";
import { RouteReportCard, RouteReportCardView } from "./RouteReportCard";

const sub = (metric: RouteCard["subscores"][number]["metric"], value: number | null, letter: RouteCard["grade"], graded: boolean) => ({
  metric,
  value,
  // Excess wait and bunching carry no interval.
  ci_low: value == null || metric === "ewt_min" || metric === "bunching_pct" ? null : value - 1,
  ci_high: value == null || metric === "ewt_min" || metric === "bunching_pct" ? null : value + 1,
  letter,
  graded,
  missing: value == null ? "not_measured" : null,
});

const card: RouteCard = {
  route_code: "50",
  month: "2026-09",
  frequency: "high",
  grade: "B",
  not_graded: null,
  observations: 2000,
  floor: 100,
  trips_observed: 1000,
  planned_trips: 1000,
  coverage_pct: 100,
  on_time_ci_low: 93,
  on_time_ci_high: 96,
  missing: [],
  subscores: [
    sub("on_time_pct", 95, "A", false),
    sub("early_pct", 0.5, "A", false),
    sub("ewt_min", 0.4, "A", true),
    sub("bunching_pct", 9, "B", true),
    sub("service_delivered_pct", 93, "D", true),
  ],
  raise_to: [{ metric: "bunching_pct", value: 9, target: 5 }],
};

function response(over: Partial<RouteReportCardResponse> = {}): RouteReportCardResponse {
  return {
    month: "2026-09",
    latest_month: "2026-10",
    card,
    history: [
      { month: "2026-07", grade: null, not_graded: "no_data" },
      { month: "2026-08", grade: "C", not_graded: null },
      { month: "2026-09", grade: "B", not_graded: null },
    ],
    rules: {
      ewt_min_edges: [0.5, 1, 1.5, 2],
      bunching_pct_edges: [5, 10, 15, 20],
      on_time_pct_edges: [90, 80, 70, 60],
      early_pct_edges: [1, 2, 5, 10],
      truancy_cap_pct: 95,
      truancy_fail_pct: 90,
      min_observations: 100,
    },
    definition: {
      preset: "standard_m1_p5",
      early_tolerance_sec: 60,
      late_tolerance_sec: 300,
      early_departure_sec: 60,
      exclusion_threshold_sec: 7200,
      measurement_point: "all_stops_all_observations",
      dedup_rule: "latest_observation_per_stop_event",
      method_version: "2026.11.20",
      source: "aggregates",
      built_at: null,
      value_basis: "feed_prediction",
    } as never,
    issued: null,
    ...over,
  };
}

function render(data: RouteReportCardResponse | undefined, onMonth = vi.fn()) {
  renderWithProviders(<RouteReportCardView data={data} error={null} onRetry={() => {}} month="" onMonth={onMonth} />);
  return onMonth;
}

describe("RouteReportCardView", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows the grade, what would raise it, and each figure with its interval", () => {
    render(response());
    const region = screen.getByRole("region", { name: "Report card" });
    expect(within(region).getAllByText("B")[0]).toHaveClass("report-grade--large");
    expect(screen.getByText(/For the next grade:/)).toHaveTextContent("Bunching 9.0% → 5.0%");
    const bunching = screen.getByRole("row", { name: /Bunching/ });
    expect(bunching).toHaveTextContent("9.0%");
    expect(bunching).toHaveTextContent("none");
    expect(screen.getByRole("row", { name: /On-time rate/ })).toHaveTextContent("94.0–96.0");
    expect(screen.getByRole("row", { name: /Excess wait/ })).toHaveTextContent("none");
    expect(screen.getByRole("row", { name: /Service delivered/ })).toHaveTextContent("D at best");
    expect(screen.getByRole("row", { name: /On-time rate/ })).toHaveTextContent("(shown, not graded)");
    expect(screen.getAllByText(/2026.11.20/).length).toBeGreaterThan(0);
  });

  it("shows the last three months, a month with no grade as N/A", () => {
    render(response());
    const trend = screen.getByLabelText("Last three months");
    expect(within(trend).getAllByRole("listitem")).toHaveLength(3);
    expect(within(trend).getByText("N/A")).toBeInTheDocument();
  });

  it("never shows a grade for a route the gate failed, only why", () => {
    const gated: RouteCard = {
      ...card,
      grade: null,
      not_graded: "coverage_low",
      coverage_pct: 41,
      raise_to: [],
      subscores: card.subscores.map((s) => ({ ...s, letter: null })),
    };
    render(response({ card: gated }));
    expect(screen.getByText("N/A: observation coverage 41.0%")).toBeInTheDocument();
    // No letter beside any figure: the gate stops them all.
    const rows = screen.getAllByRole("row").slice(1);
    for (const row of rows) expect(row.lastElementChild).toBeEmptyDOMElement();
    expect(screen.queryByText("D at best")).not.toBeInTheDocument();
    expect(screen.queryByText(/For the next grade:/)).not.toBeInTheDocument();
  });

  it("says a month not issued is computed from the current aggregates", () => {
    render(response());
    expect(screen.getByText("Not issued: computed from the current aggregates.")).toBeInTheDocument();
  });

  it("says when an issued month was issued and how many of its days came mostly from the live path", () => {
    const issued = { issue_id: 4, issued_at: "2026-10-02T16:30:00+00:00", method_version: "2026.11.20", live_sourced_days: 3, note: null };
    render(response({ issued }));
    expect(screen.getByText(/Issued 2026-10-03 \(method 2026.11.20\)\./)).toHaveTextContent(
      "When issued, 3 days of the month had most of their observations from the live path rather than the archive.",
    );
    expect(screen.queryByText(/Not issued/)).not.toBeInTheDocument();
  });

  it("leaves out the live-data note when every day came from the archive", () => {
    render(response({ issued: { issue_id: 4, issued_at: "2026-10-03T00:00:00+09:00", method_version: "v", live_sourced_days: 0, note: null } }));
    expect(screen.getByText(/Issued 2026-10-03/)).not.toHaveTextContent(/live path/);
  });

  it("says when the route has no card that month", () => {
    render(response({ card: null }));
    expect(screen.getByText(/neither observed nor planned/)).toBeInTheDocument();
  });

  it("picks another closed month", async () => {
    const onMonth = render(response());
    await userEvent.selectOptions(screen.getByRole("combobox"), "2026-08");
    expect(onMonth).toHaveBeenCalledWith("2026-08");
  });

  it("prints the card alone, and lets the page print whole again afterwards", async () => {
    const print = vi.spyOn(window, "print").mockImplementation(() => {});
    render(response());
    await userEvent.click(screen.getByRole("button", { name: "Print card" }));
    expect(print).toHaveBeenCalled();
    expect(document.documentElement.dataset.printScope).toBe("report-card");
    window.dispatchEvent(new Event("afterprint"));
    expect(document.documentElement.dataset.printScope).toBeUndefined();
  });

  it("keeps the month the reader picked in the picker while that month loads", () => {
    renderWithProviders(<RouteReportCardView data={response()} error={null} onRetry={() => {}} month="2026-08" onMonth={vi.fn()} />);
    expect(screen.getByRole("combobox")).toHaveValue("2026-08");
  });

  it("names an issue that no longer reads instead of offering a retry", () => {
    const body = JSON.stringify({ detail: { code: "issue_unreadable", issue_id: 7 } });
    renderWithProviders(<RouteReportCardView data={undefined} error={new client.ApiError(422, body)} onRetry={() => {}} month="" onMonth={vi.fn()} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Issue #7's stored cards no longer read");
    expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  });

  it("offers a retry for any other failure", async () => {
    const onRetry = vi.fn();
    renderWithProviders(<RouteReportCardView data={undefined} error={new client.ApiError(500, "boom")} onRetry={onRetry} month="" onMonth={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalled();
  });
});

describe("RouteReportCard", () => {
  afterEach(() => vi.restoreAllMocks());

  it("never shows one route's grade under another's while the other loads", async () => {
    const get = vi.spyOn(client, "apiGet").mockImplementation((path: string) =>
      path.includes("/routes/A/") ? Promise.resolve(response({ card: { ...card, route_code: "A" } })) : new Promise(() => {}),
    );
    const { rerender } = renderWithProviders(
      <MemoryRouter>
        <RouteReportCard agencyId={9} route="A" />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/For the next grade:/)).toBeInTheDocument();
    rerender(
      <MemoryRouter>
        <RouteReportCard agencyId={9} route="B" />
      </MemoryRouter>,
    );
    await waitFor(() => expect(get).toHaveBeenCalledWith(expect.stringContaining("/routes/B/"), expect.anything()));
    expect(screen.queryByText(/For the next grade:/)).not.toBeInTheDocument();
    expect(screen.queryByRole("row", { name: /Bunching/ })).not.toBeInTheDocument();
  });
});
