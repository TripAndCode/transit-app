import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, within } from "@testing-library/react";
import type { UseQueryResult } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import i18n from "../../i18n";
import * as experimentsApi from "./experimentsApi";
import type { ExperimentCell, ExperimentResponse } from "./experimentsApi";
import { ExperimentPage } from "./ExperimentPage";

function cell(overrides: Partial<ExperimentCell> = {}): ExperimentCell {
  return {
    samples: 420,
    days_observed: 7,
    shown: true,
    reason: "predicted_basis",
    on_time_pct: 95,
    on_time_ci_low: 92.5,
    on_time_ci_high: 96.8,
    on_time_ci_half_width: 2.2,
    avg_delay_min: 0.8,
    avg_delay_ci_low: 0.8,
    avg_delay_ci_high: 0.9,
    observed_trips: 420,
    coverage_planned_trips: 420,
    coverage_pct: 100,
    clamp_pct: 0,
    planned_trips: 420,
    plan_days: 7,
    planned_trips_per_day: 60,
    planned_reason: null,
    service_delivered_pct: null,
    service_delivered_ci_low: null,
    service_delivered_ci_high: null,
    service_delivered_reason: "feed_unverified",
    ...overrides,
  };
}

const WITHHELD = cell({
  samples: 7,
  shown: false,
  reason: "ci_wide",
  on_time_pct: null,
  on_time_ci_low: null,
  on_time_ci_high: null,
  on_time_ci_half_width: 17.7,
  avg_delay_min: null,
  avg_delay_ci_low: null,
  avg_delay_ci_high: null,
  planned_trips_per_day: 1,
});

const DIFF_NONE = { value: null, ci_low: null, ci_high: null, reason: "cross_operator" as const };

const RESPONSE: ExperimentResponse = {
  id: 4,
  name: "Feeder pilot",
  start_date: "2026-11-20",
  end_date: "2026-11-26",
  pre_days: 7,
  post_days: 7,
  preset: "standard_m1_p5",
  early_tolerance_sec: 60,
  late_tolerance_sec: 300,
  from_hour: 10,
  to_hour: 16,
  gap_threshold_min: 60,
  min_interval_days: 7,
  periods: [
    { key: "pre", from: "2026-11-13", to: "2026-11-19", requested_to: "2026-11-19", status: "ok", days: 7 },
    { key: "during", from: "2026-11-20", to: "2026-11-26", requested_to: "2026-11-26", status: "ok", days: 7 },
    { key: "post", from: "2026-11-27", to: "2026-12-05", requested_to: "2026-12-03", status: "not_started", days: 0 },
  ],
  operators: [
    {
      agency_id: 1,
      agency_name: "Bus Co",
      definition: null,
      footnotes: [],
      routes: [
        { route_code: "T", route_short_name: null, route_long_name: "Feeder", role: "treated", cells: { pre: cell(), during: cell({ on_time_pct: 97.5 }), post: null } },
      ],
    },
    {
      agency_id: 2,
      agency_name: "Tram Co",
      definition: null,
      footnotes: [],
      routes: [{ route_code: "X", route_short_name: "2", route_long_name: "Line 2", role: "control", cells: { pre: WITHHELD, during: WITHHELD, post: null } }],
    },
  ],
  pairs: [
    {
      treated: { agency_id: 1, route_code: "T" },
      control: { agency_id: 2, route_code: "X" },
      same_operator: false,
      differences: {
        during: {
          on_time_pp: DIFF_NONE,
          avg_delay_min: DIFF_NONE,
          service_delivered_pp: DIFF_NONE,
          planned_trips_per_day: { value: 14.3, ci_low: null, ci_high: null, reason: null },
        },
        post: {
          on_time_pp: DIFF_NONE,
          avg_delay_min: DIFF_NONE,
          service_delivered_pp: DIFF_NONE,
          planned_trips_per_day: { value: null, ci_low: null, ci_high: null, reason: "period_missing" },
        },
      },
    },
  ],
  hub: {
    place_id: "p1",
    name: "Nukushina",
    stops: [{ agency_id: 1, stop_id: "H1" }],
    cells: {
      pre: { gap_hours_per_day: 0, days: 7, unknown_days: {} },
      during: { gap_hours_per_day: null, days: 7, unknown_days: { not_built: 2, not_served: 1 } },
      post: null,
    },
  },
  comparability: { min_coverage_pct: 70, max_ci_half_width_pp: 3, max_clamp_pct: 5 },
};

function stub(data: ExperimentResponse) {
  return vi.spyOn(experimentsApi, "useExperiment").mockReturnValue({
    data,
    error: null,
    refetch: vi.fn(),
  } as unknown as UseQueryResult<ExperimentResponse>);
}

