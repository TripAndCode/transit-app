import { describe, it, expect, vi, beforeEach, afterAll } from "vitest";
import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route, useSearchParams } from "react-router-dom";
import { renderWithProviders } from "../test/renderWithProviders";
import { NetworkTab } from "./NetworkTab";
import { STILL_WORKING_AFTER_MS } from "../components/StillWorking";
import { stubReducedMotion } from "../test/reducedMotion";
import i18n from "../i18n";
import * as hooks from "../api/hooks";
import { ApiError } from "../api/client";
import type { ComparabilityThresholds, DefinitionMeta, NetworkAgencyRow } from "../api/types";

/** A ranked agency unless a test says otherwise. */
function row(over: Partial<NetworkAgencyRow>): NetworkAgencyRow {
  return {
    agency_id: 1, agency_name: "A", avg_delay_min: 5, on_time_pct: 90, ci_low: 88.1, ci_high: 91.7,
    samples: 100, raw_samples: 1000, clamp_count: 5, clamp_pct: 0.5, is_stale: false,
    data_from: "2026-04-01", data_to: "2026-04-02",
    planned_trips: 120, executed_trips: 114, service_delivered_pct: 95,
    covered_days: 7, window_days: 7, delivered_missing: null, capability_tier: "full",
    observed_trips: 110, coverage_planned_trips: 120, coverage_pct: 91.7,
    comparable: true, comparable_reason: null,
    has_ridership_weights: false, weighted_on_time_pct: null,
    static_version_id: null, planned_trip_count: null, planned_vehicle_km: null,
    vehicle_km_delivered_pct: null, ...over,
  };
}

