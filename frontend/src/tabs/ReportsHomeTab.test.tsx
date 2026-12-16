import { describe, it, expect, vi, afterEach } from "vitest";
import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { renderWithProviders } from "../test/renderWithProviders";
import * as hooks from "../api/hooks";
import * as csv from "../components/analysis/csv";
import { ReportsHomeTab } from "./ReportsHomeTab";
import type { Agency, DefinitionMeta, OverviewSummary, RankingRow, ReportResponse, TrendDay } from "../api/types";
import { resetShowStatisticsForTests } from "../api/statisticsPref";
import { ReportsActionsHost } from "../test/ReportsActionsHost";

// The statistics setting is per browser; each test starts from its default.
afterEach(() => {
  localStorage.removeItem("transit.showStatistics");
  resetShowStatisticsForTests();
});

const DEFINITION: DefinitionMeta = {
  preset: null,
  early_tolerance_sec: null,
  late_tolerance_sec: null,
  early_departure_sec: null,
  exclusion_threshold_sec: 7200,
  measurement_point: "all_stops_all_observations",
  dedup_rule: "latest_observation_per_stop_event",
  method_version: "2026.11.0", source: "aggregates",
  built_at: null,
  value_basis: "feed_prediction",
  timetable_versions: null,
  source_mix: null,
};

function agencies(): Agency[] {
  return [{ agency_id: 1, agency_name: "Hiroden", feed_url: "x", static_url: null, latest_data_date: "2026-04-07", capability_tier: "full" }];
}

function trendResponse(days: TrendDay[] = []): ReportResponse {
  return { report_type: "trend", rendered_at: "2026-06-01T00:00:00Z", text: "", rows: [{ days, hourly: [], dow_band: { grid: [], worst: null } }], definition: DEFINITION };
}

function rankingResponse(rows: RankingRow[] = []): ReportResponse {
  return { report_type: "ranking", rendered_at: "2026-06-01T00:00:00Z", text: "", rows, definition: DEFINITION };
}

type TableRow = [string, number, number, number, number, number, number, boolean, number];

/** One route_table row: code, mean delay, on-time %, over-5-min %, its count, observations. */
function tableRow(code: string, avg: number, onTime: number, late5Pct: number, late5: number, samples: number): TableRow {
  return [code, avg, onTime, late5Pct, late5, samples, 0, false, 1];
}

function tableResponse(rows: TableRow[] = [], extra: object = {}): ReportResponse {
  return { report_type: "route_table", rendered_at: "2026-06-01T00:00:00Z", text: "", rows, definition: DEFINITION, rows_total: rows.length, reliable_min_samples: 20, ...extra } as ReportResponse;
}

function overviewData(headline: Partial<OverviewSummary["headline"]> = {}): OverviewSummary {
  return {
    headline: { avg_min: 2.4, baseline_avg_min: null, delta_min: null, delta_pct: null, samples: 12345, window_from: "2026-06-01", window_to: "2026-06-07", ...headline },
  } as OverviewSummary;
}

function mockReports(trend: ReportResponse, ranking: ReportResponse, table: ReportResponse = tableResponse(), overview: OverviewSummary | undefined = overviewData()) {
  vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: agencies(), isLoading: false } as never);
  vi.spyOn(hooks, "useRoutes").mockReturnValue({ data: [], isLoading: false } as never);
  vi.spyOn(hooks, "useOverviewSummary").mockReturnValue({ data: overview, isPending: false, error: null } as never);
  vi.spyOn(hooks, "useReport").mockImplementation((_id, reportType) => {
    const data = reportType === "trend" ? trend : reportType === "route_table" ? table : ranking;
    return { data, isPending: false, error: null, isFetching: false, refetch: vi.fn() } as never;
  });
}

function renderTab(path = "/agencies/1/reports") {
  renderWithProviders(
    <MemoryRouter initialEntries={[path]}>
      <ReportsActionsHost>
        <Routes>
          <Route path="/agencies/:agencyId/reports" element={<ReportsHomeTab />} />
          <Route path="/agencies/:agencyId/routes" element={<p>routes-page</p>} />
        </Routes>
      </ReportsActionsHost>
    </MemoryRouter>,
  );
}

