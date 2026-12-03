import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, within } from "@testing-library/react";
import type { UseQueryResult } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import i18n from "../../i18n";
import * as hooks from "../../api/hooks";
import type { DefinitionMeta } from "../../api/types";
import * as corridorsApi from "../corridors/corridorsApi";
import * as placesApi from "./placesApi";
import type { OperatorObserved, PlaceResponse } from "./placesApi";
import { PlacePage } from "./PlacePage";

vi.mock("maplibre-gl", async () => import("../../test/maplibreMock"));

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

function observed(over: Partial<OperatorObserved>): OperatorObserved {
  return {
    samples: 1080, days: 18, shown: true, reason: "predicted_basis", on_time: 864, on_time_pct: 80, ci_low: 77.5,
    ci_high: 82.4, ci_half_width: 2.5, avg_delay_min: 1, observed_trips: 1080, coverage_planned_trips: 1080, planned_trips: 1080,
    delivered_missing: null, coverage_pct: 100, clamp_pct: 0,
    ...over,
  };
}

const place: PlaceResponse = {
  place_id: "86319b5721cea2b6",
  name: "紙屋町",
  name_en: null,
  lat: 34.3955,
  lon: 132.4558,
  date: "2026-02-10",
  day_type: "weekday",
  from: "2026-02-02",
  to: "2026-02-27",
  observed_through: "2026-02-27",
  members: [
    { agency_id: 1, agency_name: "A交通", stop_id: "K1", in_timetable: true, stop_name: "紙屋町", lat: 34.3955, lon: 132.4558 },
    { agency_id: 2, agency_name: "B電鉄", stop_id: "50020 0", in_timetable: true, stop_name: "紙屋町", lat: 34.3959, lon: 132.4558 },
    { agency_id: 3, agency_name: "C観光", stop_id: "X", in_timetable: false, stop_name: null, lat: null, lon: null },
  ],
  operators: [
    {
      agency_id: 1, agency_name: "A交通", stop_ids: ["K1"],
      planned: { status: "ok", static_version_id: "gtfs_a", typical_day: "2026-02-02", departures: 8, hours: [{ hour: 6, departures: 4 }, { hour: 7, departures: 4 }] },
      observed: observed({}), definition,
    },
    {
      agency_id: 2, agency_name: "B電鉄", stop_ids: ["50020 0"],
      planned: { status: "ok", static_version_id: "gtfs_b", typical_day: "2026-02-02", departures: 2, hours: [{ hour: 7, departures: 2 }] },
      observed: observed({ shown: false, reason: "coverage_unknown", on_time: null, on_time_pct: null, ci_low: null, ci_high: null, avg_delay_min: null, observed_trips: null, coverage_planned_trips: null, planned_trips: 1080, coverage_pct: null }),
      definition: null,
    },
    {
      agency_id: 3, agency_name: "C観光", stop_ids: ["X"],
      planned: { status: "not_built", static_version_id: "gtfs_c", typical_day: null, departures: null, hours: null },
      observed: observed({ samples: 0, days: 0, shown: false, reason: "no_data", on_time: null, on_time_pct: null, ci_low: null, ci_high: null, avg_delay_min: null, coverage_pct: null }),
      definition: null,
    },
  ],
  combined: { hours: [{ hour: 6, departures: 4, interval_min: 15 }, { hour: 7, departures: 6, interval_min: 10 }], excluded: [3] },
  comparability: { min_coverage_pct: 70, max_ci_half_width_pp: 3, max_clamp_pct: 5 },
};

function renderPage(entry = "/places/86319b5721cea2b6?from=2026-02-02&to=2026-02-27") {
  return renderWithProviders(
    <MemoryRouter initialEntries={[entry]}>
      <Routes>
        <Route path="/places/:placeId" element={<PlacePage />} />
      </Routes>
    </MemoryRouter>,
  );
}

function stubPlace(data: PlaceResponse | undefined = place) {
  return vi.spyOn(placesApi, "usePlace").mockReturnValue({ data, error: null, refetch: vi.fn() } as unknown as UseQueryResult<PlaceResponse>);
}

