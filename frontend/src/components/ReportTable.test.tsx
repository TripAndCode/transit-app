import { useState } from "react";
import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { renderWithProviders } from "../test/renderWithProviders";
import { ReportTable } from "./ReportTable";
import * as hooks from "../api/hooks";
import type { Route as RouteRecord } from "../api/types";
import { NavPendingContext } from "./navPendingContext";
import { stubReducedMotion } from "../test/reducedMotion";

// jsdom runs no view transitions, so the shared-element wrapper is swapped for
// a marker that shows which label wears the title's name.
vi.mock("./RouteTitleTransition", () => ({
  RouteTitleTransition: ({ children }: { children: React.ReactNode }) => <span data-testid="route-title-transition">{children}</span>,
}));

function mockRoutes(data: RouteRecord[]) {
  vi.spyOn(hooks, "useRoutes").mockReturnValue({ data, isLoading: false } as never);
}

type TableProps = Partial<
  Pick<Parameters<typeof ReportTable>[0], "minSamples" | "sortBy" | "sortDirection" | "earlyDepartureSec" | "showStatistics" | "range" | "marks">
>;

function renderTable(rows: unknown[][], reportType = "route_table", props: TableProps = {}) {
  return renderWithProviders(
    <MemoryRouter initialEntries={["/agencies/1/analysis"]}>
      <Routes>
        <Route
          path="/agencies/:agencyId/analysis"
          element={<ReportTable reportType={reportType} rows={rows} {...props} showStatistics={props.showStatistics ?? true} />}
        />
      </Routes>
    </MemoryRouter>,
  );
}

/** A Routes table row: (route_code, avg_min, on_time_pct, late5_pct,
 *  late5_count, samples, early_pct, low_confidence, margin_pp). */
function tableRow(
  code: string,
  avg: number,
  extra: Partial<{ onTime: number; share: number; count: number; samples: number; early: number; wide: boolean; margin: number }> = {},
) {
  const { onTime = 60.0, share = 10.0, count = 12, samples = 120, early = 1.5, wide = false, margin = 4.0 } = extra;
  return [code, avg, onTime, share, count, samples, early, wide, margin];
}

/** A pending-nav provider whose navigation stays pending until "settle". */
function TestNav({ go, children }: { go: (to: string) => void; children: React.ReactNode }) {
  const [pendingTo, setPendingTo] = useState<string | null>(null);
  return (
    <NavPendingContext
      value={{
        pendingTo,
        go: (to) => {
          go(to);
          setPendingTo(to);
        },
      }}
    >
      <button type="button" onClick={() => setPendingTo(null)}>
        settle
      </button>
      {children}
    </NavPendingContext>
  );
}

function renderWithNav(rows: unknown[][], go: (to: string) => void, reportType = "route_table") {
  return renderWithProviders(
    <TestNav go={go}>
      <MemoryRouter initialEntries={["/agencies/1/analysis?from=2026-09-01"]}>
        <Routes>
          <Route path="/agencies/:agencyId/analysis" element={<ReportTable reportType={reportType} rows={rows} showStatistics />} />
        </Routes>
      </MemoryRouter>
    </TestNav>,
  );
}

