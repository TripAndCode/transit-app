import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { renderWithProviders } from "../test/renderWithProviders";
import * as hooks from "../api/hooks";
import * as snapshots from "../api/snapshots";
import * as adminHook from "../api/useIsAdmin";
import type { DefinitionMeta, ReportResponse, RouteReference, RouteReferences } from "../api/types";
import { RouteTableScreen } from "./RouteTableScreen";
import { resetShowStatisticsForTests } from "../api/statisticsPref";
import i18n from "../i18n";

// The statistics setting is per browser; each test starts from its default.
afterEach(async () => {
  localStorage.removeItem("transit.showStatistics");
  resetShowStatisticsForTests();
  await i18n.changeLanguage("en");
});

vi.mock("../components/HeadwayQualityPanel", () => ({ HeadwayQualityPanel: () => <div>headway-panel</div> }));
vi.mock("../components/PerformanceStandardPanel", () => ({ PerformanceStandardPanel: () => <div>standards-panel</div> }));

const DEFINITION: DefinitionMeta = {
  preset: "standard_m1_p5",
  early_tolerance_sec: 60,
  late_tolerance_sec: 300,
  early_departure_sec: 60,
  exclusion_threshold_sec: 7200,
  measurement_point: "all_stops_all_observations",
  dedup_rule: "latest_observation_per_stop_event",
  method_version: "2026.11.0", source: "aggregates",
  built_at: null,
  value_basis: "feed_prediction",
  timetable_versions: null,
  source_mix: null,
};

function tableResponse(overrides: Record<string, unknown> = {}): ReportResponse {
  return {
    report_type: "route_table",
    rendered_at: "2026-10-24T00:00:00Z",
    text: "",
    rows: [
      ["42", "10.60", "12.3", "40.1", 496, 1236, "3.5", false, 1.9],
      ["70-3", "7.97", "11.3", "64.2", 28641, 44609, "0.2", false, 0.3],
    ],
    ctx: { from: "2026-09-24", to: "2026-10-23", dow: "all", time_band: "all", service: "all", routes: [] },
    definition: DEFINITION,
    scope_applied: {},
    sort: "avg",
    order: "worst",
    rows_total: 174,
    reliable_min_samples: 100,
    retired_rows: 12,
    zero_delay_rows: 1,
    ...overrides,
  } as ReportResponse;
}

function setup(path: string, response: ReportResponse | undefined = tableResponse(), extra: Record<string, unknown> = {}) {
  vi.spyOn(hooks, "useRoutes").mockReturnValue({ data: [], isLoading: false } as never);
  const useReport = vi
    .spyOn(hooks, "useReport")
    .mockReturnValue({ data: response, isFetching: false, error: null, refetch: vi.fn(), ...extra } as never);
  const router = createMemoryRouter([{ path: "/agencies/:agencyId/routes", element: <RouteTableScreen /> }], {
    initialEntries: [path],
  });
  renderWithProviders(<RouterProvider router={router} />);
  const params = () => new URLSearchParams(router.state.location.search);
  const options = () => useReport.mock.calls.at(-1)?.[3];
  return { useReport, router, params, options };
}

/** The 90 days before the table's 2026-09-24 start, each route's figures over
 *  them as `routes` gives them. */
function reference(routes: Record<string, Partial<RouteReference>>, overrides: Partial<RouteReferences> = {}): RouteReferences {
  return {
    samples: 90_000,
    window_from: "2026-06-26",
    window_to: "2026-09-23",
    days: 90,
    days_selected: 90,
    days_collected: 90,
    min_days: 72,
    min_samples: 100,
    reason: null,
    routes: Object.fromEntries(
      Object.entries(routes).map(([code, r]) => [code, { on_time_pct: null, avg_min: null, late5_pct: null, samples: 5000, reason: null, ...r }]),
    ),
    ...overrides,
  };
}

