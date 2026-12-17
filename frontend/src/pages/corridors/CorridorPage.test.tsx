import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { UseQueryResult } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import i18n from "../../i18n";
import * as hooks from "../../api/hooks";
import type { OperatorObserved } from "../places/placesApi";
import * as corridorsApi from "./corridorsApi";
import type { CorridorResponse, PairDirection } from "./corridorsApi";
import { CorridorPage } from "./CorridorPage";

vi.mock("maplibre-gl", async () => import("../../test/maplibreMock"));

function observed(over: Partial<OperatorObserved>): OperatorObserved {
  return {
    samples: 1080, days: 18, shown: true, reason: "predicted_basis", on_time: 864, on_time_pct: 80, ci_low: 77.5,
    ci_high: 82.4, ci_half_width: 2.5, avg_delay_min: 1, observed_trips: 1080, coverage_planned_trips: 1080, planned_trips: 1080,
    delivered_missing: null, coverage_pct: 100, clamp_pct: 0,
    ...over,
  };
}

const forward: PairDirection = {
  departures: 10,
  not_read: [],
  hours: [
    { hour: 7, departures: 6, interval_min: 10, longest_gap_min: 15 },
    { hour: 8, departures: 4, interval_min: 15, longest_gap_min: 15 },
  ],
  run_min_median: 5,
  operators: [
    { agency_id: 1, departures: 8, hours: [{ hour: 7, departures: 4 }, { hour: 8, departures: 4 }], run_min_median: 5 },
    { agency_id: 2, departures: 2, hours: [{ hour: 7, departures: 2 }], run_min_median: 6 },
  ],
};
const reverse: PairDirection = {
  departures: 4,
  not_read: [],
  hours: [{ hour: 7, departures: 2, interval_min: 30, longest_gap_min: 30 }, { hour: 8, departures: 2, interval_min: 30, longest_gap_min: 30 }],
  run_min_median: 5,
  operators: [{ agency_id: 1, departures: 4, hours: [{ hour: 7, departures: 2 }, { hour: 8, departures: 2 }], run_min_median: 5 }],
};

const corridor: CorridorResponse = {
  id: 3,
  name: "広島駅–紙屋町",
  min_consecutive_places: 2,
  date: "2026-02-10",
  day_type: "weekday",
  from: "2026-02-02",
  to: "2026-02-27",
  points: [
    { position: 0, place_id: "p0", state: "ok", name: "広島駅", lat: 34.3975, lon: 132.4753 },
    { position: 1, place_id: "p1", state: "ok", name: "八丁堀", lat: 34.394, lon: 132.4617 },
    { position: 2, place_id: "p2", state: "ok", name: "紙屋町", lat: 34.3955, lon: 132.4558 },
  ],
  operators: [
    {
      agency_id: 1, agency_name: "A交通",
      planned: { status: "ok", static_version_id: "gtfs_a", typical_day: "2026-02-02", trips: 12, untimed: 0, hours: [{ hour: 7, trips: 6 }, { hour: 8, trips: 6 }], routes: ["R1"] },
      definition: null,
    },
    {
      agency_id: 2, agency_name: "B電鉄",
      planned: { status: "ok", static_version_id: "gtfs_b", typical_day: "2026-02-02", trips: 2, untimed: 0, hours: [{ hour: 7, trips: 2 }], routes: ["B1"] },
      definition: null,
    },
    {
      agency_id: 3, agency_name: "C観光",
      planned: { status: "no_timetable", static_version_id: null, typical_day: null, trips: null, untimed: null, hours: null, routes: null },
      definition: null,
    },
  ],
  combined: { hours: [{ hour: 7, trips: 8 }, { hour: 8, trips: 6 }], trips: 14, excluded: [3] },
  pairs: [
    { from_position: 0, to_position: 1, directions: { forward, reverse } },
    { from_position: 1, to_position: 2, directions: { forward: { ...forward, operators: [forward.operators[0]] }, reverse } },
  ],
  observed: [
    {
      position: 0, place_id: "p0",
      operators: [
        {
          agency_id: 1, agency_name: "A交通", observed: observed({}),
          serving: { routes: ["R1", "R2"], observed: observed({ samples: 720, on_time_pct: 85, ci_low: 82, ci_high: 88 }), uncounted_days: 0 },
        },
        {
          agency_id: 2, agency_name: "B電鉄",
          observed: observed({ samples: 36, shown: false, reason: "coverage_unknown", on_time: null, on_time_pct: null, ci_low: null, ci_high: null, avg_delay_min: null, coverage_pct: null }),
          serving: { routes: [], observed: null, uncounted_days: 0 },
        },
      ],
      not_read: [],
    },
    { position: 1, place_id: "p1", operators: [], not_read: [] },
    {
      position: 2, place_id: "p2",
      operators: [
        {
          agency_id: 1, agency_name: "A交通", observed: observed({ on_time_pct: 70, ci_low: 66, ci_high: 74 }),
          serving: { routes: ["R1"], observed: observed({ samples: 1200, on_time_pct: 72, ci_low: 69, ci_high: 75 }), uncounted_days: 2 },
        },
      ],
      not_read: [],
    },
  ],
  comparability: { min_coverage_pct: 70, max_ci_half_width_pp: 3, max_clamp_pct: 5 },
};