describe("ReportTable route link travel", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });
  const rows = [tableRow("3", 4.2), tableRow("12", 3.0)];

  it("a plain click opens the route as a screen navigation, and only the clicked label travels into the title", async () => {
    mockRoutes([]);
    const go = vi.fn();
    renderWithNav(rows, go);
    await userEvent.click(screen.getByRole("link", { name: /Unnamed route ID 3/ }));
    expect(go).toHaveBeenCalledWith("/agencies/1/routes/3?from=2026-09-01");
    const shared = screen.getAllByTestId("route-title-transition");
    expect(shared).toHaveLength(1);
    expect(shared[0]).toHaveTextContent("Unnamed route ID 3");
    // The travelling link is one box, chevron included; the rest wrap as text.
    expect(shared[0].firstElementChild).toHaveClass("report-route-link", "report-route-link--travelling");
    expect(document.querySelectorAll(".report-route-link--travelling")).toHaveLength(1);
  });

  it("holds the name only while that row's navigation is pending, so a superseded one leaves nothing named", async () => {
    mockRoutes([]);
    renderWithNav(rows, vi.fn());
    await userEvent.click(screen.getByRole("link", { name: /Unnamed route ID 3/ }));
    expect(screen.getByTestId("route-title-transition")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "settle" }));
    expect(screen.queryByTestId("route-title-transition")).toBeNull();
  });

  it("a route on several rows still lends its name to only the clicked row", async () => {
    mockRoutes([]);
    renderWithNav(
      [
        ["Agency A", "3", "平日", "2026-09-01", "08:00", "08:12", 720],
        ["Agency A", "3", "平日", "2026-09-01", "09:00", "09:10", 600],
      ],
      vi.fn(),
      "delay_certificate",
    );
    await userEvent.click(screen.getAllByRole("link", { name: /Unnamed route ID 3/ })[1]);
    expect(screen.getAllByTestId("route-title-transition")).toHaveLength(1);
    expect(screen.getAllByRole("row")[2]).toContainElement(screen.getByTestId("route-title-transition"));
  });

  it("under reduced motion the click still navigates, but nothing travels", async () => {
    mockRoutes([]);
    stubReducedMotion();
    const go = vi.fn();
    renderWithNav(rows, go);
    await userEvent.click(screen.getByRole("link", { name: /Unnamed route ID 3/ }));
    expect(go).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("route-title-transition")).toBeNull();
  });

  it("a modified click stays the browser's: no screen navigation, nothing named", async () => {
    mockRoutes([]);
    const go = vi.fn();
    renderWithNav(rows, go);
    const user = userEvent.setup();
    await user.keyboard("{Control>}");
    await user.click(screen.getByRole("link", { name: /Unnamed route ID 3/ }));
    await user.keyboard("{/Control}");
    expect(go).not.toHaveBeenCalled();
    expect(screen.queryByTestId("route-title-transition")).toBeNull();
  });
});

describe("ReportTable route column", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("labels the compare ranking's weekend column as the weekend/holiday day type it counts", () => {
    renderTable([["39061", 5.2, 3.1, 2.1, 2.1]], "compare_ranking");
    expect(screen.getByRole("columnheader", { name: /^Weekend\/Holiday\b/ })).toBeInTheDocument();
  });

  it("renders a matched route by its plate, line name and terminals, keeping the route_id in the tooltip", () => {
    mockRoutes([
      {
        route_id: "1471981638",
        route_short_name: "70-3",
        route_long_name: "あさひが丘線",
        route_code: "1471981638",
        trip_headsigns: [],
        origin_name: "広島バスセンター",
        destination_name: "あさひが丘下",
      },
    ]);
    renderTable([["1471981638", null, 5.2, 4.8, 9.1, 120]], "route_delay");
    expect(screen.getByText("70-3")).toHaveClass("route-label__plate");
    expect(screen.getByText("あさひが丘線")).toHaveClass("route-label__line");
    expect(screen.getByText("広島バスセンター → あさひが丘下")).toBeInTheDocument();
    expect(screen.queryByText("1471981638")).toBeNull();
    expect(screen.getByText("70-3").closest(".route-label")).toHaveAttribute("title", "1471981638");
  });

  it("names a route no static route matches as unnamed, over its ID (data gap, not a crash)", () => {
    // A route_code with no matching static_routes row (via
    // api/routers/static.py's regexp_replace(route_id) extraction) still
    // reads as a route: unnamed, over its ID.
    mockRoutes([
      { route_id: "T50線(39061)", route_short_name: "T50", route_long_name: "石江・新城線", route_code: "39061", trip_headsigns: [] },
    ]);
    renderTable([tableRow("53011", 5.2)]);
    expect(screen.getByText("Unnamed route")).toHaveClass("route-label__line");
    expect(screen.getByText("ID 53011")).toHaveClass("route-label__ends");
  });

  it("tells apart two Routes table rows that only their codes separate", () => {
    const loop = { route_short_name: "横内環状線", route_long_name: null, origin_name: "青森駅", is_loop: true, trip_headsigns: [] };
    mockRoutes([
      { route_id: "a", route_code: "18142", ...loop },
      { route_id: "b", route_code: "18143", ...loop },
    ]);
    renderTable([tableRow("18142", 5.2), tableRow("18143", 4.1)]);
    const ends = [...document.querySelectorAll(".route-label__ends")].map((el) => el.textContent);
    expect(ends).toEqual(["Loop from 青森駅 · (ID 18142)", "Loop from 青森駅 · (ID 18143)"]);
  });

  // The Routes table is where a reader finds a route, so a row names it the
  // way its own page does: plate and line, then where it runs.
  it("names a Routes table row by its plate and line, with where it runs beneath", () => {
    mockRoutes([
      {
        route_id: "1471981638",
        route_short_name: "70-3",
        route_long_name: "あさひが丘線",
        route_code: "1471981638",
        trip_headsigns: [],
        origin_name: "広島バスセンター",
        destination_name: "あさひが丘下",
      },
    ]);
    renderTable([tableRow("1471981638", 5.2)]);
    expect(screen.getByText("70-3")).toHaveClass("route-label__plate");
    expect(screen.getByText("あさひが丘線")).toHaveClass("route-label__line");
    expect(screen.getByText("広島バスセンター → あさひが丘下").closest(".route-label__ends")).toBeInTheDocument();
  });
});

