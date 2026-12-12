import { useEffect } from "react";
import { SCOPE_EXTRAS_NONE } from "../../api/scope";
import { beforeEach, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ReportsHomeTab } from "../../tabs/ReportsHomeTab";
import { RouteAnalysisTab } from "../../tabs/RouteAnalysisTab";
import { readAnalyses } from "./savedAnalyses";
import { downloadCsv } from "./csv";
import { useReport, useRouteShape } from "../../api/hooks";

// Real timers and pointer-events checks make every click here wait out
// userEvent's default per-action delay -- across the number of interactions
// in this file that adds up to real wall-clock time, tipping into vitest's
// per-test timeout under load. None of these tests assert on pointer-events
// CSS, so both are safe to disable.
function setupUser() {
  return userEvent.setup({ delay: null, pointerEventsCheck: 0 });
}

const mapMounts = vi.fn();
const mapProps = vi.fn();
vi.mock("./AnalysisMap", () => ({
  AnalysisMap: (props: { height: number; visible: boolean }) => {
    mapProps(props);
    useEffect(() => { mapMounts(); }, []);
    return <div>Map</div>;
  },
}));
// StopChart/MareyDiagram/PeriodChart render real, non-trivial SVGs from the
// fixture data; no test here asserts on their contents (StopChart's stop
// data is checked via the CSV export instead), so mounting the real
// components only adds render cost without adding coverage.
vi.mock("./StopChart", () => ({
  StopChart: () => <div>StopChart</div>,
}));
vi.mock("../charts/MareyDiagram", () => ({
  MareyDiagram: () => <div>MareyDiagram</div>,
}));
vi.mock("./PeriodChart", () => ({
  PeriodChart: () => <div>PeriodChart</div>,
}));
// `buildCsv`/`csvText` stay real (pure, deterministic) -- only `downloadCsv`
// (which touches the DOM to trigger a file download) is replaced.
vi.mock("./csv", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./csv")>()),
  downloadCsv: vi.fn(),
}));
// The scope controls and the route screen ask useIsAdmin, which calls
// useSession -> a real apiGet("/api/me"). Unstubbed that fetch stays pending
// past the end of this file and destabilises whichever file vitest runs next,
// so it is settled here. Partial mock: everything else in api/auth stays real.
vi.mock("../../api/auth", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api/auth")>()),
  useSession: () => ({ data: null, isPending: false }),
}));
vi.mock("../../api/hooks", () => ({
  REPORT_ROWS_MAX: 500,
  useRoutes: () => ({ data: [
    { route_id: "a", route_code: "101", route_long_name: "Coast", route_short_name: "1", trip_headsigns: [] },
    { route_id: "b", route_code: "999", route_long_name: "Coast", route_short_name: "9", trip_headsigns: [] },
  ], isPending: false }),
  useAgencies: () => ({ data: [{ agency_id: 1, agency_name: "Test Agency" }] }),
  // RouteAnalysisTab's new time-distance tab reads this; the mock is complete,
  // so an omitted hook is `undefined` at call time rather than the real one.
  useRouteTrips: vi.fn(() => ({ data: { date: "2026-09-12", time_band: "morning", truncated: false, trips: [] }, isPending: false })),
  useRouteShape: vi.fn(() => ({ data: { route: "101", geometry: null, stops: [{ stop_id: "A", stop_sequence: 1, stop_name: "Station A", lon: 140, lat: 40, avg_min: 2, samples: 5 }] }, isPending: false })),
  useScopeSummary: vi.fn(() => ({ data: undefined })),
  useScopeCoverage: vi.fn(() => ({ data: undefined })),
  useOverviewSummary: vi.fn(() => ({ data: undefined, isPending: false })),
  usePerformanceStandards: vi.fn(() => ({ data: undefined, error: null, refetch: vi.fn() })),
  useReport: vi.fn((_id, type) => ({ data: type ? { report_type: type, definition: {}, rows: type === "trend" ? [{ days: [{ date: "2026-09-07", avg_min: 2, samples: 4 }] }] : [["101", null, 2, 1, 3, 4]] } : undefined, isPending: false })),
}));
const ctx = { ...SCOPE_EXTRAS_NONE, from: "2026-09-07", to: "2026-09-12", dow: "weekday" as const, time_band: "morning" as const, service: "all" as const, routes: ["101"] };
// Reports renders the scope bar, whose PresetMenu looks up stop names
// with a query (usePlaceLabels) -- so the tree needs a provider even though no
// test here asserts on a query.
function show(tab: "routes/101" | "reports", search = "") {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[`/agencies/1/${tab}?from=${ctx.from}&to=${ctx.to}&routes=101&dow=weekday&time_band=morning${search}`]}>
        <Routes><Route path="/agencies/:agencyId/routes/:routeCode" element={<RouteAnalysisTab />} /><Route path="/agencies/:agencyId/reports" element={<ReportsHomeTab />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
beforeEach(() => { localStorage.clear(); vi.clearAllMocks(); });
it("keeps pattern and period in exported observations", async () => {
  show("routes/101");
  const user = setupUser();
  await user.click(screen.getByRole("button", { name: "Export" }));
  await user.click(screen.getByRole("menuitem", { name: "CSV (.csv)" }));
  const rows = vi.mocked(downloadCsv).mock.calls[0][1];
  // Pattern: a per-row column. Period: consolidated into one `buildCsv`
  // metadata line (`scopeToQueryString`) instead of repeated on every row.
  expect(rows[1]).toEqual(expect.arrayContaining(["101", "Station A", 2, 5]));
  // The path the stops belong to, which the page lets the reader pick.
  expect(rows[0]).toContain("shape_id");
  const queryRow = rows.find((r) => r[0] === "query");
  expect(queryRow?.[1]).toContain("from=2026-09-07");
  expect(queryRow?.[1]).toContain("to=2026-09-12");
  expect(queryRow?.[1]).toContain("dow=weekday");
  expect(queryRow?.[1]).toContain("time_band=morning");
});
it("changing keito scopes both report queries and CSV to the selected code", async () => {
  // Driven through the scope bar: the routes condition opens the route
  // picker, ticks stage a draft, and Apply commits it.
  show("reports");
  const user = setupUser();
  await user.click(screen.getByRole("button", { name: /^Routes 1 ?Coast$/ }));
  let dialog = screen.getByRole("dialog", { name: "Routes" });
  // The picker labels routes by plate and line name, not code: "1 Coast" is
  // 101 and "9 Coast" is 999. The space is optional because
  // dom-accessibility-api trims each inline element's own text, dropping the
  // space between the plate and the line name, where browsers keep it.
  await user.click(within(dialog).getByRole("button", { name: /^1 ?Coast$/ })); // drop the initial 101
  await user.click(within(dialog).getByRole("button", { name: "Show all routes" }));
  expect(vi.mocked(useReport).mock.calls.at(-1)?.[2].routes).toEqual([]);
  await user.click(screen.getByRole("button", { name: "Routes All" }));
  dialog = screen.getByRole("dialog", { name: "Routes" });
  await user.click(within(dialog).getByRole("button", { name: /^9 ?Coast$/ }));
  await user.click(within(dialog).getByRole("button", { name: "Apply · 1 route" }));
  expect(vi.mocked(useReport).mock.calls.at(-1)?.[2].routes).toEqual(["999"]);
  await user.click(screen.getByRole("button", { name: "Export" }));
  await user.click(screen.getByRole("menuitem", { name: "CSV (.csv)" }));
  // The mocked ranking data itself never changes (it's a fixed fixture), so
  // "999" can only appear via the `buildCsv` query-string metadata line,
  // proving the export used the current ctx rather than a stale one.
  const cells = vi.mocked(downloadCsv).mock.calls[0][1].flat();
  expect(cells.some((cell) => typeof cell === "string" && cell.includes("999"))).toBe(true);
});
it("saved analyses stay agency-scoped and open with their original filters", async () => {
  const query = `routes=101&from=${ctx.from}&to=${ctx.to}&dow=weekday&time_band=morning`;
  localStorage.setItem("transit.savedAnalyses.v1", JSON.stringify([
    { id: "a", agencyId: 1, title: "Coast mornings", query: `${query}&compare=1`, savedAt: "2026-09-12T00:00:00Z" },
    { id: "b", agencyId: 8, title: "Other agency", query, savedAt: "2026-09-12T00:00:00Z" },
  ]));
  show("reports", "&doc=saved");
  expect(screen.queryByText("Other agency")).toBeNull();
  const href = screen.getByRole("link", { name: "Coast mornings" }).getAttribute("href")!;
  expect(href).toMatch(/^\/agencies\/1\/routes\/101\?/);
  expect(href).toContain("compare=1");
  await setupUser().click(screen.getByRole("button", { name: "Delete: Coast mornings" }));
  expect(readAnalyses()).toHaveLength(1);
  expect(readAnalyses()[0].agencyId).toBe(8);
});

it("the header export menu's CSV item exports the report data, not just the filter-metadata prefix", async () => {
  show("reports");
  const user = setupUser();
  // The header ExportMenu is the page's one export, and its CSV combines the
  // trend's days with the ranking's rows.
  await user.click(screen.getByRole("button", { name: "Export" }));
  await user.click(screen.getByRole("menuitem", { name: "CSV (.csv)" }));
  const payload = vi.mocked(downloadCsv).mock.calls.at(-1)![1];
  expect(payload.flat()).toContain("mean_departure_delay_minutes");
  expect(payload.flat()).toContain("median_minutes");
});

it("stages a route pick in the scope bar until Apply instead of querying mid-selection", async () => {
  // This screen renders only while exactly one route is selected, and moving
  // from one route to another passes through a state with both or neither,
  // so the routes control must not commit until Apply.
  show("routes/101");
  const user = setupUser();
  // The tab calls useRouteShape twice per render -- once for the period and
  // once for the comparison window, which passes null while compare is off --
  // so the last non-null argument is the route actually being requested.
  const lastRequestedRoute = () =>
    vi.mocked(useRouteShape).mock.calls.filter((c) => c[1] != null).at(-1)?.[1];
  expect(lastRequestedRoute()).toBe("101");

  const bar = screen.getByRole("region", { name: "What you're viewing" });
  await user.click(within(bar).getByRole("button", { name: /^Routes 1 ?Coast$/ }));
  const picker = screen.getByRole("dialog", { name: "Routes" });
  await user.click(within(picker).getByRole("checkbox", { name: "1 Coast" }));
  await user.click(within(picker).getByRole("checkbox", { name: "9 Coast" }));
  expect(lastRequestedRoute()).toBe("101");
  expect(screen.queryByText("Choose a route and service pattern")).toBeNull();

  await user.click(within(picker).getByRole("button", { name: /^Apply/ }));
  expect(lastRequestedRoute()).toBe("999");
});

it("keeps the route map mounted across tab switches instead of recreating its WebGL context", async () => {
  show("routes/101");
  const user = setupUser();
  await user.click(screen.getByRole("tab", { name: "Map" }));
  // The map is a lazy chunk behind a Suspense boundary, so its first mount
  // lands a tick after the click that reveals it.
  await waitFor(() => expect(mapMounts).toHaveBeenCalledTimes(1));
  expect(mapProps).toHaveBeenLastCalledWith(expect.objectContaining({ visible: true }));

  await user.click(screen.getByRole("tab", { name: "Along the route" }));
  expect(mapProps).toHaveBeenLastCalledWith(expect.objectContaining({ visible: false }));

  await user.click(screen.getByRole("tab", { name: "Map" }));
  expect(mapMounts).toHaveBeenCalledTimes(1);
  expect(mapProps).toHaveBeenLastCalledWith(expect.objectContaining({ visible: true }));
});

it("gives the route map a real height rather than leaving it at the collapsed default", async () => {
  show("routes/101");
  await setupUser().click(screen.getByRole("tab", { name: "Map" }));
  await waitFor(() => expect(mapProps).toHaveBeenLastCalledWith(expect.objectContaining({ height: 420 })));
});
