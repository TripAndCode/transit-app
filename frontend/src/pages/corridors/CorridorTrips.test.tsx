import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, within } from "@testing-library/react";
import type { UseQueryResult } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import i18n from "../../i18n";
import type { DefinitionMeta } from "../../api/types";
import * as corridorsApi from "./corridorsApi";
import type { CorridorTripOperator, CorridorTripsResponse, TripShareObserved } from "./corridorsApi";
import { CorridorTrips } from "./CorridorTrips";

const definition: DefinitionMeta = {
  preset: "standard_m1_p5",
  early_tolerance_sec: 60,
  late_tolerance_sec: 300,
  early_departure_sec: null,
  exclusion_threshold_sec: 7200,
  measurement_point: "all_stops_all_observations",
  dedup_rule: "latest_observation_per_stop_event",
  method_version: "2026.11.22",
  source: "aggregates",
  built_at: null,
  value_basis: "feed_prediction",
  timetable_versions: null,
  source_mix: null,
};

function observed(over: Partial<TripShareObserved> = {}): TripShareObserved {
  return {
    samples: 1212, days: 58, calls: 4121, shown: true, reason: "predicted_basis", on_time_pct: 91.7, ci_low: 90, ci_high: 93.1,
    ci_half_width: 1.6, observed_trips: 1212, coverage_planned_trips: 1212, planned_trips: 1212, delivered_missing: null,
    coverage_pct: 100, clamp_pct: 0,
    ...over,
  };
}

function operator(over: Partial<CorridorTripOperator>): CorridorTripOperator {
  return { agency_id: 1, agency_name: "A交通", status: "ok", observed: observed(), definition, ...over };
}

const trips: CorridorTripsResponse = {
  id: 3,
  name: "広島駅–紙屋町",
  min_consecutive_places: 2,
  from: "2026-01-05",
  to: "2026-03-31",
  operators: [
    operator({}),
    operator({
      agency_id: 2, agency_name: "B電鉄",
      observed: observed({ samples: 116, calls: 232, shown: false, reason: "ci_wide", on_time_pct: null, ci_low: null, ci_high: null, ci_half_width: 4.2 }),
    }),
    operator({ agency_id: 3, agency_name: "C観光", status: "unmatched", observed: null, definition: null }),
    operator({ agency_id: 4, agency_name: "D交通", status: "no_timetable", observed: null, definition: null }),
    operator({ agency_id: 5, agency_name: "E鉄道", status: "read_failed", observed: null, definition: null }),
  ],
  comparability: { min_coverage_pct: 70, max_ci_half_width_pp: 3, max_clamp_pct: 5 },
};

function stub(data: CorridorTripsResponse | undefined = trips) {
  return vi
    .spyOn(corridorsApi, "useCorridorTrips")
    .mockReturnValue({ data, error: null, refetch: vi.fn() } as unknown as UseQueryResult<CorridorTripsResponse>);
}

function render() {
  return renderWithProviders(
    <MemoryRouter>
      <CorridorTrips corridorId="3" from="2026-01-05" to="2026-03-31" />
    </MemoryRouter>,
  );
}

function row(name: string): HTMLElement {
  const found = screen.getAllByRole("row").find((r) => r.textContent?.startsWith(name));
  if (!found) throw new Error(`no row ${name}`);
  return found;
}

describe("CorridorTrips", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("en");
  });
  afterEach(() => vi.restoreAllMocks());

  it("asks for the corridor over the page's period", () => {
    const hook = stub();
    render();

    expect(hook).toHaveBeenLastCalledWith("3", "2026-01-05", "2026-03-31");
  });

  it("shows each operator's own figure side by side, in the order given", () => {
    stub();
    render();

    const rows = screen.getAllByRole("row").slice(1);
    expect(rows.map((r) => within(r).getAllByRole("cell")[0].textContent)).toEqual(["A交通", "B電鉄", "C観光", "D交通", "E鉄道"]);
    expect(within(row("A交通")).getAllByRole("cell").map((c) => c.textContent)).toEqual([
      "A交通",
      "1,212",
      "91.7% (90.0–93.1)",
      "4,121",
      "100.0%",
    ]);
  });

  it("withholds a figure the gate holds back, still saying how many trip-days it rests on", () => {
    stub();
    render();

    const cells = within(row("B電鉄")).getAllByRole("cell").map((c) => c.textContent);
    expect(cells[1]).toBe("116");
    expect(cells[2]).toMatch(/^Not shown\. On-time % interval ±4\.2 points \(wider than ±3\)/);
    expect(cells[3]).toBe("232");
    expect(cells.join(" ")).not.toMatch(/%\s*\(/);
  });

  it("says why an operator has no figure, never showing one", () => {
    stub();
    render();

    expect(within(row("C観光")).getAllByRole("cell")).toHaveLength(2);
    expect(within(row("C観光")).getByText(/can't be matched to the timetable/)).toBeInTheDocument();
    expect(within(row("D交通")).getByText("No timetable is in force over the period.")).toBeInTheDocument();
    expect(within(row("E鉄道")).getByText("Its timetable or observed departures could not be read.")).toBeInTheDocument();
  });

  it("says how a trip is counted and how each operator's figures were made", () => {
    stub();
    render();

    expect(screen.getByText(/Only trips calling at 2 or more neighbouring places in a row count/)).toBeInTheDocument();
    expect(screen.getByText("How A交通's figures were made")).toBeInTheDocument();
    expect(screen.getByText("How B電鉄's figures were made")).toBeInTheDocument();
    expect(screen.queryByText("How C観光's figures were made")).toBeNull();
  });

  it("says when no operator runs a trip along the corridor", () => {
    stub({ ...trips, operators: [] });
    render();

    expect(screen.getByText("No operator has a trip that runs along the corridor.")).toBeInTheDocument();
    expect(screen.queryByRole("table")).toBeNull();
  });
});