describe("ReportTable on-time margin", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  // The flag measures the percentage's 95% interval, which narrows toward
  // 0% and 100%, so it is named for the margin and never for the count.
  it("marks a percentage with a wide interval by its margin, naming the points on focus", async () => {
    mockRoutes([]);
    renderTable([tableRow("39061", 0.5, { onTime: 59.8, samples: 189, wide: true, margin: 7.0 })]);
    const badge = screen.getByText("wide margin");
    expect(badge).toHaveClass("caveat-badge");
    expect(badge.closest("td")).toHaveTextContent(/59\.8%$/);
    expect(screen.queryByRole("columnheader", { name: "Margin" })).not.toBeInTheDocument();
    expect(screen.queryByText("few data")).not.toBeInTheDocument();
    // Past the row's route link, the badge is the next stop on the keyboard.
    await userEvent.tab();
    await userEvent.tab();
    expect(badge).toHaveFocus();
    expect(screen.getByRole("tooltip")).toHaveTextContent("Margin of error ±7.0 points (95% interval)");
  });

  it("renders no badge for a percentage with a narrow interval, however few its observations", () => {
    mockRoutes([]);
    renderTable([tableRow("39061", 0.0, { onTime: 100.0, samples: 112, margin: 1.7 })]);
    expect(screen.queryByText("wide margin")).not.toBeInTheDocument();
  });
});

describe("ReportTable delay_certificate schema", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders a delay_certificate row without crashing on the un-enriched route column", () => {
    mockRoutes([]);
    renderTable([["Test Agency", "RCERT", "平日", "2026-06-20", "10:00:00", "10:06:40", 400, null, null]], "delay_certificate");
    expect(screen.getByText("Test Agency")).toBeInTheDocument();
    // 400 seconds reads as minutes and seconds, like every other delay.
    expect(screen.getByText("6 min 40 s")).toBeInTheDocument();
  });

  it("names the stop each time was recorded at, marking it only where the trip starts", () => {
    mockRoutes([]);
    renderTable(
      [
        ["Test Agency", "R1", "平日", "2026-06-20", "10:00:00", "10:06:40", 400, "Aomori Station", true],
        ["Test Agency", "R2", "平日", "2026-06-20", "11:00:00", "11:06:40", 400, "Furukawa", false],
        ["Test Agency", "R3", "平日", "2026-06-20", "12:00:00", "12:06:40", 400, null, null],
      ],
      "delay_certificate",
    );
    expect(screen.getByRole("columnheader", { name: "Recorded stop" })).toBeInTheDocument();
    const [origin, later, unknown] = screen.getAllByRole("row").slice(1).map((row) => within(row).getAllByRole("cell").at(-1)!);
    expect(origin).toHaveTextContent(/^Aomori Station trip start$/);
    expect(within(origin).getByText("trip start")).toHaveClass("caveat-badge");
    expect(later).toHaveTextContent(/^Furukawa$/);
    expect(unknown).toHaveTextContent(/^—$/);
  });
});

describe("ReportTable inline bars", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("draws the bar in its own track beside the value, never under the number", () => {
    mockRoutes([]);
    renderTable([tableRow("33101", 6.0)], "route_table", { sortBy: "avg" });
    const value = screen.getByText("6.0");
    const track = screen.getByTestId("bar-track");
    expect(track).not.toContainElement(value);
    expect(track.style.position).not.toBe("absolute");
    expect(value.closest("td")).toContainElement(track);
  });

  it("draws an on-time bar against 100%, so a list of low rates never fills its bars", () => {
    mockRoutes([]);
    renderTable([tableRow("A", 4.0, { onTime: 11.3 }), tableRow("B", 3.0, { onTime: 22.6 })], "route_table", { sortBy: "on_time" });
    const fills = screen.getAllByTestId("bar-track").map((track) => (track.firstElementChild as HTMLElement).style.width);
    expect(fills).toEqual(["11.3%", "22.6%"]);
  });
});