function renderPage(path = "/experiments/4") {
  renderWithProviders(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/experiments/:experimentId" element={<ExperimentPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("ExperimentPage", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("en");
  });
  afterEach(() => vi.restoreAllMocks());

  it("shows each operator's routes side by side with their own figures", () => {
    stub(RESPONSE);
    renderPage();
    const bus = screen.getAllByRole("table")[0];
    expect(within(bus).getByText("95.0%")).toBeInTheDocument();
    expect(within(bus).getByText("97.5%")).toBeInTheDocument();
    expect(within(bus).getAllByText("(92.5–96.8)").length).toBeGreaterThan(0);
    expect(screen.getByRole("heading", { name: "Bus Co" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Tram Co" })).toBeInTheDocument();
  });

  it("states why a withheld figure is not comparable and never prints a number for it", () => {
    stub(RESPONSE);
    renderPage();
    const tram = screen.getAllByRole("table")[1];
    // On time and mean delay by the gate, service delivered by its own reason, in each period.
    expect(within(tram).getAllByText("Not comparable").length).toBe(6);
    expect(within(tram).getAllByText("On-time % interval ±17.7 points (wider than ±3)").length).toBe(4);
    expect(within(tram).queryByText(/^\d+(\.\d)?%$/)).toBeNull();
  });

  it("draws no difference across operators for a feed-based figure, and says why", () => {
    stub(RESPONSE);
    renderPage();
    const diffs = screen.getAllByRole("table")[2];
    expect(within(diffs).getAllByText("Not drawn across operators").length).toBe(6);
    expect(within(diffs).getByText("+14.3")).toBeInTheDocument();
    expect(screen.getByText(/never subtracted from a change on another operator's/)).toBeInTheDocument();
  });

  it("reads a period not started and an unknown gap as such, never as zero", () => {
    stub(RESPONSE);
    renderPage();
    expect(screen.getByText(/Not started yet/)).toBeInTheDocument();
    expect(
      screen.getByText(
        "During: Unknown: 2 days with an operator's supply not yet built, 1 days with an operator whose timetable holds none of its hub stops of 7 days",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("Before: 0.00 h a day on average over 7 days")).toBeInTheDocument();
  });

  it("prints each operator's definition footnote lines", () => {
    stub({
      ...RESPONSE,
      operators: RESPONSE.operators.map((o) => ({
        ...o,
        definition: { method_version: "2026.11.22" } as ExperimentResponse["operators"][number]["definition"],
        footnotes: [`Value basis: ${o.agency_name} predicted delays`, "Timetable: v1 (7 days)"],
      })),
    });
    renderPage();
    // The shared line once, each operator's own under its name; an operator
    // with no line of its own gets no empty line.
    expect(screen.getByText("Timetable: v1 (7 days)")).toBeInTheDocument();
    expect(screen.getByText("Bus Co: Value basis: Bus Co predicted delays")).toBeInTheDocument();
    expect(screen.getByText("Tram Co: Value basis: Tram Co predicted delays")).toBeInTheDocument();
  });

  it("asks for the on-time preset named in the URL", () => {
    const spy = stub(RESPONSE);
    renderPage("/experiments/4?preset=legacy_60s");
    expect(spy).toHaveBeenCalledWith("4", "legacy_60s");
    const xlsx = screen.getByRole("link", { name: /Excel/ }).getAttribute("href") ?? "";
    expect(xlsx).toContain("/api/experiments/4?preset=legacy_60s&format=xlsx");
  });
});

describe("ExperimentPage, edge cases", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("en");
  });
  afterEach(() => vi.restoreAllMocks());

  it("labels a route short name first, as every screen does", () => {
    stub(RESPONSE);
    renderPage();
    expect(screen.getAllByText("2").length).toBeGreaterThan(0);
    expect(screen.queryByText("Line 2")).toBeNull();
    expect(screen.getAllByText("Feeder").length).toBeGreaterThan(0);
  });

  it("prints a single operator's footnote lines once, with no name split", () => {
    const one = { ...RESPONSE.operators[0], definition: { method_version: "v" } as ExperimentResponse["operators"][number]["definition"], footnotes: ["Value basis: predicted delays"] };
    stub({ ...RESPONSE, operators: [one], pairs: [] });
    renderPage();
    expect(screen.getByText("Value basis: predicted delays")).toBeInTheDocument();
    expect(screen.queryByText(/^Bus Co: /)).toBeNull();
  });

  it("names the one date a running period is read through, and why a mean difference is withheld", () => {
    const noInterval = { value: null, ci_low: null, ci_high: null, reason: "no_interval" as const };
    stub({
      ...RESPONSE,
      periods: RESPONSE.periods.map((p) => (p.key === "during" ? { ...p, status: "partial" as const, to: "2026-11-24" } : p)),
      pairs: [{ ...RESPONSE.pairs[0], same_operator: true, differences: { during: { ...RESPONSE.pairs[0].differences.during!, avg_delay_min: noInterval } } }],
    });
    renderPage();
    expect(screen.getByText(/Still running: read through Nov 24, 2026\./)).toBeInTheDocument();
    expect(screen.getByText("No interval (fewer than 7 service days)")).toBeInTheDocument();
  });
});