const pressed = (name: string) => screen.getByRole("button", { name }).getAttribute("aria-pressed");
/** The href of the export menu's item `name`, opening the menu first when it is shut. */
const menuHref = (name: string | RegExp) => {
  if (!screen.queryByRole("menu")) fireEvent.click(screen.getByRole("button", { name: "Export" }));
  return screen.getByRole("menuitem", { name }).getAttribute("href") ?? "";
};
const csvHref = () => menuHref("CSV (.csv)");

describe("RouteTableScreen", () => {
  afterEach(() => vi.restoreAllMocks());

  it("hides the observation count until statistics are asked for, and remembers the choice", async () => {
    setup("/agencies/9/routes");
    const headers = () => screen.getAllByRole("columnheader").map((h) => h.textContent);
    expect(headers()).not.toContain("Observations");
    const toggle = screen.getByRole("checkbox", { name: "Show statistics" });
    expect(toggle).not.toBeChecked();
    await userEvent.click(toggle);
    expect(headers()).toContain("Observations");
    expect(localStorage.getItem("transit.showStatistics")).toBe("1");
    // A later visit in this browser reads the stored choice.
    cleanup();
    resetShowStatisticsForTests();
    setup("/agencies/9/routes");
    expect(screen.getByRole("checkbox", { name: "Show statistics" })).toBeChecked();
    expect(headers()).toContain("Observations");
    await userEvent.click(screen.getByRole("checkbox", { name: "Show statistics" }));
    expect(localStorage.getItem("transit.showStatistics")).toBe("0");
  });

  it("opens on every route sorted by average delay, worst first, fetching the whole table at once", () => {
    const { useReport, options } = setup("/agencies/1/routes");
    expect(useReport.mock.calls.at(-1)?.[1]).toBe("route_table");
    expect(options()).toEqual({
      sort: "avg",
      order: undefined,
      includeSparse: false,
      includeRetired: false,
      includeZeroDelay: false,
      limit: 500,
    });
    expect(pressed("Average delay")).toBe("true");
    expect(pressed("Worst first")).toBe("true");
    expect(screen.getByRole("columnheader", { name: "Avg (min)" })).toHaveAttribute("aria-sort", "descending");
  });

  it.each([
    ["?report=on_time", "on_time", "worst", "On-time rate", "Worst first", "ascending"],
    ["?report=ranking_best", "avg", "best", "Average delay", "Best first", "ascending"],
    ["?report=worst_5min", "late5_count", "worst", "Impact (count)", "Worst first", "descending"],
    ["?sort=on_time&order=best", "on_time", "best", "On-time rate", "Best first", "descending"],
    // An order left over from the on-time list never turns another list around.
    ["?report=ranking&order=best", "avg", "worst", "Average delay", "Worst first", "descending"],
  ])("opens a link from before the table, %s, sorted the way its list was", (search, sort, order, sortLabel, orderLabel, direction) => {
    const { options } = setup(`/agencies/1/routes${search}`, tableResponse({ sort, order }));
    expect(options()).toMatchObject({ sort, order: order === "best" ? "best" : undefined });
    expect(pressed(sortLabel)).toBe("true");
    expect(pressed(orderLabel)).toBe("true");
    const header = { "On-time rate": "On-time %", "Average delay": "Avg (min)", "Impact (count)": "Over 5 min (count)" }[sortLabel];
    expect(screen.getByRole("columnheader", { name: header })).toHaveAttribute("aria-sort", direction);
  });

  it("re-sorts in the URL, keeping the order and replacing a former list's report", async () => {
    const { params, options } = setup("/agencies/1/routes?report=ranking_best&from=2026-09-24");
    await userEvent.click(screen.getByRole("button", { name: "Share over 5 min" }));
    expect(params().get("sort")).toBe("late5_share");
    expect(params().get("order")).toBe("best");
    expect(params().get("report")).toBeNull();
    expect(params().get("from")).toBe("2026-09-24");
    expect(options()).toMatchObject({ sort: "late5_share", order: "best" });
    expect(csvHref()).toMatch(/[?&]sort=late5_share(&|$)/);
    expect(csvHref()).toMatch(/[?&]order=best(&|$)/);
    expect(csvHref()).toMatch(/[?&]lang=en(&|$)/);
    const xlsx = menuHref(/Excel/);
    expect(xlsx).toMatch(/[?&]format=xlsx(&|$)/);
    expect(xlsx).toMatch(/[?&]sort=late5_share(&|$)/);
  });

  it("turns the order around and back", async () => {
    const { params, options } = setup("/agencies/1/routes?report=on_time");
    await userEvent.click(screen.getByRole("button", { name: "Best first" }));
    expect(params().get("sort")).toBe("on_time");
    expect(params().get("order")).toBe("best");
    expect(options()).toMatchObject({ sort: "on_time", order: "best" });
    await userEvent.click(screen.getByRole("button", { name: "Worst first" }));
    expect(params().get("order")).toBeNull();
    expect(options()?.order).toBeUndefined();
  });

  it("opens with one line naming the period and the observation floor", () => {
    setup("/agencies/1/routes", tableResponse({ reliable_min_samples: 100 }));
    expect(screen.getByText(/^30 days \(.+\)\. Routes observed fewer than 100 times are not ranked\.$/)).toBeInTheDocument();
  });

  it("ends the period phrase as a sentence in Japanese too, so the floor sentence does not run into it", async () => {
    await i18n.changeLanguage("ja");
    setup("/agencies/1/routes", tableResponse({ reliable_min_samples: 100 }));
    expect(screen.getByText(/^30日間（.+）の集計です。観測100回未満の系統は順位づけしません。$/)).toBeInTheDocument();
  });

  it("keeps the reference legend inside the how-it-was-counted disclosure", () => {
    setup("/agencies/1/routes", tableResponse({ reference: reference({ "42": { on_time_pct: 10.0 } }) }));
    const disclosure = screen.getByTestId("definition-meta");
    expect(within(disclosure).getByText(/compare it with the route’s own past 90 days/)).toBeInTheDocument();
    expect(document.querySelector(".route-table-screen__body > .route-reference")).toBeNull();
  });

  it("says what it leaves out by default and how many, with a toggle to show each", async () => {
    const { params, options } = setup("/agencies/1/routes");
    const line = screen.getByText("Left out by default:").parentElement as HTMLElement;
    const retired = within(line).getByRole("checkbox", { name: "Include 12 route codes the current timetable no longer runs" });
    expect(within(line).getByRole("checkbox", { name: "Include 1 route whose feed always reports zero delay" })).not.toBeChecked();
    await userEvent.click(retired);
    expect(params().get("retired")).toBe("1");
    expect(options()).toMatchObject({ includeRetired: true, includeZeroDelay: false });
    expect(csvHref()).toMatch(/[?&]include_retired=1(&|$)/);
  });

  it("says nothing is left out when nothing is", () => {
    setup("/agencies/1/routes", tableResponse({ retired_rows: 0, zero_delay_rows: 0 }));
    expect(screen.queryByText("Left out by default:")).not.toBeInTheDocument();
  });

  it("ranks only well-observed routes until asked to include the rest", async () => {
    const { params, options } = setup("/agencies/1/routes");
    await userEvent.click(screen.getByRole("checkbox", { name: "Include routes observed fewer than 100 times" }));
    expect(params().get("sparse")).toBe("1");
    expect(options()).toMatchObject({ includeSparse: true });
  });

  describe("twenty routes at a time", () => {
    const manyRows = (n: number) => Array.from({ length: n }, (_, i) => [`R${i + 1}`, "5.00", "50.0", "10.0", 1000, 2000, "1.0", false, 0.5]);
    const ranks = () => screen.getAllByRole("row").slice(1).map((row) => row.querySelector("td")?.textContent);
    const range = (from: number, to: number) => Array.from({ length: to - from + 1 }, (_, i) => String(from + i));

    afterEach(() => {
      delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
    });

    function scrolledTo(top: number) {
      const scrollIntoView = vi.fn();
      Element.prototype.scrollIntoView = scrollIntoView;
      vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ top } as DOMRect);
      return scrollIntoView;
    }

    it("lists the first twenty and turns to the next twenty", async () => {
      setup("/agencies/1/routes", tableResponse({ rows: manyRows(47), rows_total: 47 }));
      expect(ranks()).toEqual(range(1, 20));
      const pager = screen.getByRole("navigation", { name: "Table pages" });
      expect(within(pager).getByText("Ranks 1–20 of 47 routes")).toBeInTheDocument();
      await userEvent.click(within(pager).getByRole("button", { name: "Next 20 routes" }));
      expect(ranks()).toEqual(range(21, 40));
      await userEvent.click(within(pager).getByRole("button", { name: "Next 7 routes" }));
      expect(ranks()).toEqual(range(41, 47));
    });

    it("brings the table's top back into view when it has scrolled above the window", async () => {
      const scrollIntoView = scrolledTo(-300);
      setup("/agencies/1/routes", tableResponse({ rows: manyRows(47), rows_total: 47 }));
      await userEvent.click(screen.getByRole("button", { name: "Next 20 routes" }));
      expect(scrollIntoView).toHaveBeenCalledWith({ block: "start" });
    });

    it("leaves the scroll alone when the table's top is already in view", async () => {
      const scrollIntoView = scrolledTo(100);
      setup("/agencies/1/routes", tableResponse({ rows: manyRows(47), rows_total: 47 }));
      await userEvent.click(screen.getByRole("button", { name: "Next 20 routes" }));
      expect(scrollIntoView).not.toHaveBeenCalled();
    });

    it("returns to the first page when the sort changes", async () => {
      setup("/agencies/1/routes", tableResponse({ rows: manyRows(47), rows_total: 47 }));
      await userEvent.click(screen.getByRole("button", { name: "Next 20 routes" }));
      expect(ranks()).toEqual(range(21, 40));
      await userEvent.click(screen.getByRole("button", { name: "On-time rate" }));
      expect(ranks()).toEqual(range(1, 20));
      await userEvent.click(screen.getByRole("button", { name: "Average delay" }));
      expect(ranks()).toEqual(range(1, 20));
    });

    it("shows every route on a phone too, past the cards' own first batch", async () => {
      vi.spyOn(window, "matchMedia").mockReturnValue({
        matches: true,
        media: "(max-width: 640px)",
        addEventListener: () => {},
        removeEventListener: () => {},
      } as unknown as MediaQueryList);
      setup("/agencies/1/routes", tableResponse({ rows: manyRows(47), rows_total: 47 }));
      const cardRanks = () => [...document.querySelectorAll(".report-cards__rank")].map((el) => el.textContent);
      expect(cardRanks()).toEqual(range(1, 20));
      await userEvent.click(screen.getByRole("button", { name: "Show all 47 routes" }));
      expect(cardRanks()).toEqual(range(1, 47));
      expect(screen.queryByRole("button", { name: /Show \d+ more/ })).not.toBeInTheDocument();
    });

    it("shows every route on request without fetching again, and back to twenty", async () => {
      const { useReport, options } = setup("/agencies/1/routes", tableResponse({ rows: manyRows(47), rows_total: 47 }));
      const before = options();
      const calls = useReport.mock.calls.length;
      await userEvent.click(screen.getByRole("button", { name: "Show all 47 routes" }));
      expect(ranks()).toEqual(range(1, 47));
      expect(screen.getByText("All 47 routes shown")).toBeInTheDocument();
      expect(useReport.mock.calls.length).toBeGreaterThan(calls);
      expect(options()).toEqual(before);
      await userEvent.click(screen.getByRole("button", { name: "Show 20 at a time" }));
      expect(ranks()).toEqual(range(1, 20));
    });

    it("keeps showing every route when the sort changes", async () => {
      setup("/agencies/1/routes", tableResponse({ rows: manyRows(47), rows_total: 47 }));
      await userEvent.click(screen.getByRole("button", { name: "Show all 47 routes" }));
      await userEvent.click(screen.getByRole("button", { name: "On-time rate" }));
      expect(ranks()).toEqual(range(1, 47));
    });

    it("says how many routes the fetch left out, with no way to fetch more", async () => {
      setup("/agencies/1/routes", tableResponse({ rows: manyRows(500), rows_total: 600 }));
      expect(screen.getByText("Ranks 1–20 of 600 routes")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /Show all/ })).not.toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Show the top 500 routes" }));
      expect(ranks()).toHaveLength(500);
      expect(screen.getByText("Top 500 routes shown")).toBeInTheDocument();
      expect(screen.getByText("Showing 500 of 600")).toBeInTheDocument();
    });

    it("counts the fetched routes only while all of them are on screen", () => {
      setup("/agencies/1/routes", tableResponse({ rows: manyRows(500), rows_total: 600 }));
      expect(ranks()).toHaveLength(20);
      expect(screen.queryByText("Showing 500 of 600")).not.toBeInTheDocument();
    });

    it("counts the fetched routes when one page holds them all", () => {
      setup("/agencies/1/routes", tableResponse());
      expect(screen.getByText("Showing 2 of 174")).toBeInTheDocument();
    });

    it("draws a later page's bars against the whole table, as showing every route does", async () => {
      const rows = manyRows(47).map((row, i) => (i === 0 ? ["R1", "10.00", ...row.slice(2)] : row));
      setup("/agencies/1/routes", tableResponse({ rows, rows_total: 47 }));
      const fills = () => screen.getAllByTestId("bar-track").map((track) => (track.firstElementChild as HTMLElement).style.width);
      await userEvent.click(screen.getByRole("button", { name: "Next 20 routes" }));
      expect(fills()[0]).toBe("50%");
      await userEvent.click(screen.getByRole("button", { name: "Show all 47 routes" }));
      expect(fills()[20]).toBe("50%");
    });

    it("has no pages for twenty routes or fewer", () => {
      setup("/agencies/1/routes", tableResponse({ rows: manyRows(20), rows_total: 20 }));
      expect(ranks()).toEqual(range(1, 20));
      expect(screen.queryByRole("navigation", { name: "Table pages" })).not.toBeInTheDocument();
    });

    it("pages twenty-one routes into twenty and one", async () => {
      setup("/agencies/1/routes", tableResponse({ rows: manyRows(21), rows_total: 21 }));
      await userEvent.click(screen.getByRole("button", { name: "Next route" }));
      expect(ranks()).toEqual(["21"]);
    });
  });

  it("states what counts as on time and as over five minutes under the table", () => {
    setup("/agencies/1/routes");
    expect(screen.getByText("On time (industry standard) = no more than 5 min late and no more than 1 min early.")).toBeInTheDocument();
    expect(screen.getByText(/^Over 5 min = departures more than 5 minutes late/)).toBeInTheDocument();
  });

  it("shows each route's early-departure rate under Show statistics, naming the threshold it counts past", () => {
    localStorage.setItem("transit.showStatistics", "1");
    setup("/agencies/1/routes");
    expect(screen.getByRole("columnheader", { name: "Early (> 1 min)" })).toBeInTheDocument();
    const row = screen.getAllByRole("row")[1];
    expect(within(row).getByText("3.5%")).toBeInTheDocument();
    expect(screen.getByText(/^Early = departures more than 1 min early/)).toBeInTheDocument();
  });

  it("hides the early-departure column and its note until statistics are shown", () => {
    setup("/agencies/1/routes");
    expect(screen.queryByRole("columnheader", { name: /^Early/ })).toBeNull();
    expect(screen.queryByText(/^Early = departures/)).toBeNull();
  });

  it("follows the threshold the response names", () => {
    localStorage.setItem("transit.showStatistics", "1");
    setup("/agencies/1/routes?early=120", tableResponse({ definition: { ...DEFINITION, preset: "custom", early_tolerance_sec: 120, early_departure_sec: 120 } }));
    expect(screen.getByRole("columnheader", { name: "Early (> 2 min)" })).toBeInTheDocument();
  });

  it("puts the headway panel beside the on-time sort", () => {
    setup("/agencies/1/routes?sort=on_time");
    expect(screen.getByText("headway-panel")).toBeInTheDocument();
  });

  it("leaves the headway panel off the other sorts", () => {
    setup("/agencies/1/routes?sort=late5_count");
    expect(screen.queryByText("headway-panel")).toBeNull();
  });

  // Every sort shows each route's on-time rate, so its targets follow the table.
  it.each(["avg", "on_time", "late5_share", "late5_count"])("judges the targets under the %s sort", (sort) => {
    setup(`/agencies/1/routes?sort=${sort}`, tableResponse({ sort }));
    expect(screen.getByText("standards-panel")).toBeInTheDocument();
  });

  it("keeps the floor toggle in reach when no route clears it", () => {
    setup("/agencies/1/routes", tableResponse({ rows: [], rows_total: 0 }));
    expect(screen.getByText("No matching data")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Include routes observed fewer than 100 times" })).toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: "Show statistics" })).toBeNull();
  });

  it("marks the rows it holds by the sort they arrived in while another sort loads", () => {
    setup("/agencies/1/routes?sort=late5_share", tableResponse(), { isFetching: true, isPlaceholderData: true });
    expect(pressed("Share over 5 min")).toBe("true");
    expect(screen.getByRole("columnheader", { name: "Avg (min)" })).toHaveAttribute("aria-sort", "descending");
    expect(screen.getByRole("columnheader", { name: "Share over 5 min" })).not.toHaveAttribute("aria-sort");
  });

  it("holds the rows it is replacing while a new sort loads, quieted", () => {
    setup("/agencies/1/routes", tableResponse(), { isFetching: true });
    expect(screen.getAllByRole("row").length).toBeGreaterThan(1);
    expect(screen.getByRole("table").closest(".route-table__body")).toHaveAttribute("aria-busy", "true");
  });

  it("offers everyone the table's files and an admin alone its snapshot", async () => {
    const isAdmin = vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(false);
    const create = vi.spyOn(snapshots, "createSnapshot").mockReturnValue(new Promise(() => {}));
    setup("/agencies/1/routes?from=2026-09-24&to=2026-10-23&sort=on_time");
    expect(screen.queryByRole("link", { name: "Download CSV" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Export" }));
    expect(screen.getByRole("menuitem", { name: "CSV (.csv)" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /Excel/ })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: "Create snapshot" })).toBeNull();
    cleanup();
    isAdmin.mockReturnValue(true);
    const { useReport, options } = setup("/agencies/1/routes?from=2026-09-24&to=2026-10-23&sort=on_time");
    await userEvent.click(screen.getByRole("button", { name: "Export" }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Create snapshot" }));
    const scope = useReport.mock.calls.at(-1)![2];
    expect(create).toHaveBeenCalledWith({
      screen: "route_table",
      agencyId: 1,
      query: hooks.reportQueryString(scope, options()),
    });
    expect(create.mock.calls[0][0].query).toContain("sort=on_time");
  });

  it("offers no file before the table has loaded", async () => {
    setup("/agencies/1/routes", tableResponse(), { data: undefined, isFetching: true });
    await userEvent.click(screen.getByRole("button", { name: "Export" }));
    expect(screen.queryByRole("menuitem", { name: "CSV (.csv)" })).toBeNull();
    expect(screen.queryByRole("menuitem", { name: /Excel/ })).toBeNull();
    expect(screen.getByRole("menuitem", { name: "Create share link" })).toBeInTheDocument();
  });

  describe("each route's past 90 days", () => {
    // The response's rows in order: "42", then "70-3".
    const rowOf = (code: string) => screen.getAllByRole("row")[code === "42" ? 1 : 2];

    it("marks each on-time rate against the route's own past 90 days, with that rate in the mark's tip", () => {
      setup("/agencies/1/routes", tableResponse({ reference: reference({ "42": { on_time_pct: 10.0 }, "70-3": { on_time_pct: 11.3 } }) }));
      expect(screen.getByText(/compare it with the route’s own past 90 days \(.+\)\. Point at one/)).toBeInTheDocument();
      const better = within(rowOf("42")).getByText("Better");
      expect(better).toHaveClass("reference-chip");
      expect(better.closest("td")).toHaveTextContent(/12\.3%$/);
      expect(within(rowOf("70-3")).getByText("About the same")).toHaveClass("reference-chip");
      act(() => better.focus());
      expect(screen.getByRole("tooltip")).toHaveTextContent(/^Past 90 days \(.+\): on time 10\.0%$/);
    });

    it("says how many days the feed had when it missed some", () => {
      setup("/agencies/1/routes", tableResponse({ reference: reference({ "42": { on_time_pct: 10.0 } }, { days_collected: 80 }) }));
      act(() => within(rowOf("42")).getByText("Better").focus());
      expect(screen.getByRole("tooltip")).toHaveTextContent(/on the 80 days with data: on time 10\.0%$/);
    });

    it("leaves a route seen too rarely in those days unmarked", () => {
      setup(
        "/agencies/1/routes",
        tableResponse({
          reference: reference({ "42": { samples: 90, reason: "insufficient_samples" }, "70-3": { on_time_pct: 9.0 } }),
        }),
      );
      expect(within(rowOf("42")).queryByText(/^(Better|About the same|Worse)$/)).not.toBeInTheDocument();
      expect(within(rowOf("70-3")).getByText("Better")).toBeInTheDocument();
    });

    it("says once why no route is compared when the window falls short", () => {
      setup(
        "/agencies/1/routes",
        tableResponse({
          reference: reference(
            { "42": { reason: "insufficient_days" }, "70-3": { reason: "insufficient_days" } },
            { reason: "insufficient_days", days_collected: 60 },
          ),
        }),
      );
      expect(screen.getByText(/^Past 90 days \(.+\): data on only 60 days, short of the 72 needed for a usual level\.$/)).toBeInTheDocument();
      expect(screen.queryByText(/^(Better|About the same|Worse)$/)).not.toBeInTheDocument();
    });

    it("says routes are not compared under a time of day", async () => {
      const notAggregated = { reason: "not_aggregated" as const, samples: 0 };
      setup(
        "/agencies/1/routes?time_band=morning",
        tableResponse({
          ctx: { from: "2026-09-24", to: "2026-10-23", dow: "all", time_band: "morning", service: "all", routes: [] },
          reference: reference({ "42": notAggregated, "70-3": notAggregated }, { ...notAggregated, days_selected: 0, days_collected: 0, min_days: 0 }),
        }),
      );
      expect(screen.getByText("With a time of day chosen, routes are not compared with their past 90 days.")).toBeInTheDocument();
      // No aggregate was read, so there are no days to count in the rules.
      await userEvent.click(screen.getByRole("button", { name: "Hint" }));
      expect(screen.getByText(/under 1 point in the on-time rate/)).toBeInTheDocument();
      expect(screen.queryByText(/of the 0 days|at least 0/)).not.toBeInTheDocument();
    });

    it("explains the floors and the tolerances in the legend's hint", async () => {
      setup("/agencies/1/routes", tableResponse({ reference: reference({ "42": { on_time_pct: 10.0 } }, { days_selected: 64, min_days: 52 }) }));
      await userEvent.click(screen.getByRole("button", { name: "Hint" }));
      expect(screen.getByText(/at least 52 of the 64 days/)).toBeInTheDocument();
      expect(screen.getByText(/under 1 point in the on-time rate/)).toBeInTheDocument();
      expect(screen.getByText(/under 0\.1 min, or under 5% of the past 90 days’ average/)).toBeInTheDocument();
    });

    it("names no reference for a table without one", () => {
      setup("/agencies/1/routes");
      expect(screen.queryByText(/past 90 days/i)).not.toBeInTheDocument();
    });
  });
});