const hero = () => within(screen.getByRole("region", { name: "Mean delay over the period, and day by day" }));
const figure = (label: string) => hero().getByText(label, { selector: "dt" }).nextElementSibling;

describe("ReportsHomeTab", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("greys the scope conditions the trend did not use", () => {
    mockReports(
      { ...trendResponse(), scope_applied: { from: true, to: true, time_band: false, hour: false } } as ReportResponse,
      rankingResponse(),
    );
    renderTab("/agencies/1/reports?time_band=morning");
    const bar = within(screen.getByRole("region", { name: "What you're viewing" }));
    expect(bar.getByRole("button", { name: "Time Morning (05–09) Not used on this screen" })).toHaveClass("scope-bar__control--unused");
    expect(bar.getByRole("button", { name: /^Period/ })).toBeInTheDocument();
  });

  it("says under its figures whose they are and over which period, written the way the rest of the page writes dates", () => {
    mockReports(trendResponse(), rankingResponse(), tableResponse([tableRow("101", 3, 80, 10, 10, 100)]));
    renderTab("/agencies/1/reports?from=2026-08-12&to=2026-09-10");
    const basis = hero().getByText(/^Hiroden, Aug 12 – Sep 10, 2026\. /);
    expect(basis).toHaveTextContent("Hiroden, Aug 12 – Sep 10, 2026. Mean delay and observations count every route;");
    expect(basis).not.toHaveTextContent("2026-08-12");
    // The agency and period are said once, in that line, not again above the figures.
    expect(screen.queryByRole("heading", { level: 2, name: /Hiroden/ })).toBeNull();
  });

  it("has one disclosure for how the figures are made, not a second one for the filters", () => {
    mockReports(trendResponse(), rankingResponse());
    renderTab();
    expect(screen.queryByText("View filters and definitions")).toBeNull();
    expect(screen.getAllByTestId("definition-meta")).toHaveLength(1);
  });

  it("says when the data covers less than the selected period, from the days that have data", () => {
    mockReports(
      trendResponse([
        { date: "2026-10-24", avg_min: 2, samples: 10, top_offenders: [] },
        { date: "2026-11-14", avg_min: 3, samples: 10, top_offenders: [] },
      ]),
      rankingResponse(),
    );
    renderTab("/agencies/1/reports?from=2026-10-16&to=2026-11-14");
    expect(hero().getByText(/^Hiroden, Oct 16 – Nov 14, 2026\. Observed on 2 days, Oct 24 – Nov 14\. /)).toBeInTheDocument();
  });

  it.each(["dow=mon,tue,wed,thu,fri", "service=平日"])("says nothing of coverage under %s, which leaves out whole days itself", (filter) => {
    mockReports(
      trendResponse([
        { date: "2026-10-19", avg_min: 2, samples: 10, top_offenders: [] },
        { date: "2026-11-13", avg_min: 3, samples: 10, top_offenders: [] },
      ]),
      rankingResponse(),
    );
    renderTab(`/agencies/1/reports?from=2026-10-16&to=2026-11-14&${filter}`);
    expect(hero().getByText(/ Observed on 2 days\. /)).toBeInTheDocument();
  });

  it("says nothing of coverage when the data fills the selected period", () => {
    mockReports(
      trendResponse([
        { date: "2026-10-16", avg_min: 2, samples: 10, top_offenders: [] },
        { date: "2026-11-14", avg_min: 3, samples: 10, top_offenders: [] },
      ]),
      rankingResponse(),
    );
    renderTab("/agencies/1/reports?from=2026-10-16&to=2026-11-14");
    expect(hero().getByText(/ Observed on 2 days\. /)).toBeInTheDocument();
  });

  it("leaves the page heading to the Reports shell", () => {
    mockReports(trendResponse(), rankingResponse());
    renderTab();
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
  });

  it("lists one row per route, the whole row opening its page with no per-row button", () => {
    mockReports(
      trendResponse(),
      rankingResponse(),
      tableResponse([tableRow("101", 2, 90, 5, 6, 12345), tableRow("102", 1, 95, 2, 8, 400)]),
    );
    renderTab("/agencies/1/reports?service=平日");
    expect(screen.queryByRole("link", { name: "Open analysis →" })).toBeNull();
    const rows = document.querySelectorAll("tr.report-row--link");
    expect(rows).toHaveLength(2);
    expect(within(rows[0] as HTMLElement).getByRole("link", { name: /Unnamed route ID 101/ })).toHaveAttribute("href", expect.stringMatching(/^\/agencies\/1\/routes\/101/));
    expect(screen.queryByRole("columnheader", { name: "Service" })).toBeNull();
    // The observation count is a statistic, shown on request.
    expect(screen.queryByRole("cell", { name: "12,345" })).toBeNull();
    fireEvent.click(screen.getByRole("checkbox", { name: "Show statistics" }));
    expect(screen.getByRole("cell", { name: "12,345" })).toBeInTheDocument();
  });

  it("leads with the mean delay, the shares pooled over the listed routes and the observations beside it, their basis in the same block", () => {
    mockReports(
      trendResponse(),
      rankingResponse(),
      tableResponse([tableRow("101", 3, 80, 10, 10, 100), tableRow("102", 1, 90, 5, 15, 300)]),
    );
    renderTab();
    const lead = hero().getByRole("heading", { level: 2, name: "Mean delay" });
    expect(lead.nextElementSibling).toHaveTextContent("2.4 min");
    expect(figure("On time")).toHaveTextContent("87.5%");
    expect(figure("Over 5 min late")).toHaveTextContent("6.3%");
    expect(figure("Observations")).toHaveTextContent("12,345");
    expect(hero().getByText(/the 2 routes observed 20 or more times/)).toBeInTheDocument();
  });

  it("keeps the mean and observations when no route reaches the floor, and says why the shares are missing", () => {
    mockReports(trendResponse(), rankingResponse(), tableResponse([]));
    renderTab();
    expect(hero().getByRole("heading", { level: 2, name: "Mean delay" }).nextElementSibling).toHaveTextContent("2.4 min");
    expect(figure("Observations")).toHaveTextContent("12,345");
    expect(figure("On time")).toHaveTextContent("—");
    expect(figure("Over 5 min late")).toHaveTextContent("—");
    expect(hero().getByText(/no route was observed 20 or more times/)).toBeInTheDocument();
  });

  it("compares the mean delay with the past 90 days where the overview carries a reference", () => {
    const reference = { avg_min: 1.5, delta_min: 0.9, delta_pct: 60, samples: 9000, window_from: "2026-03-03", window_to: "2026-06-01", days: 90, days_selected: 90, days_collected: 90, min_days: 14, min_samples: 1000, reason: null };
    mockReports(trendResponse(), rankingResponse(), tableResponse([tableRow("101", 3, 80, 10, 10, 100)]), overviewData({ reference }));
    renderTab();
    expect(screen.getByText("Worse than the past 90 days")).toHaveClass("reference-chip--worse");
  });

  it("states no comparison when the reference is withheld", () => {
    const reference = { avg_min: null, delta_min: null, delta_pct: null, samples: 0, window_from: "2026-03-03", window_to: "2026-06-01", days: 90, days_selected: 90, days_collected: 0, min_days: 14, min_samples: 1000, reason: "no_data" };
    mockReports(trendResponse(), rankingResponse(), tableResponse([tableRow("101", 3, 80, 10, 10, 100)]), overviewData({ reference } as never));
    renderTab();
    expect(screen.queryByText(/the past 90 days/)).toBeNull();
  });

  it("shows how the figures are made as its own disclosure, not nested in another", () => {
    mockReports(trendResponse(), rankingResponse());
    renderTab();
    const block = screen.getByTestId("definition-meta");
    expect(block.tagName).toBe("DETAILS");
    expect(block.parentElement?.closest("details")).toBeNull();
  });

  it("shows the empty state for both trend and ranking sections when there are no rows", () => {
    mockReports(trendResponse([]), rankingResponse([]), tableResponse([]), overviewData({ avg_min: null, samples: 0 }));
    renderTab();
    expect(screen.getAllByText("No observations match these filters")).toHaveLength(2);
    expect(screen.queryByText("Mean delay")).toBeNull();
    // No table, so nothing for the statistics toggle to change.
    expect(screen.queryByRole("checkbox", { name: "Show statistics" })).toBeNull();
  });

  it("shows the saved-analyses view and its local-only note from the doc param", () => {
    mockReports(trendResponse(), rankingResponse());
    renderTab("/agencies/1/reports?doc=saved");
    expect(
      screen.getByText("Filters saved in this browser. Opening them queries the latest available data."),
    ).toBeInTheDocument();
  });

  it("tells saved analyses apart from saved views, both browser-local", () => {
    mockReports(trendResponse(), rankingResponse());
    renderTab("/agencies/1/reports?doc=saved");
    const note = screen.getByText(
      "These are analyses saved earlier in this browser. New ones are no longer added here: to keep filters, " +
        "use “Saved views ▾” at the top of a screen, which saves them in this browser too.",
    );
    expect(note.textContent).toContain("Saved views\u00a0▾");
  });

  it("asks for the API's longest ranking list, not its default first page", () => {
    mockReports(trendResponse(), rankingResponse());
    renderTab();
    const rankingCall = vi.mocked(hooks.useReport).mock.calls.find((call) => call[1] === "ranking");
    expect(rankingCall?.[3]).toEqual({ limit: hooks.REPORT_ROWS_MAX });
  });

  it("says how many routes it shows, and keeps the API's coverage in the CSV, when the ranking is longer still", async () => {
    const download = vi.spyOn(csv, "downloadCsv").mockImplementation(() => {});
    const ranking = { ...rankingResponse([["101", "平日", 2, 1, 3, 400] as unknown as RankingRow]), rows_total: 600 };
    mockReports(trendResponse(), ranking, tableResponse([tableRow("101", 2, 90, 5, 6, 400)], { rows_total: 600 }));
    renderTab();
    expect(screen.getByText("Showing the 1 slowest of 600 routes.")).toBeInTheDocument();
    await userEvent.click(within(screen.getByTestId("reports-actions")).getByRole("button", { name: "Export" }));
    await userEvent.click(screen.getByRole("menuitem", { name: "CSV (.csv)" }));
    expect(download).toHaveBeenCalledOnce();
    expect(download.mock.calls[0][1]).toContainEqual(["rows_shown", "1", "rows_total", "600"]);
  });

  it("says nothing about coverage when every route is listed", () => {
    const ranking = { ...rankingResponse([["101", "平日", 2, 1, 3, 400] as unknown as RankingRow]), rows_total: 1 };
    mockReports(trendResponse(), ranking, tableResponse([tableRow("101", 2, 90, 5, 6, 400)]));
    renderTab();
    expect(screen.queryByText(/^Showing /)).toBeNull();
  });

  it("prints a short list: the ten slowest routes, with every route a link away on the Routes table", () => {
    const rows = Array.from({ length: 15 }, (_, i) => tableRow(String(100 + i), 15 - i, 90, 5, 6, 400));
    mockReports(trendResponse(), rankingResponse(), tableResponse(rows));
    renderTab();
    expect(document.querySelectorAll("tr.report-row--link")).toHaveLength(10);
    expect(screen.getByText("Showing the 10 slowest of 15 routes.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Every route on the Routes table" })).toHaveAttribute(
      "href",
      expect.stringMatching(/^\/agencies\/1\/routes/),
    );
  });

  it("links its list to the Routes table over the same period and filters, sorted as the list is", () => {
    mockReports(trendResponse(), rankingResponse(), tableResponse([tableRow("101", 2, 90, 5, 6, 400)]));
    renderTab("/agencies/1/reports?from=2026-06-01&to=2026-06-07&dow=weekday&routes=101");
    // One route in scope still opens the table, not that route's page.
    expect(screen.getByRole("link", { name: "Every route on the Routes table" })).toHaveAttribute(
      "href",
      "/agencies/1/routes?from=2026-06-01&to=2026-06-07&dow=weekday&routes=101&sort=avg",
    );
  });

  it("links its chart to Time's trend over the same period and filters", () => {
    mockReports(
      trendResponse([{ date: "2026-06-03", avg_min: 2, samples: 10, top_offenders: [] }]),
      rankingResponse([["101", null, 2, 1, 3, 400] as unknown as RankingRow]),
    );
    renderTab("/agencies/1/reports?from=2026-06-01&to=2026-06-07&dow=weekday&routes=101");
    expect(screen.getByRole("link", { name: "The trend by day and hour on Time" })).toHaveAttribute(
      "href",
      "/agencies/1/time?from=2026-06-01&to=2026-06-07&dow=weekday&routes=101&report=trend",
    );
  });

  it("keeps the page's exports in its one Export menu, beside the Reports title", () => {
    mockReports(trendResponse([{ date: "2026-10-23", avg_min: 5, samples: 10, top_offenders: [] }]), rankingResponse([["101", null, 2, 1, 3, 400] as unknown as RankingRow]));
    renderTab();
    expect(screen.queryByRole("button", { name: "Download CSV" })).toBeNull();
    expect(screen.getAllByRole("button", { name: "Export" })).toHaveLength(1);
    expect(within(screen.getByTestId("reports-actions")).getByRole("button", { name: "Export" })).toBeInTheDocument();
  });

  it("offers no Export for the saved analyses, which have no figures to export", () => {
    mockReports(trendResponse(), rankingResponse());
    renderTab("/agencies/1/reports?doc=saved");
    expect(screen.queryByRole("button", { name: "Export" })).toBeNull();
  });

  it("explains the day the mean rose furthest above its 7-day average, naming that day's slowest routes", () => {
    const day = (date: string, avg: number, smoothed: number, offenders: TrendDay["top_offenders"] = []): TrendDay => ({
      date,
      avg_min: avg,
      avg_min_smoothed: smoothed,
      samples: 1000,
      top_offenders: offenders,
    });
    mockReports(
      trendResponse([
        day("2026-10-21", 2.9, 3.0),
        day("2026-10-22", 3.6, 3.0),
        day("2026-10-23", 5.02, 3.23, [
          { route_code: "301", avg_min: 27.85, samples: 155 },
          { route_code: "302", avg_min: 25.74, samples: 532 },
        ]),
      ]),
      rankingResponse(),
    );
    renderTab("/agencies/1/reports?from=2026-10-01&to=2026-10-31&dow=weekday");
    expect(hero().getByRole("heading", { level: 3 })).toHaveTextContent(
      "On Fri, Oct 23, 2026, the mean of 5.0 min rose furthest above the 7-day average (3.2 min)",
    );
    const items = within(hero().getByRole("list", { name: "Slowest routes that day" })).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent(/^Unnamed route \(ID 301\)\s*27\.9 min$/);
    expect(items[1]).toHaveTextContent(/^Unnamed route \(ID 302\)\s*25\.7 min$/);
    // One way on to Time: that day, under the page's other filters.
    expect(screen.queryByRole("link", { name: "The trend by day and hour on Time" })).toBeNull();
    const onTime = new URL(hero().getByRole("link", { name: "See Oct 23 on Time" }).getAttribute("href")!, "http://x");
    expect(onTime.pathname).toBe("/agencies/1/time");
    expect(onTime.searchParams.get("from")).toBe("2026-10-23");
    expect(onTime.searchParams.get("to")).toBe("2026-10-23");
    expect(onTime.searchParams.get("dow")).toBe("weekday");
    expect(onTime.searchParams.get("report")).toBe("trend");
  });

  it("explains no day when none rose above its 7-day average", () => {
    mockReports(
      trendResponse([{ date: "2026-10-23", avg_min: 3, avg_min_smoothed: 3, samples: 10, top_offenders: [] }]),
      rankingResponse(),
    );
    renderTab();
    expect(screen.queryByText(/rose furthest above/)).toBeNull();
    expect(screen.queryByRole("list", { name: "Slowest routes that day" })).toBeNull();
    expect(hero().getByRole("link", { name: "The trend by day and hour on Time" })).toBeInTheDocument();
  });

  it("says the routes list leaves out routes observed too few times to trust", () => {
    mockReports(trendResponse(), rankingResponse(), tableResponse([tableRow("101", 2, 90, 5, 6, 400)], { reliable_min_samples: 100 }));
    renderTab();
    expect(screen.getByText("Routes observed fewer than 100 times in the period are left out.")).toBeInTheDocument();
  });

  it("opens a route row in its route's dossier, keeping the scope but not the routes filter", () => {
    mockReports(
      trendResponse([{ date: "2026-06-03", avg_min: 2, samples: 10, top_offenders: [] }]),
      rankingResponse(),
      tableResponse([tableRow("101", 2, 90, 5, 6, 4)]),
    );
    renderTab("/agencies/1/reports?from=2026-06-01&to=2026-06-07&service=平日");
    const open = new URL(screen.getByRole("link", { name: /Unnamed route ID 101/ }).getAttribute("href")!, "http://x");
    expect(open.pathname).toBe("/agencies/1/routes/101");
    expect(open.searchParams.has("routes")).toBe(false);
    expect(open.searchParams.get("service")).toBe("平日");
    const detailed = new URL(screen.getByRole("link", { name: "The trend by day and hour on Time" }).getAttribute("href")!, "http://x");
    expect(detailed.pathname).toBe("/agencies/1/time");
    expect(detailed.searchParams.get("report")).toBe("trend");
    expect(detailed.searchParams.get("from")).toBe("2026-06-01");
  });

  it("says an empty saved list is empty without sending anyone to the route pages to save", () => {
    mockReports(trendResponse(), rankingResponse());
    renderTab("/agencies/1/reports?doc=saved");
    expect(screen.getByText("No saved analyses in this browser")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Go to Routes" })).toBeNull();
  });

  it.each([
    ["routes=50&from=2026-09-01", "/agencies/1/routes/50", "from=2026-09-01"],
    ["routes=50,51", "/agencies/1/routes", "routes=50%2C51"],
  ])("opens a saved analysis %s on its route's page", (query, pathname, search) => {
    mockReports(trendResponse(), rankingResponse());
    localStorage.setItem(
      "transit.savedAnalyses.v1",
      JSON.stringify([{ id: "a", agencyId: 1, title: "Saved one", query, savedAt: "2026-09-01T00:00:00Z" }]),
    );
    renderTab("/agencies/1/reports?doc=saved");
    const link = new URL(screen.getByRole("link", { name: "Saved one" }).getAttribute("href")!, "http://x");
    expect(link.pathname).toBe(pathname);
    expect(link.searchParams.toString()).toBe(search);
    localStorage.removeItem("transit.savedAnalyses.v1");
  });

  it("leaves switching documents to the Reports strip", () => {
    mockReports(trendResponse(), rankingResponse());
    renderTab();
    expect(screen.queryByRole("button", { name: "Saved analyses" })).toBeNull();
  });
});