describe("ReportTable units and route names", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("names the unit once in the header and leaves the cells to the figures", () => {
    mockRoutes([]);
    renderTable([tableRow("33101", 6.0, { samples: 436 })]);
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toEqual([
      "#",
      "Route",
      "Avg (min)",
      "On-time %",
      "Share over 5 min",
      "Over 5 min (count)",
      "Observations",
    ]);
    expect(screen.getByText("6.0")).toBeInTheDocument();
    expect(within(screen.getAllByRole("row")[1]).queryByText(/\d\s?min$/)).toBeNull();
  });

  it("puts the early-departure rate beside the on-time rate, under the threshold it counts past", () => {
    mockRoutes([]);
    renderTable([tableRow("33101", 6.0, { early: 2.4 })], "route_table", { earlyDepartureSec: 60 });
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toEqual([
      "#",
      "Route",
      "Avg (min)",
      "On-time %",
      "Early (> 1 min)",
      "Share over 5 min",
      "Over 5 min (count)",
      "Observations",
    ]);
    expect(screen.getByText("2.4%")).toBeInTheDocument();
  });

  it("draws only the rows in its range, ranked from where the range starts", () => {
    mockRoutes([]);
    renderTable([tableRow("A", 5.2), tableRow("B", 4.1), tableRow("C", 3.0)], "route_table", { range: { start: 1, end: 3 } });
    const rows = screen.getAllByRole("row").slice(1);
    expect(rows.map((r) => within(r).getAllByRole("cell")[0].textContent)).toEqual(["2", "3"]);
    expect(screen.queryByText("ID A")).toBeNull();
  });

  it("scales a range's bars to every row it is given, not to the range alone", () => {
    mockRoutes([]);
    renderTable([tableRow("A", 10.0), tableRow("B", 5.0)], "route_table", { sortBy: "avg", range: { start: 1, end: 2 } });
    const fills = screen.getAllByTestId("bar-track").map((track) => (track.firstElementChild as HTMLElement).style.width);
    expect(fills).toEqual(["50%"]);
  });

  it("reads a snapshot's marks by each row's place in the whole list, not in the range", () => {
    mockRoutes([]);
    const both = { side: "both", today: new Map() } as const;
    renderTable([tableRow("A", 5.2), tableRow("B", 4.1), tableRow("C", 3.0)], "route_table", {
      range: { start: 2, end: 3 },
      marks: [both, both, { side: "today" }],
    });
    const [row] = screen.getAllByRole("row").slice(1);
    expect(within(row).getAllByRole("cell")[0].textContent).toBe("");
  });

  it("keeps the route column readable when the table scrolls sideways", () => {
    mockRoutes([]);
    renderTable([tableRow("33101", 6.0)]);
    const cell = screen.getByText("ID 33101").closest("td") as HTMLElement;
    expect(cell.style.position).toBe("sticky");
    expect(cell.style.wordBreak).toBe("keep-all");
  });
});

