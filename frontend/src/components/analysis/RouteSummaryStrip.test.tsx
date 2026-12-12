import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import * as hooks from "../../api/hooks";
import { SCOPE_EXTRAS_NONE, type Scope } from "../../api/scope";
import type { RouteReference, RouteReferences } from "../../api/types";
import { RouteSummaryStrip } from "./RouteSummaryStrip";

const CTX: Scope = {
  ...SCOPE_EXTRAS_NONE, from: "2026-09-24", to: "2026-10-23", dow: "all", time_band: "all", service: "all", routes: ["R"],
};
const DEFINITION = {
  preset: null, early_tolerance_sec: null, late_tolerance_sec: 60, early_departure_sec: null, exclusion_threshold_sec: 7200,
  measurement_point: "all_stops_all_observations", dedup_rule: "latest_observation_per_stop_event",
  method_version: "2026.11.0", source: "aggregates", built_at: null, value_basis: "feed_prediction",
  timetable_versions: null,
  source_mix: null,
};

/** Each list as the API returns it: whole unless `rowsTotal` names a larger
 *  total for its type. */
function reports(
  byType: Record<string, unknown[]>,
  { pending = [], failed = [], reference = null, rowsTotal = {} }: {
    pending?: string[]; failed?: string[]; reference?: RouteReferences | null; rowsTotal?: Record<string, number | null>;
  } = {},
) {
  return vi.spyOn(hooks, "useReport").mockImplementation((_id, type) => {
    if (pending.includes(type ?? "")) return { data: undefined, isPending: true } as never;
    if (failed.includes(type ?? "")) return { data: undefined, isPending: false, isError: true } as never;
    const rows = byType[type ?? ""] ?? [];
    return {
      data: {
        report_type: type,
        rows,
        rows_total: type && type in rowsTotal ? rowsTotal[type] : rows.length,
        definition: DEFINITION,
        ctx: { from: CTX.from, to: CTX.to, dow: "all", time_band: "all" },
        ...(type === "on_time" ? { reference } : null),
      },
      isPending: false,
    } as never;
  });
}

/** The 90 days before the page's 2026-09-24 start, route R's figures over
 *  them as `route` gives them. */
function reference(route: Partial<RouteReference>): RouteReferences {
  return {
    samples: 400_000, window_from: "2026-06-26", window_to: "2026-09-23", days: 90, days_selected: 90,
    days_collected: 90, min_days: 72, min_samples: 100, reason: null,
    routes: { R: { on_time_pct: null, avg_min: null, late5_pct: null, samples: 400_000, reason: null, ...route } },
  };
}

const FIGURES = {
  ranking: [["A", null, "5.1", "4", "9", 500], ["R", null, "3.06", "2", "8", 143516]],
  on_time: [["R", null, "49.0", "3.06", 143516, false, 0.3]],
  worst_5min: [["R", null, 26192, "3.06", 143516]],
};

/** Three ranked routes, R the most delayed and the least on time. */
const TOP = {
  ranking: [["R", null, "6.8", "5", "12", 1200], ["A", null, "3.0", "2", "7", 900], ["B", null, "1.0", "1", "3", 800]],
  on_time: [
    ["R", null, "41.7", "6.8", 1200, false, 0.3],
    ["A", null, "60.0", "3.0", 900, false, 0.3],
    ["B", null, "80.0", "1.0", 800, false, 0.3],
  ],
  worst_5min: [["R", null, 700, "6.8", 1200]],
};

/** R observed too rarely for the ranking or the on-time list: only the
 *  over-5-minute list names it. */
const WORST_ONLY = {
  ranking: [["A", null, "5.1", "4", "9", 500]],
  on_time: [["A", null, "60.0", "5.1", 500, false, 0.3]],
  worst_5min: [["A", null, 90, "5.1", 500], ["R", null, 3, "-0.3", 15]],
};

/** R observed too rarely to rank: only the on-time list names it. */
const UNRANKED = { on_time: [["R", null, "80.0", "0.5", 60, true, 9]] };

function agencies(data: { agency_id: number; agency_name: string }[] | undefined) {
  vi.spyOn(hooks, "useAgencies").mockReturnValue({ data, isPending: data == null } as never);
}

function render() {
  renderWithProviders(<MemoryRouter><RouteSummaryStrip agencyId={8} route="R" ctx={CTX} /></MemoryRouter>);
  return screen.getByRole("region", { name: "This route at a glance" });
}

function sentence(strip: HTMLElement) {
  return strip.querySelector(".route-summary__sentence");
}