function renderRecoveryTab(path: string) {
  vi.spyOn(hooks, "useReport").mockReturnValue({ data: trendResponse(), isPending: false, error: null, refetch: vi.fn() } as never);
  vi.spyOn(hooks, "useOverviewSummary").mockReturnValue({ data: undefined, isPending: false, error: null } as never);
  vi.spyOn(hooks, "useAgencies").mockReturnValue({
    data: [{ agency_id: 8, agency_name: "A", feed_url: "", static_url: null, latest_data_date: "2026-05-01", capability_tier: "full" }],
    isPending: false,
  } as never);
  renderWithProviders(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/agencies/:agencyId/reports" element={<ReportsHomeTab />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("ReportsHomeTab empty state recoveries", () => {
  it("offers a jump-to-latest-data recovery for an empty trend/ranking report", () => {
    renderRecoveryTab("/agencies/8/reports?from=2020-01-01&to=2020-01-07");
    expect(screen.getAllByRole("button", { name: "Jump to the latest data" }).length).toBeGreaterThan(0);
  });

  it("offers a clear-routes recovery when routes are scoped", () => {
    renderRecoveryTab("/agencies/8/reports?from=2020-01-01&to=2020-01-07&routes=A05");
    expect(screen.getAllByRole("button", { name: "Clear the route filter" }).length).toBeGreaterThan(0);
  });
});