describe("PlacePage", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("en");
    vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: [] } as unknown as ReturnType<typeof hooks.useAgencies>);
    vi.spyOn(corridorsApi, "useCorridors").mockReturnValue({ data: { corridors: [] } } as unknown as ReturnType<
      typeof corridorsApi.useCorridors
    >);
  });
  afterEach(() => vi.restoreAllMocks());

  it("asks for the URL's place, date, day type and period", () => {
    const hook = stubPlace();
    renderPage("/places/86319b5721cea2b6?from=2026-02-02&to=2026-02-27&day_type=saturday&date=2026-02-14");
    expect(hook).toHaveBeenCalledWith("86319b5721cea2b6", {
      date: "2026-02-14",
      dayType: "saturday",
      from: "2026-02-02",
      to: "2026-02-27",
    });
    expect(screen.getByRole("heading", { level: 1, name: "紙屋町" })).toBeInTheDocument();
    expect(screen.getByText("3 stops of 3 operators")).toBeInTheDocument();
  });

  it("sets each operator's planned departures beside all of them together", () => {
    stubPlace();
    renderPage();
    const table = screen.getByRole("table", { name: /planned departures on a typical day/ });
    const rows = within(table).getAllByRole("row");
    expect(rows[0]).toHaveTextContent("HourA交通B電鉄All operatorsAverage interval (min)");
    expect(rows[1]).toHaveTextContent("6:0040415.0");
    expect(rows[2]).toHaveTextContent("7:0042610.0");
    // An operator whose timetable cannot be read is named, never counted as zero.
    expect(screen.getByText("C観光: this timetable has not been computed yet")).toBeInTheDocument();
  });

  it("lists each operator's own figures by name and withholds those a check fails", () => {
    stubPlace();
    renderPage();
    const table = screen.getByRole("table", { name: /Each operator's departures at this place/ });
    const [, a, b, c] = within(table).getAllByRole("row");
    expect(a).toHaveTextContent("A交通1,08080.0% (77.5–82.4)1.0 min100.0%");
    expect(b).toHaveTextContent("Not shown: Observation coverage can't be measured: this feed's trips can't be matched to the timetable");
    expect(b).not.toHaveTextContent("%");
    expect(c).toHaveTextContent("Not shown: No observations in the period");
    // Three operators, three rows: nothing pools them.
    expect(within(table).getAllByRole("row")).toHaveLength(4);
    expect(screen.getByText(/not combined into one figure/)).toBeInTheDocument();
    expect(screen.getByText("How A交通's figures were made")).toBeInTheDocument();
  });

  it("quotes the width of an interval too wide to show beside the others", () => {
    const [a, b, c] = place.operators;
    const wide = { ...b, observed: { ...b.observed, reason: "ci_wide" as const, ci_half_width: 4.2, coverage_pct: 91 } };
    stubPlace({ ...place, operators: [a, wide, c] });
    renderPage();
    const table = screen.getByRole("table", { name: /Each operator's departures at this place/ });
    expect(within(table).getAllByRole("row")[2]).toHaveTextContent(
      "Not shown: On-time % interval ±4.2 points (wider than ±3)",
    );
  });

  it("names a stop still in the timetable but unnamed apart from one a load removed", () => {
    const [a, b, c] = place.members;
    stubPlace({ ...place, members: [a, { ...b, stop_name: null }, c] });
    renderPage();
    expect(screen.getByText("B電鉄: Unnamed stop")).toBeInTheDocument();
    expect(screen.getByText("C観光: no longer in the timetable")).toBeInTheDocument();
  });

  it("lists the place's stops and draws those with a position", async () => {
    stubPlace();
    renderPage();
    expect(screen.getByText("A交通: 紙屋町")).toBeInTheDocument();
    expect(screen.getByText("C観光: no longer in the timetable")).toBeInTheDocument();
    expect(await screen.findByRole("img", { name: "Map of the stops at this place" })).toBeInTheDocument();
  });

  it("says when the timetables read plan no departure on the day type", () => {
    stubPlace({ ...place, combined: { hours: [], excluded: [3] } });
    renderPage();
    expect(screen.getByText("The timetables read plan no departure here on this day type.")).toBeInTheDocument();
  });

  it("never reads operators whose timetables could not be read as planning nothing", () => {
    const unread = place.operators.map((o) => ({
      ...o,
      planned: { status: "no_timetable" as const, static_version_id: null, typical_day: null, departures: null, hours: null },
    }));
    stubPlace({ ...place, operators: unread, combined: { hours: [], excluded: [1, 2, 3] } });
    renderPage();
    expect(screen.getByText("No operator's timetable here could be read for this date and day type.")).toBeInTheDocument();
    expect(screen.queryByText(/plan no departure/)).not.toBeInTheDocument();
    expect(screen.getByText("A交通: no timetable in force on this date")).toBeInTheDocument();
  });

  it("tells a plan that could not be read from one that plans none of the days observed", () => {
    const [a, b, c] = place.operators;
    const withheld = {
      ...a.observed, shown: false, reason: "coverage_unknown" as const, on_time: null, on_time_pct: null,
      ci_low: null, ci_high: null, avg_delay_min: null, coverage_pct: null,
    };
    const unreadable = {
      ...a,
      observed: { ...withheld, coverage_planned_trips: null, planned_trips: null, delivered_missing: "unreadable" as const },
    };
    const later = { ...c, observed: { ...withheld, coverage_planned_trips: 0, planned_trips: 300 } };
    stubPlace({ ...place, operators: [unreadable, b, later] });
    renderPage();
    const table = screen.getByRole("table", { name: /Each operator's departures at this place/ });
    const rows = within(table).getAllByRole("row");
    expect(rows[1]).toHaveTextContent("Not shown: Observation coverage can't be measured: the plan could not be read");
    expect(rows[3]).toHaveTextContent(
      "Not shown: Observation coverage can't be measured: no timetable plans the days observed",
    );
  });

  it("links the corridors through the place, carrying the reader's conditions", () => {
    stubPlace();
    const hook = vi.spyOn(corridorsApi, "useCorridors").mockReturnValue({
      data: { corridors: [{ id: 3, name: "広島駅–紙屋町", points: [] }] },
    } as unknown as ReturnType<typeof corridorsApi.useCorridors>);
    renderPage("/places/86319b5721cea2b6?from=2026-02-02&to=2026-02-27&date=2026-02-14");
    expect(hook).toHaveBeenCalledWith("86319b5721cea2b6");
    expect(screen.getByRole("link", { name: "広島駅–紙屋町" })).toHaveAttribute(
      "href",
      "/corridors/3?from=2026-02-02&to=2026-02-27&date=2026-02-14&day_type=weekday",
    );
  });
});