const definition: DefinitionMeta = {
  preset: "standard_m1_p5",
  early_tolerance_sec: 60,
  late_tolerance_sec: 300,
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

const comparability: ComparabilityThresholds = { min_coverage_pct: 70, max_ci_half_width_pp: 3, max_clamp_pct: 5 };

/** The value beside a label in a row's facts grid, or null when the row has no such fact. */
function fact(row: Element | null, label: string): string | null {
  const dt = [...(row?.querySelectorAll(".network-row__fact dt") ?? [])].find((el) => el.textContent === label);
  return dt?.nextElementSibling?.textContent ?? null;
}

function renderTab(agencyId = "1") {
  renderWithProviders(
    <MemoryRouter initialEntries={[`/agencies/${agencyId}/network`]}>
      <Routes>
        <Route path="/agencies/:agencyId/network" element={<NetworkTab />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("NetworkTab", () => {
  beforeEach(async () => {
    stubReducedMotion();
    await i18n.changeLanguage("en");
  });
  // One test below switches to Japanese to check the locale-aware separator;
  // restore English so later test files in this run don't inherit "ja" as
  // their starting locale.
  afterAll(async () => await i18n.changeLanguage("en"));

  it("titles the agencies board as a section of the Compare page, which owns the level-1 heading", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: { from: "2026-04-01", to: "2026-04-07", definition, comparability, agencies: [row({ agency_id: 1, agency_name: "Hiroden" })] },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
    expect(screen.getByRole("heading", { level: 2, name: "Compare agencies" })).toBeInTheDocument();
  });

  it("names each agency's timetables by the agency's name", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", comparability,
        definition: {
          ...definition,
          timetable_versions: [
            { agency_id: 1, name: "gtfs_static_20260301", fetched_on: "2026-03-01", days: 7 },
            { agency_id: 2, name: null, fetched_on: null, days: 7 },
          ],
        },
        agencies: [row({ agency_id: 1, agency_name: "Hiroden" }), row({ agency_id: 2, agency_name: "HiroBus" })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const block = screen.getByTestId("definition-meta");
    expect(block).toHaveTextContent("Hiroden — the version fetched Mar 1, 2026: 7 days (of 7 days)");
    expect(block).toHaveTextContent("HiroBus — none recorded: 7 days (of 7 days)");
  });

  it("names each agency's observation sources by the agency's name", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", comparability,
        definition: {
          ...definition,
          source_mix: [
            { agency_id: 1, archive_days: 5, live_days: 1, none_days: 1 },
            { agency_id: 2, archive_days: 0, live_days: 0, none_days: 7 },
          ],
        },
        agencies: [row({ agency_id: 1, agency_name: "Hiroden" }), row({ agency_id: 2, agency_name: "HiroBus" })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const block = screen.getByTestId("definition-meta");
    expect(block).toHaveTextContent("Hiroden — archive 5 days, live 1 day, none recorded 1 day (of 7 days)");
    expect(block).toHaveTextContent("HiroBus — none recorded 7 days (of 7 days)");
  });

  it("renders one row per agency with figures, with stale badge and clamp % dot", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Hiroden", avg_delay_min: 10, on_time_pct: 50, clamp_pct: 0.14 }),
          row({ agency_id: 2, agency_name: "HiroBus", avg_delay_min: 4, on_time_pct: 88, clamp_pct: 10, is_stale: true, data_from: "2026-04-03", data_to: "2026-04-04" }),
          row({ agency_id: 3, agency_name: "Aomori", avg_delay_min: null, on_time_pct: null, samples: 0, clamp_pct: null, data_from: null, data_to: null }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const names = screen.getAllByText(/Hiroden|HiroBus|Aomori/).map((n) => n.textContent);
    expect(names).toEqual(["Hiroden", "HiroBus", "Aomori"]);
    expect(screen.getAllByTestId("network-row")).toHaveLength(2);
    expect(screen.getAllByText(/^10\.0/).length).toBeGreaterThan(0);
    expect(document.querySelector(".network-row__value")!.textContent).not.toContain("+");
    expect(screen.getByText("50.0%")).toBeInTheDocument(); // Hiroden's on-time %
    expect(screen.getByText("10.0%")).toBeInTheDocument(); // HiroBus's clamp % (secondary line, shown since 10% > 1% threshold)
    const staleBadge = screen.getByText("Behind");
    expect(staleBadge).toBeInTheDocument();
    // The badge explains itself through the shared, keyboard-reachable Tooltip, never a native title=.
    expect(staleBadge).not.toHaveAttribute("title");
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
    fireEvent.focusIn(staleBadge);
    expect(screen.getByRole("tooltip")).toHaveTextContent(/haven't caught up yet/);
    fireEvent.focusOut(staleBadge);
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
    // clamp dot boundary: present only for HiroBus (10%), absent for
    // Hiroden (0.14 < 1) — no secondary line at all for Hiroden since
    // neither clamp nor stale triggers.
    expect(screen.getAllByTestId("clamp-dot")).toHaveLength(1);
    expect(screen.getByText("Apr 1 – Apr 2, 2026")).toBeInTheDocument();
    expect(screen.getByTestId("network-no-data")).toHaveTextContent("Aomori");
    expect(screen.getByText("How to read this")).toBeInTheDocument();
  });

  it("shows the service-delivered % next to on-time %, and a dash when not available", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Hiroden", service_delivered_pct: 96.7, planned_trips: 300, executed_trips: 290 }),
          // No populated schedule_relationship data for this agency's feed —
          // must read as "not available" (a dash), never a misleading 100%.
          row({ agency_id: 2, agency_name: "Aomori", service_delivered_pct: null, planned_trips: 0, executed_trips: null }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    // The secondary figures carry their own label in the row's meta
    // line, so the value is not an element's whole text.
    expect(screen.getByText(/96\.7%/)).toBeInTheDocument();
    const aomoriCard = screen.getByText("Aomori").closest(".network-row");
    expect(aomoriCard).toHaveTextContent("—");
  });

  it("says on the planned figure how many of the period's days a timetable plans, rate or no rate, with a footnote", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-03-02", to: "2026-03-31", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Hiroden", planned_trips: 57887, service_delivered_pct: 96.7, covered_days: 16, window_days: 30 }),
          row({ agency_id: 2, agency_name: "HiroBus", planned_trips: 18415, service_delivered_pct: 98.1, covered_days: 30, window_days: 30 }),
          // The plan is partial whether or not the feed can measure a rate.
          row({ agency_id: 3, agency_name: "Geiyo", planned_trips: 7353, service_delivered_pct: null, executed_trips: null, covered_days: 13, window_days: 30, delivered_missing: "feed_unverified" }),
          // No plan at all: there is nothing to qualify.
          row({ agency_id: 4, agency_name: "Onomichi", planned_trips: 0, service_delivered_pct: null, executed_trips: null, covered_days: 0, window_days: 30, delivered_missing: "no_plan" }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const card = (name: string) => screen.getByText(name).closest(".network-row");
    expect(fact(card("Hiroden"), "Planned trips")).toBe("57,887 (16/30 days a timetable plans)");
    expect(fact(card("Hiroden"), "Service delivered %")).toBe("96.7%");
    expect(card("HiroBus")).not.toHaveTextContent("a timetable plans");
    expect(fact(card("Geiyo"), "Planned trips")).toBe("7,353 (13/30 days a timetable plans)");
    expect(card("Onomichi")).not.toHaveTextContent("a timetable plans");
    expect(screen.getByTestId("network-plan-coverage-footnote")).toHaveTextContent(
      /count only the days a timetable plans/,
    );
  });

  it("writes the timetable coverage note in Japanese", async () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-03-02", to: "2026-03-31", definition, comparability,
        agencies: [row({ agency_id: 1, agency_name: "Hiroden", service_delivered_pct: 96.7, covered_days: 16, window_days: 30 })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    await i18n.changeLanguage("ja");
    renderTab();
    expect(fact(screen.getByText("Hiroden").closest(".network-row"), "計画便数")).toBe("120便（時刻表に計画がある16/30日分）");
    expect(screen.getByTestId("network-plan-coverage-footnote")).toHaveTextContent(
      "時刻表に計画がある日だけを数えています",
    );
  });

  it("leaves the coverage footnote out when every plan spans the whole period or there is none", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-03-02", to: "2026-03-31", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Hiroden", service_delivered_pct: 96.7, covered_days: 30, window_days: 30 }),
          row({ agency_id: 2, agency_name: "Onomichi", planned_trips: 0, service_delivered_pct: null, executed_trips: null, covered_days: 0, window_days: 30, delivered_missing: "no_plan" }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    expect(screen.queryByText(/a timetable plans/)).not.toBeInTheDocument();
    expect(screen.queryByTestId("network-plan-coverage-footnote")).not.toBeInTheDocument();
  });

  it("prints the period's planned trips, never the loaded timetable's trip definitions", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-09-24", to: "2026-10-23", definition, comparability,
        agencies: [
          row({
            agency_id: 8, agency_name: "Hiroden", planned_trips: 57887, covered_days: 30, window_days: 30,
            static_version_id: "gtfs_static_20261001", planned_trip_count: 9632, planned_vehicle_km: 115756.3,
            service_delivered_pct: null, executed_trips: null, vehicle_km_delivered_pct: null, delivered_missing: "feed_unverified",
          }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const card = screen.getByText("Hiroden").closest(".network-row");
    expect(fact(card, "Planned trips")).toBe("57,887");
    expect(card).not.toHaveTextContent("9,632");
  });

  it("says why a delivered rate is missing, and never prints 0 planned trips for a read that failed", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Unverified", service_delivered_pct: null, executed_trips: null, delivered_missing: "feed_unverified" }),
          row({ agency_id: 2, agency_name: "Aomori", service_delivered_pct: null, executed_trips: null, delivered_missing: "feed_cannot_report" }),
          row({ agency_id: 3, agency_name: "Planless", planned_trips: 0, covered_days: 0, service_delivered_pct: null, executed_trips: null, delivered_missing: "no_plan" }),
          row({ agency_id: 4, agency_name: "Unread", planned_trips: 0, covered_days: 0, service_delivered_pct: null, executed_trips: null, delivered_missing: "unreadable" }),
          row({ agency_id: 5, agency_name: "Quiet", planned_trips: 1000, planned_vehicle_km: 4210.6, vehicle_km_delivered_pct: null, service_delivered_pct: null, executed_trips: null, delivered_missing: "feed_reports_no_cancellations" }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const card = (name: string) => screen.getByText(name).closest(".network-row");
    expect(fact(card("Unverified"), "Service delivered %")).toBe("— (the feed is not yet checked for cancellations)");
    expect(fact(card("Aomori"), "Service delivered %")).toBe("— (this feed format cannot report cancellations)");
    expect(fact(card("Planless"), "Service delivered %")).toBe("— (no timetable plans this period)");
    expect(fact(card("Planless"), "Planned trips")).toBe("0");
    expect(fact(card("Unread"), "Service delivered %")).toBe("— (the plan could not be read)");
    expect(fact(card("Unread"), "Planned trips")).toBe("—");
    expect(fact(card("Unread"), "Planned trips")).not.toBe("0");
    expect(fact(card("Quiet"), "Service delivered %")).toBe("— (this feed doesn't report cancellations)");
    expect(fact(card("Quiet"), "Planned trips")).toBe("1,000");
    expect(fact(card("Quiet"), "Vehicle-km delivered %")).toBeNull();
  });

  it("labels a basic-tier agency by its tier and states the tier, not a pipeline reason, for figures its feed can't support", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Hiroden" }),
          row({
            agency_id: 2, agency_name: "Aomori", capability_tier: "basic",
            service_delivered_pct: null, executed_trips: null, delivered_missing: "feed_cannot_report",
            comparable: false, comparable_reason: "coverage_unknown",
            ci_low: null, ci_high: null, observed_trips: null, coverage_planned_trips: null, coverage_pct: null,
          }),
          row({
            agency_id: 3, agency_name: "Refuted", capability_tier: "basic",
            service_delivered_pct: null, executed_trips: null, delivered_missing: "feed_unverified",
          }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const card = (name: string) => screen.getByText(name).closest(".network-row");
    for (const name of ["Aomori", "Refuted"]) {
      expect(card(name)).toHaveTextContent("Basic data: on-time only");
      expect(fact(card(name), "Service delivered %")).toBe("not part of basic data");
      expect(card(name)).not.toHaveTextContent("cancellations");
    }
    expect(fact(card("Aomori"), "Observation coverage")).toBe("not part of basic data");
    expect(fact(card("Aomori"), "Observation coverage")).not.toBe("—");
    expect(card("Aomori")).toHaveTextContent("Basic data: on-time only, so observation coverage can't be measured");
    expect(card("Aomori")).not.toHaveTextContent("can't be matched to the timetable");
    expect(card("Hiroden")).not.toHaveTextContent("Basic data");
  });

  it("shows vehicle-km delivered % where it is computed, says why where only it is missing, and never calls vehicle-km itself unavailable", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Hiroden", planned_vehicle_km: 1234.5, vehicle_km_delivered_pct: 91.2, service_delivered_pct: 91.2 }),
          // A rate, but no route shapes to turn it into vehicle-km.
          row({ agency_id: 2, agency_name: "HiroBus", planned_vehicle_km: null, vehicle_km_delivered_pct: null, service_delivered_pct: 95 }),
          // No rate: the same reason covers both, so vehicle-km says nothing more.
          row({ agency_id: 3, agency_name: "Aomori", planned_vehicle_km: 52991.9, vehicle_km_delivered_pct: null, service_delivered_pct: null, executed_trips: null, delivered_missing: "feed_cannot_report" }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const card = (name: string) => screen.getByText(name).closest(".network-row");
    expect(fact(card("Hiroden"), "Vehicle-km delivered %")).toBe("91.2%");
    expect(fact(card("HiroBus"), "Vehicle-km delivered %")).toBe("— (no route shapes loaded)");
    expect(card("Aomori")).not.toHaveTextContent("Vehicle-km delivered %");
    expect(document.body).not.toHaveTextContent("vehicle-km not available");
  });

  it("marks an agency whose data stopped, as the agency picker does, and lists it after the current ones", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-09-28", to: "2026-10-27", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Aomori", avg_delay_min: 5, data_from: "2026-09-28", data_to: "2026-10-14" }),
          row({ agency_id: 8, agency_name: "Hiroden", avg_delay_min: 3, data_from: "2026-09-28", data_to: "2026-10-23" }),
          // Two days behind the newest closes by itself; not stopped.
          row({ agency_id: 9, agency_name: "HiroBus", avg_delay_min: 2, data_from: "2026-09-28", data_to: "2026-10-21" }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const names = screen.getAllByTestId("network-row").map((r) => r.querySelector("a")?.textContent);
    expect(names).toEqual(["Hiroden", "HiroBus", "Aomori"]);
    const card = (name: string) => screen.getByText(name).closest(".network-row");
    expect(card("Aomori")).toHaveTextContent("No updates after Oct 14");
    expect(card("HiroBus")).not.toHaveTextContent("No updates after");
  });

  it("writes the period and each agency's own data range in one date style, the range only where it differs", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Whole", data_from: "2026-04-01", data_to: "2026-04-07" }),
          row({ agency_id: 2, agency_name: "Part", data_from: "2026-04-01", data_to: "2026-04-06" }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderWithProviders(
      <MemoryRouter initialEntries={["/agencies/1/network?from=2026-04-01&to=2026-04-07"]}>
        <Routes>
          <Route path="/agencies/:agencyId/network" element={<NetworkTab />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByText("Across all agencies · Apr 1 – Apr 7, 2026")).toBeInTheDocument();
    expect(screen.getByText("Whole").closest(".network-row")).not.toHaveTextContent("Apr");
    expect(screen.getByText("Part").closest(".network-row")).toHaveTextContent("Apr 1 – Apr 6, 2026");
  });

  it("puts the period selector first, then the table, then the how-to disclosure", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: { from: "2026-04-01", to: "2026-04-07", definition, comparability, agencies: [row({ agency_id: 1, agency_name: "Hiroden" })] },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const scope = screen.getByRole("button", { name: /^Period/ });
    const table = screen.getByTestId("network-card-list");
    const howto = screen.getByText("How to read this");
    const before = (a: Node, b: Node) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
    expect(before(scope, table)).toBe(true);
    expect(before(table, howto)).toBe(true);
  });

  it("states why coverage is over 100% beside the row's own figure, in both languages, and only above 100%", async () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Over", observed_trips: 1009, coverage_planned_trips: 1000, coverage_pct: 100.9 }),
          row({ agency_id: 2, agency_name: "Exact", avg_delay_min: 2, observed_trips: 1000, coverage_planned_trips: 1000, coverage_pct: 100 }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    await i18n.changeLanguage("ja");
    renderTab();
    const card = (name: string) => screen.getByText(name).closest(".network-row")!;
    expect(fact(card("Over"), "観測カバー率")).toContain("100.9%");
    expect(card("Over")).toHaveTextContent("100%を超えるのは、時刻表にない便も配信されたため");
    expect(card("Exact")).not.toHaveTextContent("100%を超える");
  });

  it("labels every figure in the row's facts, as a label and its value", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: { from: "2026-04-01", to: "2026-04-07", definition, comparability, agencies: [row({ agency_id: 1, agency_name: "Hiroden", vehicle_km_delivered_pct: 91.2, samples: 4321 })] },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const facts = document.querySelector("dl.network-row__meta")!;
    const labels = [...facts.querySelectorAll("dt")].map((el) => el.textContent);
    expect(labels).toEqual(["Observation coverage", "Planned trips", "Service delivered %", "Vehicle-km delivered %", "Observations"]);
    const row0 = screen.getByText("Hiroden").closest(".network-row");
    expect(fact(row0, "Observations")).toBe("4,321");
  });

  it("reads an agency whose data starts after the window as 'Data from', not an open range", async () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Late", data_from: "2026-04-03", data_to: "2026-04-07" }),
          row({ agency_id: 2, agency_name: "Early", data_from: "2026-04-01", data_to: "2026-04-06" }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    expect(screen.getByText("Late").closest(".network-row")).toHaveTextContent("Data from Apr 3");
    expect(screen.getByText("Late").closest(".network-row")).not.toHaveTextContent("Apr 3 –");
    expect(screen.getByText("Early").closest(".network-row")).not.toHaveTextContent("Data from");
    await i18n.changeLanguage("ja");
    cleanup();
    renderTab();
    expect(screen.getAllByText("データは4月3日から").length).toBe(1);
  });

  it("leaves the route and stop filter off the agency links, since their codes belong to one agency", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [row({ agency_id: 8, agency_name: "Aomori" })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderWithProviders(
      <MemoryRouter initialEntries={["/agencies/7/network?from=2026-04-01&to=2026-04-07&dow=weekday&routes=50&stop=S1"]}>
        <Routes>
          <Route path="/agencies/:agencyId/network" element={<NetworkTab />} />
        </Routes>
      </MemoryRouter>,
    );
    const href = screen.getByRole("link", { name: "Aomori" }).getAttribute("href") ?? "";
    const query = new URLSearchParams(href.split("?")[1]);
    expect(href.startsWith("/agencies/8/live?")).toBe(true);
    expect(query.has("routes")).toBe(false);
    expect(query.has("stop")).toBe(false);
    expect(query.get("from")).toBe("2026-04-01");
    expect(query.get("dow")).toBe("weekday");
  });

  it("links an agency with no period when the URL names none", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [row({ agency_id: 8, agency_name: "Aomori" })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderWithProviders(
      <MemoryRouter initialEntries={["/agencies/7/network"]}>
        <Routes>
          <Route path="/agencies/:agencyId/network" element={<NetworkTab />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Aomori" })).toHaveAttribute("href", "/agencies/8/live");
  });

  it("links each agency name to its operations view, carrying the current range", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [row({ agency_id: 7, agency_name: "Hiroden" })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderWithProviders(
      <MemoryRouter initialEntries={["/agencies/7/network?from=2026-04-01&to=2026-04-07"]}>
        <Routes>
          <Route path="/agencies/:agencyId/network" element={<NetworkTab />} />
        </Routes>
      </MemoryRouter>,
    );
    const link = screen.getByRole("link", { name: "Hiroden" });
    expect(link).toHaveAttribute(
      "href",
      "/agencies/7/live?from=2026-04-01&to=2026-04-07",
    );
    // The description moved off `title` and onto the Tooltip primitive, which
    // shows on focus as well as hover and is wired as aria-describedby.
    expect(link).not.toHaveAttribute("title");
    act(() => {
      fireEvent.focus(link);
    });
    const tip = screen.getByRole("tooltip");
    expect(tip).toHaveTextContent("Open Hiroden in Live");
    expect(link.getAttribute("aria-describedby")).toBe(tip.id);
  });

  it("renders the empty message and no agency cards when there are no agencies", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: { from: "2026-04-01", to: "2026-04-07", agencies: [], definition, comparability },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    expect(screen.getByText("No agencies.")).toBeInTheDocument();
    expect(screen.queryByTestId("network-card-list")).not.toBeInTheDocument();
  });

  it("shows a skeleton (no cards) while pending", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: undefined, isPending: true, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    expect(screen.queryByTestId("network-card-list")).not.toBeInTheDocument();
  });

  it("says a slow comparison is still working, and offers the period's last week", () => {
    vi.useFakeTimers();
    try {
      vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
        data: undefined, isPending: true, error: null, refetch: vi.fn(),
      } as never);
      renderTab();
      act(() => vi.advanceTimersByTime(STILL_WORKING_AFTER_MS));
      expect(screen.getByText("Still working: a long period takes longer to count.")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Narrow to the last 7 days of the period" })).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("shows the error banner with a retry on error", () => {
    // A non-transient class (server 5xx) so the banner (and its retry
    // button) shows immediately -- a plain network/timeout error auto-
    // retries quietly first (AsyncSection's useAutoRetry).
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: undefined, isPending: false, error: new ApiError(500, "boom"), refetch: vi.fn(),
    } as never);
    renderTab();
    expect(screen.getByRole("button", { name: /retry/i })).toBeInTheDocument();
  });

  it("marks the agency selected in the URL as the one being viewed, not as the visitor's own", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Hiroden" }),
          row({ agency_id: 2, agency_name: "HiroBus" }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab("2"); // viewing agency 2 (HiroBus)
    const badges = screen.getAllByTestId("viewing-badge");
    expect(badges).toHaveLength(1);
    expect(badges[0]).toHaveTextContent("Viewing");
    expect(screen.queryByText("YOU")).not.toBeInTheDocument();
    // the badge sits inside HiroBus's row, not Hiroden's
    const hiroBusCard = screen.getByText("HiroBus").closest(".network-row");
    expect(hiroBusCard).toContainElement(badges[0]);
  });

  it("shows no viewing badge when there is no agencyId in the URL", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [row({ agency_id: 1, agency_name: "Hiroden" })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderWithProviders(
      <MemoryRouter initialEntries={["/network"]}>
        <NetworkTab />
      </MemoryRouter>,
    );
    expect(screen.queryByTestId("viewing-badge")).not.toBeInTheDocument();
  });

  it("writes the coverage range in the language's date style", async () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [row({ agency_id: 1, agency_name: "Hiroden", data_from: "2026-04-01", data_to: "2026-04-02" })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    await i18n.changeLanguage("ja");
    renderTab();
    expect(screen.getByText("2026年4月1日〜4月2日")).toBeInTheDocument();
  });

  it("keeps the definition metadata behind the aggregation-conditions disclosure", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [row({ agency_id: 1, agency_name: "Hiroden" })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    // Behind one "How this is calculated": a click away, not competing
    // with the comparison it annotates, and not nested in a second one.
    const block = screen.getByTestId("definition-meta");
    expect(block.tagName).toBe("DETAILS");
    expect(block).not.toHaveAttribute("open");
    expect(block.parentElement?.closest("details")).toBeNull();
    expect(block).toHaveTextContent("On time (industry standard) = no more than 5 min late and no more than 1 min early.");
  });

  it("hides the ridership-weighted toggle when no agency has configured weights", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [row({ agency_id: 1, agency_name: "Hiroden" })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    expect(screen.queryByTestId("ridership-weighted-toggle")).not.toBeInTheDocument();
  });

  it("shows the ridership-weighted toggle and swaps the on-time figure when checked", async () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Hiroden", on_time_pct: 50, has_ridership_weights: true, weighted_on_time_pct: 82.7 }),
          // No configured weight for this agency -- toggling on must leave
          // its own figure alone (there's nothing weighted to show).
          row({ agency_id: 2, agency_name: "HiroBus", on_time_pct: 88, has_ridership_weights: false, weighted_on_time_pct: null }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const toggle = screen.getByTestId("ridership-weighted-toggle");
    expect(screen.getByText("50.0%")).toBeInTheDocument();
    expect(screen.getByText("88.0%")).toBeInTheDocument();

    await userEvent.click(toggle);

    expect(screen.getByText("82.7% (weighted)")).toBeInTheDocument();
    expect(screen.getByText("88.0%")).toBeInTheDocument(); // HiroBus unchanged: not configured
  });


  it("prints each agency's delay figure in the text colour", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: { from: "2026-04-01", to: "2026-04-07", definition, comparability, agencies: [row({ agency_id: 1, agency_name: "Worst", avg_delay_min: 6.4 })] },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const figure = screen.getByTestId("network-row").querySelector(".network-row__unit")!.parentElement as HTMLElement;
    expect(figure.style.color).toBe("");
  });

  it("sorts rows worst-delay-first regardless of the order the API returned, nulls last", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Mild", avg_delay_min: 1.2 }),
          row({ agency_id: 2, agency_name: "Unknown", avg_delay_min: null }),
          row({ agency_id: 3, agency_name: "Worst", avg_delay_min: 4.8 }),
          row({ agency_id: 4, agency_name: "Middle", avg_delay_min: 3.1 }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const names = screen.getAllByTestId("network-row").map((r) => r.querySelector("a")?.textContent);
    expect(names).toEqual(["Worst", "Middle", "Mild", "Unknown"]);
  });

  it("ranks only the comparable agencies by delay, then lists the rest under a divider by name, each with its reason", () => {
    const unranked = { comparable: false, ci_low: null, ci_high: null, coverage_pct: null } as const;
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Zeta", avg_delay_min: 9, ...unranked, comparable_reason: "ci_wide", ci_low: 44.5, ci_high: 57.7, coverage_pct: 89.9 }),
          row({ agency_id: 2, agency_name: "Mild", avg_delay_min: 1.2 }),
          row({ agency_id: 3, agency_name: "Beta", avg_delay_min: 8, ...unranked, comparable_reason: "coverage_low", coverage_pct: 41 }),
          row({ agency_id: 4, agency_name: "Worst", avg_delay_min: 4.8 }),
          row({ agency_id: 5, agency_name: "Alpha", avg_delay_min: 2.5, ...unranked, comparable_reason: "coverage_unknown", observed_trips: null, coverage_planned_trips: null }),
          row({ agency_id: 6, agency_name: "Gamma", avg_delay_min: 7, ...unranked, comparable_reason: "clamp_high", clamp_pct: 7.1, coverage_pct: 95 }),
          row({ agency_id: 7, agency_name: "Delta", avg_delay_min: null, ...unranked, comparable_reason: "no_data", samples: 0, data_from: null, data_to: null }),
          row({ agency_id: 10, agency_name: "Epsilon", avg_delay_min: null, ...unranked, comparable_reason: "no_data", samples: 0 }),
          row({ agency_id: 8, agency_name: "Planless", avg_delay_min: 3, ...unranked, comparable_reason: "coverage_unknown", planned_trips: 0, coverage_planned_trips: 0, observed_trips: null }),
          row({ agency_id: 9, agency_name: "Predicted", avg_delay_min: 6, ...unranked, comparable_reason: "predicted_basis", ci_low: 84.9, ci_high: 87.5, coverage_pct: 90 }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const sequence = [...screen.getByTestId("network-card-list").children]
      .filter((el) => !el.classList.contains("network-row--head"))
      .map((el) => (el.getAttribute("data-testid") === "network-unranked" ? "|" : el.querySelector("a")?.textContent));
    expect(sequence).toEqual(["Worst", "Mild", "|", "Alpha", "Beta", "Gamma", "Planless", "Predicted", "Zeta"]);
    expect(screen.getByRole("heading", { level: 3, name: "Not ranked" })).toBeInTheDocument();
    expect(screen.getByTestId("network-unranked")).toHaveTextContent("Not rankedThese are listed by name.");
    expect(screen.getByTestId("network-no-data")).toHaveTextContent("Delta, Epsilon");
    const card = (name: string) => screen.getByText(name).closest(".network-row");
    expect(card("Beta")).toHaveTextContent("Observation coverage 41.0% (below 70%)");
    expect(card("Zeta")).toHaveTextContent("On-time % interval ±6.6 points (wider than ±3)");
    expect(card("Gamma")).toHaveTextContent("Implausible readings 7.1% (above 5%)");
    expect(card("Alpha")).toHaveTextContent("Observation coverage can't be measured (this feed's trips can't be matched to the timetable)");
    expect(card("Planless")).toHaveTextContent("Observation coverage can't be measured (no timetable plans this period)");
    expect(card("Predicted")).toHaveTextContent(
      "Figures are the feed's predicted delays, which differ from observed passing times by a different amount for each feed",
    );
    // A ranked row carries no reason.
    expect(card("Worst")).not.toHaveTextContent("Observation coverage can't");
    expect(card("Worst")).not.toHaveTextContent("(below");
  });

  it("leaves the divider out when every agency is ranked", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [row({ agency_id: 1, agency_name: "Hiroden" }), row({ agency_id: 2, agency_name: "HiroBus" })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    expect(screen.queryByTestId("network-unranked")).not.toBeInTheDocument();
  });

  it("opens the list with the divider when no agency is ranked", () => {
    const predicted = { comparable: false, comparable_reason: "predicted_basis" } as const;
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Hiroden", avg_delay_min: 1, ...predicted }),
          row({ agency_id: 2, agency_name: "HiroBus", avg_delay_min: 4, ...predicted }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const sequence = [...screen.getByTestId("network-card-list").children]
      .filter((el) => !el.classList.contains("network-row--head"))
      .map((el) => (el.getAttribute("data-testid") === "network-unranked" ? "|" : el.querySelector("a")?.textContent));
    expect(sequence).toEqual(["|", "HiroBus", "Hiroden"]);
  });

  it("folds the agencies without data in the period into one line under the table, each linking to its own view", () => {
    const none = { avg_delay_min: null, on_time_pct: null, samples: 0, data_from: null, data_to: null, comparable: false, comparable_reason: "no_data" } as const;
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 2, agency_name: "Hiroden" }),
          row({ agency_id: 4, agency_name: "Tosaden", ...none }),
          row({ agency_id: 1, agency_name: "Aomori", ...none }),
          row({ agency_id: 3, agency_name: "HiroBus" }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab("1");
    expect(screen.getAllByTestId("network-row").map((r) => r.querySelector("a")?.textContent)).toEqual(["Hiroden", "HiroBus"]);
    const fold = screen.getByTestId("network-no-data");
    expect(fold).toHaveTextContent("No observations in this period (2 agencies): AomoriViewing, Tosaden");
    expect(within(fold).getByRole("link", { name: "Aomori" })).toHaveAttribute("href", "/agencies/1/live");
    expect(within(fold).getByRole("link", { name: "Tosaden" })).toHaveAttribute("href", "/agencies/4/live");
    expect(within(fold).getByTestId("viewing-badge")).toBeInTheDocument();
    const table = screen.getByTestId("network-card-list");
    expect(table.compareDocumentPosition(fold) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(table).not.toContainElement(fold);
  });

  it("joins the folded agencies with the Japanese list mark", async () => {
    const none = { avg_delay_min: null, on_time_pct: null, samples: 0, data_from: null, data_to: null, comparable: false, comparable_reason: "no_data" } as const;
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [row({ agency_id: 2, agency_name: "広電" }), row({ agency_id: 3, agency_name: "青森", ...none }), row({ agency_id: 4, agency_name: "土佐電", ...none })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    await i18n.changeLanguage("ja");
    renderTab("9");
    expect(screen.getByTestId("network-no-data")).toHaveTextContent("この期間に観測のない事業者（2）：青森・土佐電");
  });

  it("leaves the fold line out when every agency has data", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [row({ agency_id: 1, agency_name: "Hiroden" }), row({ agency_id: 2, agency_name: "HiroBus" })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    expect(screen.queryByTestId("network-no-data")).not.toBeInTheDocument();
  });

  it("puts the basis under the table: how many agencies have figures, over which period, from how many observations, and when one is ranked", () => {
    const none = { avg_delay_min: null, on_time_pct: null, samples: 0, data_from: null, data_to: null, comparable: false, comparable_reason: "no_data" } as const;
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Hiroden", samples: 1200 }),
          row({ agency_id: 2, agency_name: "HiroBus", samples: 34, comparable: false, comparable_reason: "predicted_basis" }),
          row({ agency_id: 3, agency_name: "Aomori", ...none }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const basis = screen.getByTestId("network-basis");
    expect(basis).toHaveTextContent(
      "Figures for 2 agencies, from 1,234 observations over Apr 1 – Apr 7, 2026. " +
        "Ranked only where the figures are made from observed passing times, observation coverage is at least 70%, the on-time % interval is within ±3 points and implausible readings are at most 5%.",
    );
    expect(screen.getByTestId("network-unranked")).not.toHaveTextContent("Ranked only where");
    const fold = screen.getByTestId("network-no-data");
    expect(fold.compareDocumentPosition(basis) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("says one agency in the singular in the basis", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: { from: "2026-04-01", to: "2026-04-07", definition, comparability, agencies: [row({ agency_id: 1, agency_name: "Hiroden", samples: 340 })] },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    expect(screen.getByTestId("network-basis")).toHaveTextContent("Figures for 1 agency, from 340 observations over Apr 1 – Apr 7, 2026.");
  });

  it("shows only the fold line when no agency has data in the period", () => {
    const none = { avg_delay_min: null, on_time_pct: null, samples: 0, data_from: null, data_to: null, comparable: false, comparable_reason: "no_data" } as const;
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [row({ agency_id: 1, agency_name: "Hiroden", ...none }), row({ agency_id: 2, agency_name: "HiroBus", ...none })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    expect(screen.queryByTestId("network-card-list")).not.toBeInTheDocument();
    expect(screen.queryByTestId("network-basis")).not.toBeInTheDocument();
    expect(screen.getByTestId("network-no-data")).toHaveTextContent("No observations in this period (2 agencies): HiroBus, Hiroden");
  });

  it("shows every row's on-time % with its interval and its observation coverage, over 100% included", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Hiroden", on_time_pct: 86.2, ci_low: 84.9, ci_high: 87.5, observed_trips: 900, coverage_planned_trips: 1000, coverage_pct: 90 }),
          row({ agency_id: 2, agency_name: "Onomichi", on_time_pct: 46.1, ci_low: 44.4, ci_high: 47.8, observed_trips: 1388, coverage_planned_trips: 1000, coverage_pct: 138.8 }),
          row({ agency_id: 3, agency_name: "Aomori", comparable: false, comparable_reason: "coverage_unknown", on_time_pct: 24.2, ci_low: null, ci_high: null, observed_trips: null, coverage_planned_trips: null, coverage_pct: null }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const card = (name: string) => screen.getByText(name).closest(".network-row");
    expect(card("Hiroden")).toHaveTextContent("86.2% (84.9–87.5)");
    expect(fact(card("Hiroden"), "Observation coverage")).toBe("90.0% (900 of 1,000 planned trips)");
    expect(fact(card("Onomichi"), "Observation coverage")).toBe("138.8% (1,388 of 1,000 planned trips)Over 100% because trips not in the timetable were also reported");
    expect(within(card("Onomichi") as HTMLElement).getByTestId("coverage-over-100-note")).toHaveTextContent("Over 100% because trips not in the timetable were also reported");
    expect(within(card("Hiroden") as HTMLElement).queryByTestId("coverage-over-100-note")).toBeNull();
    // No trip count, no interval: the bare figure, never an invented range.
    expect(card("Aomori")).toHaveTextContent("24.2%");
    expect(card("Aomori")!.querySelector(".network-row__ci")).toBeNull();
    expect(fact(card("Aomori"), "Observation coverage")).toBe("—");
  });

  it("says when observation coverage stops short of the period's end, and only then", () => {
    const summary = (through: string | null) => ({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability, coverage_through: through,
        agencies: [row({ agency_id: 1, agency_name: "Hiroden" })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    });
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue(summary("2026-04-05") as never);
    const { unmount } = renderWithProviders(
      <MemoryRouter initialEntries={["/agencies/1/network"]}>
        <Routes>
          <Route path="/agencies/:agencyId/network" element={<NetworkTab />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByTestId("network-coverage-through-footnote")).toHaveTextContent(
      "Observation coverage counts the planned trips through Apr 5, the newest day any agency has observations for.",
    );
    unmount();
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue(summary("2026-04-07") as never);
    renderTab();
    expect(screen.queryByTestId("network-coverage-through-footnote")).not.toBeInTheDocument();
  });

  it("never prints an implausible share at or under the limit beside a clamp_high reason", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          // The gate fails 5.05 because the board prints it as 5.1%.
          row({ agency_id: 1, agency_name: "Noisy", comparable: false, comparable_reason: "clamp_high", clamp_pct: 5.05 }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const card = screen.getByText("Noisy").closest(".network-row");
    expect(card).toHaveTextContent("Implausible readings 5.1% (above 5%)");
    expect(card).not.toHaveTextContent(/Implausible readings (?:[0-4]\.\d|5\.0)%/);
  });

  it("writes the divider and the reasons in Japanese", async () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "広島電鉄" }),
          row({ agency_id: 2, agency_name: "朝日交通", comparable: false, comparable_reason: "coverage_low", coverage_pct: 41 }),
          row({ agency_id: 3, agency_name: "ささき観光", comparable: false, comparable_reason: "ci_wide", ci_low: 53.8, ci_high: 60.3 }),
          row({ agency_id: 4, agency_name: "広島バス", comparable: false, comparable_reason: "predicted_basis" }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    await i18n.changeLanguage("ja");
    renderTab();
    expect(screen.getByRole("heading", { level: 3, name: "順位を付けない事業者" })).toBeInTheDocument();
    const card = (name: string) => screen.getByText(name).closest(".network-row");
    expect(card("朝日交通")).toHaveTextContent("観測カバー率 41.0%（70%未満）");
    expect(card("ささき観光")).toHaveTextContent("定時率の95%信頼区間 ±3.3ポイント（±3ポイント超）");
    expect(card("広島バス")).toHaveTextContent("値はフィードの予測遅延（観測した通過時刻とのずれが事業者ごとに異なる）");
    expect(fact(card("広島電鉄"), "観測カバー率")).toBe("91.7%（計画120便中110便）");
  });

  it("drops the interval from a ridership-weighted figure, which it does not describe", async () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [row({ agency_id: 1, agency_name: "Hiroden", on_time_pct: 50, ci_low: 48.9, ci_high: 51.1, has_ridership_weights: true, weighted_on_time_pct: 82.7 })],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    expect(screen.getByText("(48.9–51.1)")).toBeInTheDocument();
    await userEvent.click(screen.getByTestId("ridership-weighted-toggle"));
    expect(screen.getByText("82.7% (weighted)")).toBeInTheDocument();
    expect(screen.queryByText("(48.9–51.1)")).not.toBeInTheDocument();
  });

  it("draws every bar against one shared axis, stepped up from 6 minutes to hold the largest agency", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          // 7.5 min is past 6, so the shared axis steps up to 12 for every row.
          row({ agency_id: 1, agency_name: "Worst", avg_delay_min: 7.5 }),
          row({ agency_id: 2, agency_name: "Quarter", avg_delay_min: 3 }),
          row({ agency_id: 3, agency_name: "None", avg_delay_min: null }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    const widths = screen.getAllByTestId("network-axis-fill").map((el) => el.style.width);
    expect(widths).toEqual(["62.5%", "25%", "0%"]);
    expect(screen.getByText("Shared axis · 0–12 min")).toBeInTheDocument();
    // Filled with the shared delay steps, not the old severe ramp.
    expect(screen.getAllByTestId("network-axis-fill")[0].style.background).toBe("var(--d4)");
  });

  it("shows the observation count as text, with no bar encoding it", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 1, agency_name: "Hiroden", avg_delay_min: 3, samples: 233148 }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    expect(within(screen.getByTestId("network-row")).getByText(/233,148/)).toBeInTheDocument();
    // One bar per row, and its length is the delay (3 of 6 minutes), never
    // the sample count.
    const fills = screen.getAllByTestId("network-axis-fill");
    expect(fills).toHaveLength(1);
    expect(fills[0].style.width).toBe("50%");
  });

  it("gives each row a stable flip key so a re-sort moves nodes instead of remounting them", () => {
    vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: [
          row({ agency_id: 7, agency_name: "Hiroden", avg_delay_min: 4 }),
          row({ agency_id: 9, agency_name: "HiroBus", avg_delay_min: 2 }),
        ],
      },
      isPending: false, error: null, refetch: vi.fn(),
    } as never);
    renderTab();
    expect(screen.getAllByTestId("network-row").map((r) => r.dataset.flipKey)).toEqual(["7", "9"]);
  });

  describe("scope bar", () => {
    const BOARD_APPLIED = {
      from: true, to: true, dow: false, time_band: false, hour: false, service: false,
      routes: false, stop: false, dir: false, late: false, early: false,
    };

    function Probe() {
      const [params] = useSearchParams();
      return <div data-testid="params">{params.toString()}</div>;
    }

    function renderBoard(search: string, applied: Record<string, boolean> = BOARD_APPLIED) {
      vi.spyOn(hooks, "useNetworkSummary").mockReturnValue({
        data: {
          from: "2026-04-01", to: "2026-04-07", definition, comparability, scope_applied: applied,
          agencies: [row({ agency_id: 8, agency_name: "Aomori" })],
        },
        isPending: false, error: null, refetch: vi.fn(),
      } as never);
      renderWithProviders(
        <MemoryRouter initialEntries={[`/agencies/7/network${search}`]}>
          <Routes>
            <Route path="/agencies/:agencyId/network" element={<><NetworkTab /><Probe /></>} />
          </Routes>
        </MemoryRouter>,
      );
    }

    const region = () => screen.getByRole("region", { name: "What you're viewing" });

    it("states the board's scope in its own words, with the period as its one condition", () => {
      renderBoard("?from=2026-04-01&to=2026-04-07");
      const bar = within(region());
      expect(bar.getByRole("button", { name: "Period 4/1 – 4/7 7 days" })).toBeInTheDocument();
      expect(bar.queryByRole("button", { name: /^Routes/ })).toBeNull();
      expect(document.querySelectorAll("input[type='date']")).toHaveLength(0);
    });

    it("greys every condition set elsewhere that the board does not apply", () => {
      renderBoard("?from=2026-04-01&to=2026-04-07&dow=weekday&time_band=morning&routes=50&stop=S1&late=60");
      const bar = within(region());
      for (const label of ["Routes", "Days", "Time", "Stop", "On time"]) {
        expect(bar.getByRole("button", { name: new RegExp(`^${label} .*Not used on this screen$`) })).toHaveClass("scope-bar__control--unused");
      }
      expect(bar.getByRole("button", { name: "Period 4/1 – 4/7 7 days" })).not.toHaveClass("scope-bar__control--unused");
    });

    it("draws no one agency's figures into the period control", () => {
      const summary = vi.spyOn(hooks, "useScopeSummary");
      const coverage = vi.spyOn(hooks, "useScopeCoverage");
      renderBoard("?from=2026-04-01&to=2026-04-07");
      fireEvent.click(screen.getByRole("button", { name: "Period 4/1 – 4/7 7 days" }));
      expect(summary).toHaveBeenCalled();
      expect(summary.mock.calls.every(([, , enabled]) => enabled === false)).toBe(true);
      expect(coverage).toHaveBeenCalled();
      expect(coverage.mock.calls.every(([, , , enabled]) => enabled === false)).toBe(true);
    });

    it("asks for no agency's routes while its bar names none", () => {
      const routes = vi.spyOn(hooks, "useRoutes");
      renderBoard("?from=2026-04-01&to=2026-04-07");
      expect(routes.mock.calls.every(([agencyId]) => agencyId == null)).toBe(true);
    });

    it("writes the period it is given as the canonical from and to", () => {
      renderBoard("?from=2026-04-01&to=2026-04-07");
      fireEvent.click(screen.getByRole("button", { name: "Period 4/1 – 4/7 7 days" }));
      fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-03-25" } });
      const params = new URLSearchParams(screen.getByTestId("params").textContent ?? "");
      expect(params.get("from")).toBe("2026-03-25");
      expect(params.get("to")).toBe("2026-04-07");
    });
  });

  it("keeps a raised agency cap across a refetch of the same range and re-caps when the range changes", async () => {
    const user = userEvent.setup();
    // A fresh payload per call: every refetch hands back new objects even
    // when nothing in them changed.
    const summary = () => ({
      data: {
        from: "2026-04-01", to: "2026-04-07", definition, comparability,
        agencies: Array.from({ length: 250 }, (_, i) => row({ agency_id: i + 1, agency_name: `Agency ${i + 1}` })),
      },
      isPending: false, error: null, refetch: vi.fn(),
    });
    let current = summary();
    vi.spyOn(hooks, "useNetworkSummary").mockImplementation(() => current as never);
    const ui = () => (
      <MemoryRouter initialEntries={["/agencies/1/network?from=2026-04-01&to=2026-04-07"]}>
        <Routes>
          <Route path="/agencies/:agencyId/network" element={<NetworkTab />} />
        </Routes>
      </MemoryRouter>
    );
    const { rerender } = renderWithProviders(ui());
    expect(screen.getAllByTestId("network-row")).toHaveLength(200);
    await user.click(screen.getByRole("button", { name: "Show 50 more" }));
    expect(screen.getAllByTestId("network-row")).toHaveLength(250);

    current = summary();
    rerender(ui());
    expect(screen.getAllByTestId("network-row")).toHaveLength(250);

    fireEvent.click(screen.getByRole("button", { name: "Period 4/1 – 4/7 7 days" }));
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-03-25" } });
    expect(screen.getAllByTestId("network-row")).toHaveLength(200);
    // The cap is 200 rows, so proving it renders a few hundred rows several
    // times; on a loaded machine that alone outlasts the default timeout.
  }, 45_000);

  it.each([
    [-1.2, 0.8, "0.8"],
    [0.8, -1.2, "-1.2"],
  ])("never signs a positive frame of the delay figure's tween from %s to %s, and keeps the minus of a negative one", (from, to, settled) => {
    vi.spyOn(window, "matchMedia").mockImplementation((query: string) => ({
      matches: false, media: query, onchange: null,
      addListener: () => {}, removeListener: () => {},
      addEventListener: () => {}, removeEventListener: () => {}, dispatchEvent: () => false,
    }) as unknown as MediaQueryList);
    const frames: FrameRequestCallback[] = [];
    const raf = vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => frames.push(cb));
    const caf = vi.spyOn(window, "cancelAnimationFrame").mockImplementation(() => {});
    try {
      const summary = (avg: number) => ({
        data: { from: "2026-04-01", to: "2026-04-07", definition, comparability, agencies: [row({ avg_delay_min: avg })] },
        isPending: false, error: null, refetch: vi.fn(),
      });
      let current = summary(from);
      vi.spyOn(hooks, "useNetworkSummary").mockImplementation(() => current as never);
      const ui = () => (
        <MemoryRouter initialEntries={["/agencies/1/network"]}>
          <Routes>
            <Route path="/agencies/:agencyId/network" element={<NetworkTab />} />
          </Routes>
        </MemoryRouter>
      );
      const { rerender } = renderWithProviders(ui());
      current = summary(to);
      rerender(ui());

      const figure = () => document.querySelector(".network-row__value")!.textContent!.replace(/min$/, "");
      const shown: string[] = [];
      for (let now = 0; now <= 600; now += 25) {
        act(() => frames.splice(0).forEach((cb) => cb(now)));
        shown.push(figure());
      }
      for (const s of shown) expect(s).toMatch(/^-?\d+\.\d$/);
      // The tween crossed zero: negative frames keep the minus, positive frames carry no sign.
      expect(shown.some((s) => s.startsWith("-"))).toBe(true);
      expect(shown.some((s) => /^\d/.test(s) && s !== "0.0")).toBe(true);
      expect(shown.some((s) => s.startsWith("+"))).toBe(false);
      expect(shown.at(-1)).toBe(settled);
    } finally {
      raf.mockRestore();
      caf.mockRestore();
    }
  });
});