describe("ReportTable route links", () => {
  afterEach(() => vi.restoreAllMocks());

  it("opens a row's route from its name, keeping the scope but not the report", () => {
    mockRoutes([
      { route_id: "T50線(39061)", route_short_name: "T50", route_long_name: "石江・新城線", route_code: "39061", trip_headsigns: [] },
    ]);
    renderWithProviders(
      <MemoryRouter initialEntries={["/agencies/1/routes?sort=late5_share&order=best&from=2026-09-01&dow=weekday"]}>
        <Routes>
          <Route path="/agencies/:agencyId/routes" element={<ReportTable reportType="route_table" rows={[tableRow("39061", 5.2)]} showStatistics />} />
        </Routes>
      </MemoryRouter>,
    );
    const link = screen.getByRole("link", { name: /T50/ });
    expect(link).toHaveAttribute("href", "/agencies/1/routes/39061?from=2026-09-01&dow=weekday");
    expect(link.closest("tr")).toHaveClass("report-row--link");
  });

  it("keeps the chevron on the route code's line, so a narrow cell never wraps it alone", () => {
    mockRoutes([
      { route_id: "C12線(21111)", route_short_name: "C12", route_long_name: "造道・八重田線", route_code: "21111", trip_headsigns: [] },
    ]);
    renderWithProviders(
      <MemoryRouter initialEntries={["/agencies/1/routes"]}>
        <Routes>
          <Route path="/agencies/:agencyId/routes" element={<ReportTable reportType="route_table" rows={[tableRow("21111", 0.9)]} showStatistics />} />
        </Routes>
      </MemoryRouter>,
    );
    const chevron = screen.getByRole("link", { name: /C12/ }).querySelector(".report-route-link__chevron");
    expect(chevron?.textContent).toBe("\u00a0›");
  });

  describe("whole-row click", () => {
    function renderRow() {
      mockRoutes([]);
      const go = vi.fn();
      renderWithNav([tableRow("39061", 5.2)], go);
      return { go, row: document.querySelector("tr.report-row--link") as HTMLElement };
    }

    it("opens the route from a click on any other cell, through the route link", async () => {
      const { go, row } = renderRow();
      await userEvent.click(row.querySelectorAll("td")[2]);
      expect(go).toHaveBeenCalledOnce();
      expect(go.mock.calls[0][0]).toMatch(/^\/agencies\/1\/routes\/39061/);
    });

    it("leaves a click that ends a text selection alone", async () => {
      const { go, row } = renderRow();
      vi.spyOn(window, "getSelection").mockReturnValue({ toString: () => "5.2" } as Selection);
      await userEvent.click(row.querySelectorAll("td")[2]);
      expect(go).not.toHaveBeenCalled();
    });

    it("does not double a click on the route link itself", async () => {
      const { go } = renderRow();
      await userEvent.click(screen.getByRole("link", { name: /39061/ }));
      expect(go).toHaveBeenCalledOnce();
    });

    it("does not take over a button inside the row", async () => {
      const { go, row } = renderRow();
      const button = document.createElement("button");
      row.querySelectorAll("td")[2].appendChild(button);
      await userEvent.click(button);
      expect(go).not.toHaveBeenCalled();
    });

    it("adds no focus stop or role to the row", () => {
      const { row } = renderRow();
      expect(row).not.toHaveAttribute("tabindex");
      expect(row).not.toHaveAttribute("role");
    });
  });
});

describe("ReportTable service column", () => {
  afterEach(() => vi.restoreAllMocks());

  it("names a certificate's services in the UI's language, and marks an untranslated one as Japanese", () => {
    mockRoutes([]);
    renderTable(
      [
        ["Agency A", "39061", "秋彼岸", "2026-09-22", "08:00", "08:12", 720], // i18n-ignore: GTFS service name
        ["Agency A", "39061", "お盆臨時　20日", "2026-08-20", "08:00", "08:12", 720], // i18n-ignore: GTFS service name
      ],
      "delay_certificate",
    );
    expect(screen.getByText("Autumn equinox (Higan)")).toBeInTheDocument();
    expect(screen.getByText("お盆臨時 20日")).toHaveAttribute("lang", "ja"); // i18n-ignore: GTFS service name
    expect(screen.getByRole("columnheader", { name: "Service" })).toBeInTheDocument();
    expect(screen.getByText(/Service: the timetable the trip ran on/)).toBeInTheDocument();
  });

  // One row per route over all its observations: the row's service slot is
  // the active filter, the same on every row, which the scope already names.
  it.each([
    ["route_table", tableRow("39061", 5.2)],
    ["route_delay", ["39061", "平日", 3.4, 3.0, 6.1, 120]],
  ])("gives the per-route %s report no service column or note", (reportType, row) => {
    mockRoutes([]);
    renderTable([row], reportType);
    expect(screen.queryByRole("columnheader", { name: "Service" })).toBeNull();
    expect(screen.queryByText("Weekday")).toBeNull();
    expect(screen.queryByText(/Service: the timetable the trip ran on/)).toBeNull();
  });
});

