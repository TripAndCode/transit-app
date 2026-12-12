import type { ReactNode } from "react";
import { beforeEach, describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import {
  LEGACY_REDIRECTS_REMOVE_AFTER,
  RedirectAnalysisLens,
  RedirectForecast,
  RedirectNetworkToAgencyNetwork,
  RedirectReportType,
  RedirectSaved,
  RedirectTo,
  RedirectWhere,
} from "./legacyRedirects";
import { retiredReportSearch } from "./retiredReports";

function Target({ label }: { label: string }) {
  return <div>{label}</div>;
}

function go(path: string, element: ReactNode, from: string, targetPath: string) {
  const router = createMemoryRouter(
    [
      { path, element },
      { path: targetPath, element: <Target label="landed" /> },
    ],
    { initialEntries: [from] },
  );
  render(<RouterProvider router={router} />);
  expect(screen.getByText("landed")).toBeInTheDocument();
  expect(router.state.historyAction).toBe("REPLACE");
  const { pathname, search } = router.state.location;
  return { pathname, params: new URLSearchParams(search) };
}

const LENS = "agencies/:agencyId/analysis/:lens";

describe("legacy redirects", () => {
  it.each(["operations", "overview", "map"])("sends /%s to live with its filters", (seg) => {
    const loc = go(`agencies/:agencyId/${seg}`, <RedirectTo dest="live" />, `/agencies/9/${seg}?routes=50`, "agencies/:agencyId/live");
    expect(loc.pathname).toBe("/agencies/9/live");
    expect(loc.params.toString()).toBe("routes=50");
  });

  it("sends period-overview to pulse", () => {
    const loc = go(
      "agencies/:agencyId/period-overview",
      <RedirectTo dest="pulse" />,
      "/agencies/9/period-overview?from=2026-09-01",
      "agencies/:agencyId/pulse",
    );
    expect(loc.pathname).toBe("/agencies/9/pulse");
    expect(loc.params.toString()).toBe("from=2026-09-01");
  });

  it("sends the where lens with one route to that route's dossier, dropping routes", () => {
    const loc = go(
      LENS,
      <RedirectAnalysisLens />,
      "/agencies/9/analysis/where?routes=50&sub_tab=marey&from=2026-09-01",
      "agencies/:agencyId/routes/:routeCode",
    );
    expect(loc.pathname).toBe("/agencies/9/routes/50");
    expect(loc.params.has("tab")).toBe(false);
    expect(loc.params.get("sub_tab")).toBe("marey");
    expect(loc.params.get("from")).toBe("2026-09-01");
    expect(loc.params.has("routes")).toBe(false);
  });

  it("sends the where lens with several routes to the Routes list, keeping them", () => {
    const loc = go(LENS, <RedirectAnalysisLens />, "/agencies/9/analysis/where?routes=50,51", "agencies/:agencyId/routes");
    expect(loc.pathname).toBe("/agencies/9/routes");
    expect(loc.params.get("routes")).toBe("50,51");
  });

  it("sends route-analysis with one route to that route's dossier", () => {
    const loc = go(
      "agencies/:agencyId/route-analysis",
      <RedirectWhere />,
      "/agencies/9/route-analysis?routes=50",
      "agencies/:agencyId/routes/:routeCode",
    );
    expect(loc.pathname).toBe("/agencies/9/routes/50");
    expect(loc.params.toString()).toBe("");
  });

  it("sends route-analysis without a route to the Routes list", () => {
    const loc = go("agencies/:agencyId/route-analysis", <RedirectWhere />, "/agencies/9/route-analysis", "agencies/:agencyId/routes");
    expect(loc.pathname).toBe("/agencies/9/routes");
  });

  it.each([
    ["when", "time"],
    ["why", "why"],
    ["overview", "pulse"],
    ["predict", "pulse"],
    ["banana", "pulse"],
  ])("sends the %s lens to %s with its filters", (lens, dest) => {
    const loc = go(LENS, <RedirectAnalysisLens />, `/agencies/9/analysis/${lens}?from=2026-09-01`, `agencies/:agencyId/${dest}`);
    expect(loc.pathname).toBe(`/agencies/9/${dest}`);
    expect(loc.params.toString()).toBe("from=2026-09-01");
  });

  it("sends the rider lens to Routes sorted by on-time", () => {
    const loc = go(LENS, <RedirectAnalysisLens />, "/agencies/9/analysis/rider?from=2026-09-01", "agencies/:agencyId/routes");
    expect(loc.pathname).toBe("/agencies/9/routes");
    expect(loc.params.get("sort")).toBe("on_time");
    expect(loc.params.get("from")).toBe("2026-09-01");
  });

  it("sends the compare lens in agencies mode to Compare by agencies", () => {
    const loc = go(
      LENS,
      <RedirectAnalysisLens />,
      "/agencies/9/analysis/compare?mode=agencies&from=2026-09-01",
      "agencies/:agencyId/compare",
    );
    expect(loc.pathname).toBe("/agencies/9/compare");
    expect(loc.params.get("by")).toBe("agencies");
    expect(loc.params.has("mode")).toBe(false);
    expect(loc.params.get("from")).toBe("2026-09-01");
  });

  it("sends the compare lens otherwise to Compare by periods", () => {
    const loc = go(LENS, <RedirectAnalysisLens />, "/agencies/9/analysis/compare", "agencies/:agencyId/compare");
    expect(loc.params.get("by")).toBe("periods");
  });

  it("sends an analysis/:reportType bookmark to the screen hosting it", () => {
    const loc = go(LENS, <RedirectAnalysisLens />, "/agencies/9/analysis/dwell_run?routes=50", "agencies/:agencyId/why");
    expect(loc.pathname).toBe("/agencies/9/why");
    expect(loc.params.has("report")).toBe(false);
    expect(loc.params.get("routes")).toBe("50");
  });

  it.each([
    ["ranking", { sort: "avg" }],
    ["ranking_best", { sort: "avg", order: "best" }],
    ["worst_5min", { sort: "late5_count" }],
  ])("sends an analysis/%s bookmark to the Routes table sorted as that list was", (report, expected) => {
    const loc = go(LENS, <RedirectAnalysisLens />, `/agencies/9/analysis/${report}?routes=50`, "agencies/:agencyId/routes");
    expect(loc.pathname).toBe("/agencies/9/routes");
    expect(Object.fromEntries(loc.params)).toEqual({ routes: "50", ...expected });
  });

  it("keeps an on-time bookmark's order, so it opens on the same end of the list", () => {
    const loc = go(LENS, <RedirectAnalysisLens />, "/agencies/9/analysis/on_time?order=best", "agencies/:agencyId/routes");
    expect(Object.fromEntries(loc.params)).toEqual({ order: "best", sort: "on_time" });
  });

  it("drops an order left over beside a list that had none, so the ranking opens worst first", () => {
    const loc = go(LENS, <RedirectAnalysisLens />, "/agencies/9/analysis/ranking?order=best", "agencies/:agencyId/routes");
    expect(Object.fromEntries(loc.params)).toEqual({ sort: "avg" });
  });

  it("sends reports/:reportType to its Reports document", () => {
    const loc = go(
      "agencies/:agencyId/reports/:reportType",
      <RedirectReportType />,
      "/agencies/9/reports/delay_certificate?from=2026-09-01",
      "agencies/:agencyId/reports",
    );
    expect(loc.pathname).toBe("/agencies/9/reports");
    expect(loc.params.get("doc")).toBe("certificate");
    expect(loc.params.get("from")).toBe("2026-09-01");
  });

  it.each([
    ["?view=saved&from=2026-09-01", { doc: "saved", from: "2026-09-01" }],
    ["?view=reports", { doc: "council" }],
    ["?report=delay_certificate", { doc: "certificate" }],
    ["", {}],
  ])("sends saved%s to Reports with its document", (search, expected) => {
    const loc = go("agencies/:agencyId/saved", <RedirectSaved />, `/agencies/9/saved${search}`, "agencies/:agencyId/reports");
    expect(loc.pathname).toBe("/agencies/9/reports");
    expect(Object.fromEntries(loc.params)).toEqual(expected);
  });

  it("sends forecast to Time's route forecast", () => {
    const loc = go("agencies/:agencyId/forecast", <RedirectForecast />, "/agencies/9/forecast?routes=50", "agencies/:agencyId/time");
    expect(loc.pathname).toBe("/agencies/9/time");
    expect(loc.params.get("report")).toBe("route_forecast");
    expect(loc.params.get("routes")).toBe("50");
  });

  it("sends the agency network page to Compare by agencies", () => {
    const loc = go(
      "agencies/:agencyId/network",
      <RedirectTo dest="compare" extra={{ by: "agencies" }} />,
      "/agencies/9/network?from=2026-09-01",
      "agencies/:agencyId/compare",
    );
    expect(loc.pathname).toBe("/agencies/9/compare");
    expect(loc.params.get("by")).toBe("agencies");
    expect(loc.params.get("from")).toBe("2026-09-01");
  });
});

describe("RedirectNetworkToAgencyNetwork", () => {
  beforeEach(() => localStorage.clear());

  it("redirects to the last-selected agency's Compare by agencies, preserving the query string", () => {
    localStorage.setItem("transit.lastAgency", "8");
    const router = createMemoryRouter(
      [
        { path: "network", element: <RedirectNetworkToAgencyNetwork /> },
        { path: "agencies/:agencyId/compare", element: <Target label="agency-network" /> },
      ],
      { initialEntries: ["/network?from=2026-06-07&to=2026-06-10"] },
    );
    render(<RouterProvider router={router} />);
    expect(screen.getByText("agency-network")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/agencies/8/compare");
    const params = new URLSearchParams(router.state.location.search);
    expect(params.get("by")).toBe("agencies");
    expect(params.get("from")).toBe("2026-06-07");
    expect(params.get("to")).toBe("2026-06-10");
    expect(router.state.historyAction).toBe("REPLACE");
  });

  it("redirects to / when no agency was ever selected", () => {
    const router = createMemoryRouter(
      [
        { path: "network", element: <RedirectNetworkToAgencyNetwork /> },
        { path: "/", element: <Target label="root" /> },
      ],
      { initialEntries: ["/network"] },
    );
    render(<RouterProvider router={router} />);
    expect(screen.getByText("root")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
  });
});


describe("retired day-type route lists", () => {
  // A retired list read every day of its timetable whatever the day-of-week
  // filter said, so the link's dow goes and its timetable becomes the filter.
  it.each([
    ["dow_weekday", "平日"],
    ["dow_weekend", "土日祝"],
  ])("opens %s's link as the route delay list on its timetable", (retired, service) => {
    const params = new URLSearchParams(
      retiredReportSearch(`?report=${retired}&dow=weekend&service=日祝&from=2026-09-01&routes=5`) ?? "",
    );
    expect(params.get("report")).toBe("route_delay");
    expect(params.get("service")).toBe(service);
    expect(params.has("dow")).toBe(false);
    expect(params.get("from")).toBe("2026-09-01");
    expect(params.get("routes")).toBe("5");
  });

  it.each(["?report=trend&dow=weekend", "", "?report=constructor"])("leaves %j alone", (search) => {
    expect(retiredReportSearch(search)).toBeNull();
  });

  it("sends a retired list's report path to Time's route delay list", () => {
    const loc = go(
      "agencies/:agencyId/reports/:reportType",
      <RedirectReportType />,
      "/agencies/9/reports/dow_weekend?dow=weekday&from=2026-09-01",
      "agencies/:agencyId/time",
    );
    expect(loc.pathname).toBe("/agencies/9/time");
    expect(loc.params.get("report")).toBe("route_delay");
    expect(loc.params.get("service")).toBe("土日祝");
    expect(loc.params.has("dow")).toBe(false);
    expect(loc.params.get("from")).toBe("2026-09-01");
  });

  it("sends a retired list's analysis lens to Time's route delay list", () => {
    const loc = go(LENS, <RedirectAnalysisLens />, "/agencies/9/analysis/dow_weekday?routes=5", "agencies/:agencyId/time");
    expect(loc.pathname).toBe("/agencies/9/time");
    expect(loc.params.get("report")).toBe("route_delay");
    expect(loc.params.get("service")).toBe("平日");
    expect(loc.params.get("routes")).toBe("5");
  });
});

describe("legacy redirect removal date", () => {
  it("is a real calendar date", () => {
    const d = LEGACY_REDIRECTS_REMOVE_AFTER;
    expect(d).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(new Date(`${d}T00:00:00Z`).toISOString().slice(0, 10)).toBe(d);
  });

  // Runs only where RUN_DEADLINES=1 (the scheduled workflow), so reaching the
  // date never fails a pull request's checks.
  it.runIf(process.env.RUN_DEADLINES === "1")(
    "has not passed: delete this file, its routes in main.tsx and the date once it has",
    () => {
      const today = new Date().toISOString().slice(0, 10);
      expect(
        today <= LEGACY_REDIRECTS_REMOVE_AFTER,
        `The legacy redirects were due for removal after ${LEGACY_REDIRECTS_REMOVE_AFTER}. ` +
          "Delete frontend/src/routes/legacyRedirects.tsx, retiredReports.ts, this test, the routes that mount " +
          "them in main.tsx and the retired-report redirect in TimeTab.tsx.",
      ).toBe(true);
    },
  );
});