function renderPage(entry = "/corridors/3?from=2026-02-02&to=2026-02-27") {
  return renderWithProviders(
    <MemoryRouter initialEntries={[entry]}>
      <Routes>
        <Route path="/corridors/:corridorId" element={<CorridorPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

function stubCorridor(data: CorridorResponse = corridor, over: Partial<UseQueryResult<CorridorResponse>> = {}) {
  return vi
    .spyOn(corridorsApi, "useCorridor")
    .mockReturnValue({ data, error: null, refetch: vi.fn(), ...over } as unknown as UseQueryResult<CorridorResponse>);
}

describe("CorridorPage", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("en");
    vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: [] } as unknown as ReturnType<typeof hooks.useAgencies>);
    vi.spyOn(corridorsApi, "useCorridorSegments").mockReturnValue({ data: undefined, error: null } as unknown as ReturnType<
      typeof corridorsApi.useCorridorSegments
    >);
    vi.spyOn(corridorsApi, "useCorridorTrips").mockReturnValue({ data: undefined, error: null } as unknown as ReturnType<
      typeof corridorsApi.useCorridorTrips
    >);
  });
  afterEach(() => vi.restoreAllMocks());

  it("asks for the URL's corridor, date, day type and period, and lists its places in order", async () => {
    const hook = stubCorridor();
    renderPage("/corridors/3?from=2026-02-02&to=2026-02-27&day_type=saturday&date=2026-02-14");
    expect(hook).toHaveBeenCalledWith("3", { date: "2026-02-14", dayType: "saturday", from: "2026-02-02", to: "2026-02-27" });
    expect(screen.getByRole("heading", { level: 1, name: "広島駅–紙屋町" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "八丁堀" })).toHaveAttribute(
      "href",
      "/places/p1?from=2026-02-02&to=2026-02-27&date=2026-02-14&day_type=saturday",
    );
    expect(await screen.findByRole("img", { name: "Map of the corridor's places in order" })).toBeInTheDocument();
  });

  it("counts each operator's trips along the corridor beside all of them, and names the unreadable one", () => {
    stubCorridor();
    renderPage();
    const table = screen.getByRole("table", { name: /trips along the corridor on a typical day/ });
    const rows = within(table).getAllByRole("row");
    expect(rows[0]).toHaveTextContent("HourA交通B電鉄All operators");
    expect(rows[1]).toHaveTextContent("7:00628");
    expect(rows[2]).toHaveTextContent("8:00606");
    expect(screen.getByText("A交通: 12 trips, routes R1")).toBeInTheDocument();
    // An operator whose timetable cannot be read is named, never counted as zero.
    expect(screen.getByText("C観光: no timetable in force on this date")).toBeInTheDocument();
    expect(table).not.toHaveTextContent("C観光");
  });

  it("merges every operator's departures between two places one direction at a time", () => {
    stubCorridor();
    renderPage();
    const table = screen.getByRole("table", { name: /Departures 広島駅 → 八丁堀 by hour/ });
    const rows = within(table).getAllByRole("row");
    expect(rows[0]).toHaveTextContent("HourA交通B電鉄All operatorsAverage interval (min)Longest wait (min)");
    expect(rows[1]).toHaveTextContent("7:0042610.015.0");
    expect(screen.getByText("Planned running time, median: 5.0 min (A交通 5.0 min, B電鉄 6.0 min)")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Stretch and direction"), { target: { value: "0:reverse" } });
    const back = screen.getByRole("table", { name: /Departures 八丁堀 → 広島駅 by hour/ });
    expect(within(back).getAllByRole("row")[1]).toHaveTextContent("7:002230.030.0");
  });

  it("sets each operator's own figures at each place, never pooled", () => {
    stubCorridor();
    renderPage();
    const table = screen.getByRole("table", { name: /every departure of that operator at the place/ });
    const rows = within(table).getAllByRole("row");
    // Header, 広島駅 with two operators, 紙屋町 with one, each with its
    // corridor routes' row under it; 八丁堀 has none.
    expect(rows).toHaveLength(9);
    expect(rows[1]).toHaveTextContent("広島駅");
    expect(rows[2]).toHaveTextContent("A交通1,08080.0% (77.5–82.4)1.0 min100.0%");
    expect(rows[3]).toHaveTextContent("Corridor routes onlyR1, R272085.0% (82.0–88.0)");
    expect(rows[4]).toHaveTextContent("Not shown. Observation coverage can't be measured");
    expect(rows[5]).toHaveTextContent("Its trips along the corridor name no route here");
    expect(rows[6]).toHaveTextContent("紙屋町");
    expect(rows[7]).toHaveTextContent("A交通1,08070.0% (66.0–74.0)");
    expect(rows[8]).toHaveTextContent("Corridor routes onlyR1Days left out, with no on-time counts kept by route: 21,20072.0% (69.0–75.0)");
    expect(table).not.toHaveTextContent("八丁堀");
    expect(screen.getByText(/its routes that do not run along the corridor included/)).toBeInTheDocument();
    expect(screen.getByText(/it is not a part of the first row, and can count more departures than it/)).toBeInTheDocument();
  });

  it("marks a place that can no longer be found and says when no pair can be read", () => {
    const [a, b, c] = corridor.points;
    stubCorridor({ ...corridor, points: [a, { ...b, place_id: null, state: "unresolved", name: null, lat: null, lon: null }, c], pairs: [] });
    renderPage();
    expect(screen.getByText("A place that can no longer be found")).toBeInTheDocument();
    expect(screen.getByText("No two neighbouring places of the corridor can be read.")).toBeInTheDocument();
  });

  it("never reads a corridor whose operators could not be read as planning nothing", () => {
    const unread = corridor.operators.map((o) => ({
      ...o,
      planned: { ...o.planned, status: "no_timetable" as const, trips: null, hours: null, routes: null, typical_day: null },
    }));
    const unknown = { departures: null, hours: [], run_min_median: null, operators: [], not_read: [] };
    stubCorridor({
      ...corridor,
      operators: unread,
      combined: { hours: [], trips: null, excluded: [1, 2, 3] },
      pairs: corridor.pairs.map((p) => ({ ...p, directions: { forward: unknown, reverse: unknown } })),
    });
    renderPage();
    expect(screen.getAllByText("No operator's timetable here could be read for this date and day type.")).toHaveLength(2);
    expect(screen.queryByText(/plan no trip/)).not.toBeInTheDocument();
    expect(screen.queryByText(/plan no departure/)).not.toBeInTheDocument();
  });

  it("counts a trip with no time on its stretch, never saying there is no trip", () => {
    const [a, b, c] = corridor.operators;
    const untimed = { ...a, planned: { ...a.planned, trips: 1, untimed: 1, hours: [], routes: ["R9"] } };
    stubCorridor({
      ...corridor,
      operators: [untimed, { ...b, planned: { ...b.planned, trips: 0, hours: [], routes: [] } }, c],
      combined: { hours: [], trips: 1, excluded: [3] },
    });
    renderPage();
    expect(screen.queryByText(/plan no trip/)).not.toBeInTheDocument();
    expect(screen.getByText(/A交通: 1 trips, routes R9/)).toHaveTextContent("1 of them have no time on their stretch");
  });

  it("says there is no trip when the timetables read plan none", () => {
    const [a, b, c] = corridor.operators;
    const none = (o: typeof a) => ({ ...o, planned: { ...o.planned, trips: 0, untimed: 0, hours: [], routes: [] } });
    stubCorridor({ ...corridor, operators: [none(a), none(b), c], combined: { hours: [], trips: 0, excluded: [3] } });
    renderPage();
    expect(screen.getByText("The timetables read plan no trip along the corridor on this day type.")).toBeInTheDocument();
  });

  it("counts a stretch's passes with no time, beside the table or without one", () => {
    const [first, second] = corridor.pairs;
    const untimed = { ...forward, departures: 12 };
    const allUntimed = { departures: 3, hours: [], run_min_median: null, operators: [], not_read: [] };
    stubCorridor({
      ...corridor,
      pairs: [{ ...first, directions: { forward: untimed, reverse: allUntimed } }, second],
    });
    renderPage();
    expect(screen.getByRole("table", { name: /Departures 広島駅 → 八丁堀 by hour/ })).toBeInTheDocument();
    expect(screen.getByText("2 of these departures have no time on this stretch and are counted in no hour.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Stretch and direction"), { target: { value: "0:reverse" } });
    expect(screen.getByText("3 of these departures have no time on this stretch and are counted in no hour.")).toBeInTheDocument();
    expect(screen.queryByText(/plan no departure/)).not.toBeInTheDocument();
  });

  it("names an operator whose timetable could not be read just now", () => {
    const [a, b, c] = corridor.operators;
    const failed = { ...b, planned: { ...b.planned, status: "read_failed" as const, trips: null, untimed: null, hours: null, routes: null } };
    stubCorridor({ ...corridor, operators: [a, failed, c], combined: { ...corridor.combined, excluded: [2, 3] } });
    renderPage();
    expect(screen.getByText("B電鉄: its timetable could not be read just now")).toBeInTheDocument();
  });

  it("names the operators whose plan is not read at each place and on each stretch, never as running nothing", () => {
    const b = { agency_id: 2, agency_name: "B電鉄", status: "read_failed" as const };
    const [first, second] = corridor.pairs;
    const unknown = { departures: null, hours: [], run_min_median: null, operators: [], not_read: [b] };
    const [station, hatchobori, kamiyacho] = corridor.observed;
    stubCorridor({
      ...corridor,
      pairs: [first, { ...second, directions: { forward: unknown, reverse: unknown } }],
      observed: [{ ...station, operators: [station.operators[0]], not_read: [b] }, { ...hatchobori, not_read: [b] }, kamiyacho],
    });
    renderPage();
    expect(screen.getByText("広島駅 — B電鉄: its timetable could not be read just now")).toBeInTheDocument();
    expect(screen.getByText("八丁堀 — B電鉄: its timetable could not be read just now")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Stretch and direction"), { target: { value: "1:forward" } });
    expect(screen.queryByText(/plan no departure/)).not.toBeInTheDocument();
    const notRead = screen.getByText(/Operators with stops at both places whose timetable could not be read/);
    // Why the stretch has no count comes before who it leaves out.
    const unreadable = within(screen.getByRole("region", { name: "Between neighbouring places" })).getByText(
      "No operator's timetable here could be read for this date and day type.",
    );
    expect(unreadable.compareDocumentPosition(notRead) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("leads with the day's trips along the corridor, each operator's own count and its colour", () => {
    stubCorridor();
    renderPage();
    expect(screen.getByRole("heading", { level: 2, name: "Weekday trips along the corridor" })).toBeInTheDocument();
    expect(screen.getByTestId("corridor-lead-total")).toHaveTextContent("14 trips");
    const legend = screen.getByRole("list", { name: "Operators" });
    const items = within(legend).getAllByRole("listitem");
    expect(items.map((i) => i.textContent)).toEqual(["A交通: 12 trips, routes R1", "B電鉄: 2 trips, routes B1"]);
    expect(items[0].querySelector(".place-seg--1")).not.toBeNull();
    expect(items[1].querySelector(".place-seg--2")).not.toBeNull();
    expect(screen.getByText("C観光: no timetable in force on this date")).toBeInTheDocument();
  });

  it("names a lone operator without a swatch, its count written as a number", () => {
    const [a, , c] = corridor.operators;
    const many = { ...a, planned: { ...a.planned, trips: 1200, hours: [{ hour: 7, trips: 600 }, { hour: 8, trips: 600 }] } };
    stubCorridor({ ...corridor, operators: [many, c], combined: { hours: [{ hour: 7, trips: 600 }, { hour: 8, trips: 600 }], trips: 1200, excluded: [3] } });
    renderPage();
    const items = within(screen.getByRole("list", { name: "Operators" })).getAllByRole("listitem");
    expect(items.map((i) => i.textContent)).toEqual(["A交通: 1,200 trips, routes R1"]);
    expect(items[0].querySelector(".place-chart__swatch")).toBeNull();
  });

  it("dims the figures while another day type loads", () => {
    stubCorridor(corridor, { isPlaceholderData: true });
    renderPage();
    expect(screen.getByRole("heading", { name: "Weekday trips along the corridor" }).closest("[aria-busy]")).toHaveAttribute("aria-busy", "true");
  });

  it("draws the trips per hour as bars, each operator's share named", () => {
    stubCorridor();
    renderPage();
    const bars = screen.getAllByTestId("place-bar");
    expect(bars.map((b) => b.getAttribute("aria-label"))).toEqual([
      "07:00–08:00 · 8 trips (A交通 6, B電鉄 2)",
      "08:00–09:00 · 6 trips (A交通 6)",
    ]);
    expect(screen.getByRole("group", { name: "Planned trips per hour along the corridor, 7:00 to 8:00" })).toBeInTheDocument();
  });

  it("keeps the hour tables behind a table view and how they are counted in closed disclosures", () => {
    stubCorridor();
    renderPage();
    const planned = screen.getByRole("table", { name: /trips along the corridor on a typical day/ });
    const pairs = screen.getByRole("table", { name: /Departures 広島駅 → 八丁堀 by hour/ });
    for (const table of [planned, pairs]) {
      const details = table.closest("details")!;
      expect(details).not.toHaveAttribute("open");
      expect(within(details).getByText("View as a table")).toBeInTheDocument();
    }
    const trips = screen.getByText("How trips are counted").closest("details")!;
    expect(trips).not.toHaveAttribute("open");
    expect(within(trips).getByText(/Each trip counts once along the corridor/)).toBeInTheDocument();
    const intervals = screen.getByText("How intervals are counted").closest("details")!;
    expect(intervals).not.toHaveAttribute("open");
    expect(within(intervals).getByText(/the longest wait is the longest gap/)).toBeInTheDocument();
    expect(screen.getByText("Every operator's departures in this direction, set on one timeline.").closest("details")).toBeNull();
  });

  it("sums up the stretch's departures in one sentence before the table", () => {
    stubCorridor();
    renderPage();
    expect(screen.getByTestId("corridor-pair-summary")).toHaveTextContent(
      "From the 7:00 hour to the 8:00 hour, every hour has 4–6 departures. Within an hour, the longest wait is 15 min, in the 7:00 hour.",
    );
    fireEvent.change(screen.getByLabelText("Stretch and direction"), { target: { value: "0:reverse" } });
    expect(screen.getByTestId("corridor-pair-summary")).toHaveTextContent(
      "From the 7:00 hour to the 8:00 hour, every hour has 2 departures. Within an hour, the longest wait is 30 min, in the 7:00 hour.",
    );
  });

  it("names the hours with no departure inside the stretch's span", () => {
    const [first, second] = corridor.pairs;
    const gap: PairDirection = {
      ...forward,
      hours: [
        { hour: 7, departures: 3, interval_min: 20, longest_gap_min: 25 },
        { hour: 9, departures: 1, interval_min: 60, longest_gap_min: null },
      ],
    };
    stubCorridor({ ...corridor, pairs: [{ ...first, directions: { forward: gap, reverse } }, second] });
    renderPage();
    expect(screen.getByTestId("corridor-pair-summary")).toHaveTextContent(
      "From the 7:00 hour to the 9:00 hour, 1 hour has no departure and the others have 1–3 each. Within an hour, the longest wait is 25 min, in the 7:00 hour.",
    );
  });

  it("says a stretch served in one hour without a wait to name, never claiming it holds every departure", async () => {
    const [first, second] = corridor.pairs;
    const lone: PairDirection = {
      ...forward,
      hours: [{ hour: 9, departures: 1, interval_min: 60, longest_gap_min: null }],
    };
    const three: PairDirection = {
      ...reverse,
      hours: [{ hour: 9, departures: 3, interval_min: 20, longest_gap_min: null }],
    };
    stubCorridor({ ...corridor, pairs: [{ ...first, directions: { forward: lone, reverse: three } }, second] });
    renderPage();
    const summary = () => screen.getByTestId("corridor-pair-summary");
    expect(summary()).toHaveTextContent(/^The 9:00 hour is the only hour with a departure, and it has 1\.$/);
    fireEvent.change(screen.getByLabelText("Stretch and direction"), { target: { value: "0:reverse" } });
    expect(summary()).toHaveTextContent(/^The 9:00 hour is the only hour with departures, and it has 3\.$/);
    await act(() => i18n.changeLanguage("ja"));
    expect(summary()).toHaveTextContent(/^発車のある時間帯は9時台だけで、3本です。$/);
  });

  it("sets the day type from the scope bar's days and keeps the chosen stretch", async () => {
    const hook = stubCorridor();
    renderPage("/corridors/3?from=2026-02-02&to=2026-02-27&pair=0:reverse&date=2026-02-14");
    expect(screen.queryByRole("combobox", { name: "Day type" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Days Weekday" }));
    await userEvent.click(within(screen.getByRole("radiogroup", { name: "Day type" })).getByRole("radio", { name: "Saturday" }));
    expect(hook).toHaveBeenLastCalledWith("3", expect.objectContaining({ dayType: "saturday", date: "2026-02-14" }));
    expect(screen.getByRole("button", { name: "Days Saturday" })).toBeInTheDocument();
    expect(screen.getByLabelText("Stretch and direction")).toHaveValue("0:reverse");
  });
});