describe("ReportTable on a phone", () => {
  beforeEach(() => {
    vi.spyOn(window, "matchMedia").mockReturnValue({
      matches: true,
      media: "(max-width: 640px)",
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    } as unknown as MediaQueryList);
    mockRoutes([
      { route_id: "T50線(39061)", route_short_name: "T50", route_long_name: "石江・新城線", route_code: "39061", trip_headsigns: [] },
    ]);
  });
  afterEach(() => vi.restoreAllMocks());

  it("lists each row as one readable item instead of a seven-column table", () => {
    renderTable([tableRow("39061", 5.2, { onTime: 61.5, share: 9.8, count: 12, samples: 120 })], "route_table", { sortBy: "avg" });
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    const [item] = screen.getAllByRole("listitem");
    for (const text of ["1", "T50", "石江・新城線", "Avg", "5.2 min", "On-time %", "61.5%", "Share over 5 min", "9.8%", "Over 5 min (count)", "12", "Observations", "120"]) {
      expect(within(item).getByText(text)).toBeInTheDocument();
    }
    expect(within(item).queryByText("39061")).toBeNull();
  });

  it("holds a route's label to one line, cut with an ellipsis, with its whole name in the tooltip", () => {
    renderTable([tableRow("39061", 5.2, {})], "route_table", { sortBy: "avg" });
    const label = document.querySelector(".report-cards__route .route-label")!;
    expect(label).toHaveClass("route-label--one-line");
    expect(label.querySelector(".route-label__line")).not.toHaveClass("clamp-2");
    expect(label).toHaveAttribute("title", expect.stringContaining("T50 石江・新城線"));
  });

  it("heads each card with the figure the table is sorted by", () => {
    renderTable([tableRow("39061", 5.2, { share: 9.8 })], "route_table", { sortBy: "late5_share" });
    const [item] = screen.getAllByRole("listitem");
    expect(item.querySelector(".report-cards__headline")).toHaveTextContent("Share over 5 min 9.8%");
    expect(item.querySelector(".report-cards__meta")).toHaveTextContent("Avg 5.2 min");
  });

  it("titles a certificate row by its own route column, not the agency in column 0", () => {
    renderTable([["Agency A", "39061", "平日", "2026-09-01", "08:00", "08:12", 720, "Aomori Station", true]], "delay_certificate");
    const [item] = screen.getAllByRole("listitem");
    expect(item.querySelector(".report-cards__route")).toHaveTextContent(/^T50 石江・新城線/);
    expect(within(item).getAllByText("Agency A")).toHaveLength(1);
    expect(within(item).getAllByText("T50")).toHaveLength(1);
  });

  it("marks a wide margin on the on-time figure itself, and nothing on a confident one", () => {
    renderTable(
      [tableRow("39061", 1.2, { onTime: 92.0, samples: 300, margin: 1.2 }), tableRow("39061", 4.0, { onTime: 50.0, samples: 8, wide: true, margin: 9.4 })],
      "route_table",
      { sortBy: "avg" },
    );
    const [confident, wide] = screen.getAllByRole("listitem");
    expect(within(confident).queryByText("wide margin")).not.toBeInTheDocument();
    expect(within(wide).getByText("wide margin").closest(".report-cards__field")).toHaveTextContent(/^On-time % 50\.0%/);
  });

  it("shows a missing service as a dash, not as the word null", () => {
    renderTable([["Agency A", "39061", null, "2026-09-01", "08:00", "08:12", 720, "Aomori Station", true]], "delay_certificate");
    const [item] = screen.getAllByRole("listitem");
    expect(item).not.toHaveTextContent(/null/);
    expect(within(item).getByText("—")).toBeInTheDocument();
  });

  it("numbers its cards from where its range starts", () => {
    const rows = Array.from({ length: 22 }, (_, i) => tableRow("39061", 5 - i / 10));
    renderTable(rows, "route_table", { range: { start: 20, end: 22 } });
    expect([...document.querySelectorAll(".report-cards__rank")].map((el) => el.textContent)).toEqual(["21", "22"]);
  });

  it("draws its whole range past the cards' first batch, with no show more", () => {
    const rows = Array.from({ length: 30 }, (_, i) => tableRow("39061", 5 - i / 10, { samples: 100 + i }));
    renderTable(rows, "route_table", { range: { start: 0, end: 30 } });
    expect(screen.getAllByRole("listitem")).toHaveLength(30);
    expect(screen.queryByRole("button", { name: /Show \d+ more/ })).toBeNull();
  });

  it("draws every row once a caller that paged the rows widens its range to all of them", () => {
    const rows = Array.from({ length: 47 }, (_, i) => tableRow("39061", 5 - i / 10, { samples: 100 + i }));
    const table = (end: number) => (
      <MemoryRouter initialEntries={["/agencies/1/analysis"]}>
        <Routes>
          <Route path="/agencies/:agencyId/analysis" element={<ReportTable reportType="route_table" rows={rows} range={{ start: 0, end }} showStatistics />} />
        </Routes>
      </MemoryRouter>
    );
    const { rerender } = renderWithProviders(table(20));
    expect(screen.getAllByRole("listitem")).toHaveLength(20);
    rerender(table(47));
    expect(screen.getAllByRole("listitem")).toHaveLength(47);
    expect(screen.queryByRole("button", { name: /Show \d+ more/ })).toBeNull();
  });

  it("shows 25 rows first and the rest on request", async () => {
    const rows = Array.from({ length: 30 }, (_, i) => tableRow("39061", 5 - i / 10, { samples: 100 + i }));
    renderTable(rows);
    expect(screen.getAllByRole("listitem")).toHaveLength(25);
    await userEvent.click(screen.getByRole("button", { name: "Show 5 more" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(30);
  });
});

describe("ReportTable delay figures", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("prints delay figures in the text colour, and marks only the severe ones", () => {
    mockRoutes([]);
    renderTable(
      [
        ["33101", null, 6.0, 5.1, 9.4, 436],
        ["33102", null, 3.2, 2.8, 5.5, 512],
      ],
      "route_delay",
    );
    const severe = screen.getByText("6.0");
    expect(severe.style.color).toBe("");
    expect(within(severe.closest("td")!).getByTestId("delay-marker")).toBeInTheDocument();
    const moderate = screen.getByText("3.2");
    expect(moderate.style.color).toBe("");
    expect(within(moderate.closest("td")!).queryByTestId("delay-marker")).toBeNull();
  });
});

describe("ReportTable route delay list", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("puts each route's median and 90th percentile beside its average while statistics are asked for", () => {
    mockRoutes([]);
    renderTable([["33101", null, 3.4, 2.9, 7.6, 120]], "route_delay", { showStatistics: true });
    const headers = screen.getAllByRole("columnheader").map((h) => h.textContent ?? "");
    expect(headers.some((h) => h.startsWith("Median"))).toBe(true);
    expect(headers.some((h) => h.startsWith("90th percentile"))).toBe(true);
    expect(screen.getByText("2.9")).toBeInTheDocument();
    expect(screen.getByText("7.6")).toBeInTheDocument();
    cleanup();
    renderTable([["33101", null, 3.4, 2.9, 7.6, 120]], "route_delay", { showStatistics: false });
    expect(screen.getByText("3.4")).toBeInTheDocument();
    expect(screen.queryByText("2.9")).toBeNull();
    expect(screen.queryByText("7.6")).toBeNull();
  });
});

describe("ReportTable thinly observed rows", () => {
  beforeEach(() => mockRoutes([]));
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("marks a row observed fewer times than the reliable floor with a few-data badge", () => {
    renderTable([tableRow("SPARSE", 9.1, { samples: 30 }), tableRow("SOLID", 2.0, { samples: 150 })], "route_table", {
      minSamples: 100,
    });
    const [sparseRow, solidRow] = screen.getAllByRole("row").slice(1);
    expect(within(sparseRow).getByText("few data")).toHaveClass("caveat-badge");
    expect(within(solidRow).queryByText("few data")).not.toBeInTheDocument();
  });

  it("keeps the few-data badge in view on the sorted figure while the observation count is hidden", () => {
    renderTable([tableRow("SPARSE", 9.1, { samples: 30 }), tableRow("SOLID", 2.0, { samples: 150 })], "route_table", {
      minSamples: 100,
      sortBy: "on_time",
      showStatistics: false,
    });
    const [sparseRow, solidRow] = screen.getAllByRole("row").slice(1);
    const badge = within(sparseRow).getByText("few data");
    expect(badge.closest("td")).toHaveClass("report-cell--basis");
    expect(within(solidRow).queryByText("few data")).not.toBeInTheDocument();
  });

  // A right-aligned column lines its figures up on their last character,
  // which a badge after the figure would push out of line.
  it("puts a right-aligned cell's badge before its figure", () => {
    renderTable([tableRow("SPARSE", 4.0, { onTime: 50.0, samples: 30, wide: true, margin: 9.4 })], "route_table", {
      minSamples: 100,
      sortBy: "on_time",
    });
    const [row] = screen.getAllByRole("row").slice(1);
    for (const [mark, figure] of [
      ["wide margin", "50.0%"],
      ["few data", "30"],
    ]) {
      const text = within(row).getByText(mark).closest("td")!.textContent!;
      expect(text.indexOf(mark)).toBeGreaterThanOrEqual(0);
      expect(text.indexOf(mark)).toBeLessThan(text.indexOf(figure));
    }
  });

  it("marks nothing when the report states no floor", () => {
    renderTable([tableRow("SPARSE", 9.1, { samples: 30 })]);
    expect(screen.queryByText("few data")).not.toBeInTheDocument();
  });
});

describe("ReportTable statistics columns", () => {
  beforeEach(() => mockRoutes([]));
  afterEach(() => vi.restoreAllMocks());

  const headers = () => screen.getAllByRole("columnheader").map((h) => h.textContent);

  it("leaves the Routes table's observation count out unless statistics are asked for", () => {
    const row = tableRow("A", 6.0, { samples: 150 });
    renderTable([row], "route_table", { showStatistics: false });
    expect(headers()).not.toContain("Observations");
    expect(screen.queryByText("150")).toBeNull();
    cleanup();
    renderTable([row], "route_table", { showStatistics: true });
    expect(headers()).toContain("Observations");
  });

  // Each average on the route delay list is read against how much data it
  // rests on, so the count stays in view with the spreads hidden.
  it("keeps the route delay list's observation count with statistics hidden", () => {
    renderTable([["A", "土日祝", 4.2, 3.9, 7.1, 150]], "route_delay", { showStatistics: false }); // i18n-ignore: query contract
    expect(headers()).toEqual(["#", "Route", "Avg (min)", "Observations"]);
    expect(screen.getByText("150")).toBeInTheDocument();
  });

  it("moves an unsorted thin row's few-data badge onto its first figure while the count is hidden", () => {
    renderTable([tableRow("THIN", 4.2, { samples: 40 }), tableRow("SOLID", 3.1, { samples: 150 })], "route_table", {
      showStatistics: false,
      minSamples: 100,
    });
    const [thin, solid] = screen.getAllByRole("row").slice(1);
    expect(within(within(thin).getAllByRole("cell")[2]).getByText("few data")).toHaveClass("caveat-badge");
    expect(within(solid).queryByText("few data")).toBeNull();
  });

  it("keeps the wide-margin mark on the on-time rate with statistics hidden", () => {
    renderTable([tableRow("A", 6.0, { onTime: 50.0, wide: true, margin: 7.3 })], "route_table", { showStatistics: false });
    expect(screen.getByText("wide margin")).toBeInTheDocument();
  });
});

describe("ReportTable sorted by one figure", () => {
  beforeEach(() => mockRoutes([]));
  afterEach(() => vi.restoreAllMocks());

  it("sets the sorted column apart: its header says the order, its figures carry the weight and the only bar", () => {
    renderTable([tableRow("A", 6.0, { share: 40.0 }), tableRow("B", 3.0, { share: 20.0 })], "route_table", {
      sortBy: "late5_share",
      sortDirection: "descending",
    });
    const header = screen.getByRole("columnheader", { name: "Share over 5 min" });
    expect(header).toHaveAttribute("aria-sort", "descending");
    expect(screen.getByRole("columnheader", { name: "Avg (min)" })).not.toHaveAttribute("aria-sort");
    expect(screen.getByText("40.0%").closest("td")).toHaveClass("report-cell--basis");
    expect(screen.getByText("6.0").closest("td")).not.toHaveClass("report-cell--basis");
    expect(screen.getAllByTestId("bar-track")).toHaveLength(2);
    expect(screen.getByText("40.0%").closest("td")).toContainElement(screen.getAllByTestId("bar-track")[0]);
  });

  it("keeps every header on one line", () => {
    renderTable([tableRow("A", 6.0)], "route_table", { sortBy: "avg" });
    for (const header of screen.getAllByRole("columnheader")) expect(header.style.whiteSpace).toBe("nowrap");
  });

  // Most of a busy agency's routes average past the severe threshold, so a
  // marker on each flags nothing.
  it("marks no row of the Routes table as severe", () => {
    renderTable([tableRow("A", 9.0), tableRow("B", 6.0)], "route_table", { sortBy: "avg" });
    expect(screen.queryByTestId("delay-marker")).toBeNull();
  });

  it("draws every bar in one neutral ink, whatever delay it shows", () => {
    renderTable([tableRow("A", 1.46), tableRow("B", 9.0)], "route_table", { sortBy: "avg" });
    const fills = screen.getAllByTestId("bar-track").map((track) => (track.firstElementChild as HTMLElement).style.background);
    expect(fills).toHaveLength(2);
    expect(new Set(fills)).toEqual(new Set(["var(--trend-neutral)"]));
  });

  it("draws a share bar in the same neutral ink as a delay bar", () => {
    renderTable([tableRow("A", 1.46, { share: 5 }), tableRow("B", 9.0, { share: 40 })], "route_table", { sortBy: "late5_share" });
    const fills = screen.getAllByTestId("bar-track").map((track) => (track.firstElementChild as HTMLElement).style.background);
    expect(fills).toHaveLength(2);
    expect(new Set(fills)).toEqual(new Set(["var(--trend-neutral)"]));
  });
});