describe("RouteSummaryStrip", () => {
  beforeEach(() => agencies([{ agency_id: 3, agency_name: "Elsewhere" }, { agency_id: 8, agency_name: "Aomori City Bus" }]));
  afterEach(() => vi.restoreAllMocks());

  it("states the route's figures as the agency's route lists do", () => {
    const useReport = reports(FIGURES, { rowsTotal: { ranking: 174 } });
    const strip = render();
    expect(strip).toHaveTextContent("Mean delay3.1 minNo. 2 of 174 routes, most delayed first");
    expect(strip).toHaveTextContent("On time49.0%");
    expect(strip).toHaveTextContent("Over 5 min late18.3%26,192 departures");
    expect(strip).toHaveTextContent("On time = no more than 1 min late (early departures count as on time).");
    // A rank is a place among every route, so the lists are the agency's own.
    for (const call of useReport.mock.calls) expect(call[2].routes).toEqual([]);
  });

  it("opens on a sentence that places the most delayed route first among the agency's routes", () => {
    reports(TOP);
    const strip = render();
    expect(sentence(strip)).toHaveTextContent(
      "Over the period this route's mean delay was 6.8 min, the most delayed of Aomori City Bus's 3 routes. " +
        "Its on-time rate, 41.7%, is the lowest of the 3 routes. 58.3% of departures ran more than 5 minutes late.",
    );
    expect(within(strip).getAllByRole("definition")[1]).toHaveTextContent("41.7%Lowest of 3 routes");
  });

  it("names a route's places by delay and by on-time rate when it is first in neither", () => {
    reports({ ...FIGURES, on_time: [["A", null, "40.0", "5.1", 500, false, 0.3], ...FIGURES.on_time] });
    const strip = render();
    expect(sentence(strip)).toHaveTextContent(
      "Over the period this route's mean delay was 3.1 min, No. 2 of Aomori City Bus's 2 routes, most delayed first. " +
        "Its on-time rate is 49.0%, No. 2 of 2, lowest first. 18.3% of departures ran more than 5 minutes late.",
    );
    expect(within(strip).getAllByRole("definition")[1]).toHaveTextContent("49.0%No. 2 of 2 routes, lowest first");
  });

  it("gives no on-time place when the ranking it would count against is cut", () => {
    reports(FIGURES, { rowsTotal: { ranking: 174 } });
    const text = sentence(render())!.textContent;
    expect(text).toContain("No. 2 of Aomori City Bus's 174 routes, most delayed first.");
    expect(text).toContain("Its on-time rate is 49.0%.");
  });

  it("says a route observed too rarely to rank is not ranked", () => {
    reports(UNRANKED);
    const strip = render();
    expect(sentence(strip)).toHaveTextContent(
      "Over the period this route's mean delay was 0.5 min. It is not ranked: too few observations. " +
        "Its on-time rate is 80.0%. 0.0% of departures ran more than 5 minutes late.",
    );
    expect(strip).toHaveTextContent("Mean delay0.5 minNot ranked: too few observations");
    expect(strip).toHaveTextContent("Over 5 min late0.0%0 departures");
    expect(strip).not.toHaveTextContent("Median delay");
  });

  it("says nothing of a rank when the ranking is cut before it could name the route", () => {
    reports({ ...UNRANKED, ranking: [["A", null, "5.1", "4", "9", 500]] }, { rowsTotal: { ranking: 174 } });
    const strip = render();
    expect(sentence(strip)!.textContent).toMatch(/^Over the period this route's mean delay was 0\.5 min\. Its on-time rate is 80\.0%\./);
    expect(strip).not.toHaveTextContent("Not ranked");
  });

  it("shows five figures, the median with its top tenth and the observations with their period", () => {
    reports(FIGURES);
    const strip = render();
    expect(within(strip).getAllByRole("term").map((dt) => dt.textContent)).toEqual([
      "Mean delay", "On time", "Over 5 min late", "Median delay", "Observations",
    ]);
    expect(strip).toHaveTextContent("Median delay2.0 minOne departure in ten: 8.0 min or more");
    expect(strip).toHaveTextContent("Observations143,516Sep 24 – Oct 23");
  });

  it("prints a mean below zero with its sign", () => {
    reports({ ranking: [["A", null, "5.1", "4", "9", 500], ["R", null, "-0.3", "0", "1", 900]] });
    expect(render()).toHaveTextContent("Mean delay-0.3 min");
  });

  it("names the only ranked route as such rather than as first of one", () => {
    reports({ ranking: [["R", null, "3.06", "2", "8", 143516]], on_time: FIGURES.on_time, worst_5min: FIGURES.worst_5min });
    const strip = render();
    expect(sentence(strip)).toHaveTextContent(
      "Over the period this route's mean delay was 3.1 min; it is Aomori City Bus's only ranked route. " +
        "Its on-time rate is 49.0%.",
    );
    expect(strip).toHaveTextContent("Mean delay3.1 minThe only ranked route");
    expect(within(strip).getAllByRole("definition")[1]).toHaveTextContent(/^49\.0%$/);
  });

  it("calls the agency the agency while its name is not known", () => {
    agencies(undefined);
    reports(TOP);
    expect(sentence(render())).toHaveTextContent("the most delayed of the agency's 3 routes.");
  });

  it("shows no share of all lateness and asks for no overview", () => {
    const useOverviewSummary = vi.spyOn(hooks, "useOverviewSummary");
    reports(FIGURES);
    expect(render()).not.toHaveTextContent("Share of all lateness");
    expect(useOverviewSummary).not.toHaveBeenCalled();
  });

  it("links to this route's time-of-day and why pages", () => {
    reports({});
    const strip = render();
    expect(within(strip).getByRole("link", { name: "This route by time of day →" })).toHaveAttribute(
      "href", expect.stringMatching(/^\/agencies\/8\/time\?.*report=trend/),
    );
    expect(within(strip).getByRole("link", { name: "This route by time of day →" }).getAttribute("href")).toContain("routes=R");
    expect(within(strip).getByRole("link", { name: "Why this route runs late →" })).toHaveAttribute(
      "href", expect.stringMatching(/^\/agencies\/8\/why\?.*routes=R/),
    );
  });

  it("says a route no list names is not in the route lists", () => {
    reports({});
    const strip = render();
    expect(strip).toHaveTextContent("Mean delay—Not in the route lists: too few observations, or left out of them");
    expect(sentence(strip)).toBeNull();
  });

  it("does not call a route unlisted when a list it is missing from is cut", () => {
    reports({ ranking: [["A", null, "5.1", "4", "9", 500]] }, { rowsTotal: { ranking: 600 } });
    const strip = render();
    expect(strip).toHaveTextContent("Mean delay—");
    expect(strip).not.toHaveTextContent("Not in the route lists");
  });

  it("does not call a route unlisted when a list could not be read", () => {
    reports({}, { failed: ["worst_5min"] });
    const strip = render();
    expect(strip).toHaveTextContent("Mean delay—");
    expect(strip).not.toHaveTextContent("Not in the route lists");
  });

  it("waits for the over-5-minute list before saying a route only it names is in no list", () => {
    reports(WORST_ONLY, { pending: ["worst_5min"] });
    const strip = render();
    expect(strip).toHaveTextContent("Mean delay…");
    expect(strip).not.toHaveTextContent("Not in the route lists");
  });

  it("says a route only the over-5-minute list names, running early, is not ranked", () => {
    reports(WORST_ONLY);
    const strip = render();
    expect(sentence(strip)!.textContent).toMatch(
      /^Over the period this route's mean delay was -0\.3 min\. It is not ranked: too few observations\./,
    );
    expect(strip).toHaveTextContent("Mean delay-0.3 minNot ranked: too few observations");
  });

  it("waits for the ranking before saying anything about a rank", () => {
    reports({ on_time: FIGURES.on_time }, { pending: ["ranking"] });
    const strip = render();
    expect(strip).toHaveTextContent("Mean delay…");
    expect(strip).not.toHaveTextContent("Not ranked");
    expect(sentence(strip)).toBeNull();
  });

  it("names the route's own past 90 days beside its mean delay and on-time rate, judged against each", () => {
    reports(FIGURES, { reference: reference({ on_time_pct: 45.0, avg_min: 2.5 }) });
    const strip = render();
    const [avg, onTime] = within(strip).getAllByRole("definition");
    expect(avg).toHaveTextContent(/Past 90 days \(.+\): average delay 2\.5 min\s*↑Worse than the past 90 days$/);
    expect(onTime).toHaveTextContent(/^49\.0%Past 90 days \(.+\): on time 45\.0%\s*↓Better than the past 90 days/);
    expect(within(onTime).getByText("Better than the past 90 days")).toHaveClass("reference-chip");
    // The rules' popover is offered once, beside the on-time rate.
    expect(within(onTime).getAllByRole("button")).toHaveLength(1);
    expect(within(avg).queryByRole("button")).not.toBeInTheDocument();
  });

  it("names the route's past 90 days beside its over-5-minute share too, judged against it", () => {
    reports(FIGURES, { reference: reference({ on_time_pct: 45.0, avg_min: 2.5, late5_pct: 12.04 }) });
    const [, , late5] = within(render()).getAllByRole("definition");
    expect(late5).toHaveTextContent(/^18\.3%26,192 departuresPast 90 days \(.+\): over 5 min late 12\.0%\s*↑Worse than the past 90 days$/);
    expect(within(late5).getByText("Worse than the past 90 days")).toHaveClass("reference-chip");
    expect(within(late5).queryByRole("button")).not.toBeInTheDocument();
  });

  it("says once, under the on-time rate, why the route has no past 90 days to compare with", () => {
    reports(FIGURES, { reference: reference({ samples: 90, reason: "insufficient_samples" }) });
    const strip = render();
    expect(within(strip).getAllByText(/only 90 observations, short of the 100 needed for a usual level/)).toHaveLength(1);
    const [, onTime] = within(strip).getAllByRole("definition");
    expect(onTime).toHaveTextContent(/only 90 observations/);
    expect(within(strip).queryByText(/(Better|Worse) than the past 90 days|About the same as/)).not.toBeInTheDocument();
  });

  it("names no past 90 days for a route the reference does not list", () => {
    reports(FIGURES, { reference: { ...reference({}), routes: {} } });
    expect(render()).not.toHaveTextContent(/past 90 days/i);
  });
});
