import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { UseQueryResult } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import i18n from "../../i18n";
import * as hooks from "../../api/hooks";
import type { Agency, DefinitionMeta } from "../../api/types";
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
    { agency_id: 1, agency_name: "A交通", stop_id: "K1", in_timetable: true, stop_name: "紙屋町", lat: 34.3955, lon: 132.4558, platform_code: null },
    { agency_id: 2, agency_name: "B電鉄", stop_id: "50020 0", in_timetable: true, stop_name: "紙屋町", lat: 34.3959, lon: 132.4558, platform_code: null },
    { agency_id: 3, agency_name: "C観光", stop_id: "X", in_timetable: false, stop_name: null, lat: null, lon: null, platform_code: null },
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
  combined: {
    hours: [{ hour: 6, departures: 4, interval_min: 15, longest_gap_min: 15 }, { hour: 7, departures: 6, interval_min: 10, longest_gap_min: 25 }],
    excluded: [3],
    gaps_unread: [],
  },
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

function stubPlace(data: PlaceResponse | undefined = place, extra: Record<string, unknown> = {}) {
  return vi
    .spyOn(placesApi, "usePlace")
    .mockReturnValue({ data, error: null, refetch: vi.fn(), ...extra } as unknown as UseQueryResult<PlaceResponse>);
}

function agency(id: number, latest: string | null): Agency {
  return { agency_id: id, agency_name: `agency ${id}`, latest_data_date: latest } as Agency;
}

/** One operator's planned hours, for a place read from a single timetable. */
function soloPlace(): PlaceResponse {
  const [a] = place.operators;
  return {
    ...place,
    members: place.members.slice(0, 1),
    operators: [a],
    combined: {
      hours: [{ hour: 6, departures: 4, interval_min: 15, longest_gap_min: 15 }, { hour: 7, departures: 4, interval_min: 15, longest_gap_min: 15 }],
      excluded: [],
      gaps_unread: [],
    },
  };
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
    expect(rows[0]).toHaveTextContent("HourA交通B電鉄All operatorsAverage interval (min)Longest wait (min)");
    expect(rows[1]).toHaveTextContent("6:0040415.015.0");
    // Departures leaving close together: ten minutes apart on average, a 25-minute wait at worst.
    expect(rows[2]).toHaveTextContent("7:0042610.025.0");
    // An operator whose timetable cannot be read is named, never counted as zero.
    expect(screen.getByText("C観光: this timetable has not been computed yet")).toBeInTheDocument();
    expect(screen.queryByTestId("place-gaps-unread")).not.toBeInTheDocument();
  });

  it("shows no longest wait while an operator's departure times are unread, and names it", () => {
    const hours = place.combined.hours.map((h) => ({ ...h, longest_gap_min: null }));
    stubPlace({ ...place, combined: { hours, excluded: [3], gaps_unread: [{ agency_id: 2, reason: "read_failed" }] } });
    renderPage();
    const rows = within(screen.getByRole("table", { name: /planned departures on a typical day/ })).getAllByRole("row");
    expect(rows[1]).toHaveTextContent("6:0040415.0—");
    expect(rows[2]).toHaveTextContent("7:0042610.0—");
    expect(within(screen.getByTestId("place-gaps-unread")).getByText("B電鉄: its departure times could not be read just now, so no longest wait is shown")).toBeInTheDocument();
  });

  it("lists each operator's own figures by name and says once, above the table, whose are withheld and why", () => {
    stubPlace();
    renderPage();
    const notes = screen.getByTestId("place-withheld");
    expect(within(notes).getAllByRole("note").map((n) => n.textContent)).toEqual([
      "On-time % and mean delay are not shown for B電鉄. Observation coverage can't be measured (this feed's trips can't be matched to the timetable).",
      "On-time % and mean delay are not shown for C観光. No observations in the period.",
    ]);
    const table = screen.getByRole("table", { name: /Each operator's departures at this place/ });
    expect(notes.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const [, a, b, c] = within(table).getAllByRole("row");
    expect(a).toHaveTextContent("A交通1,08080.0% (77.5–82.4)1.0 min100.0%");
    expect(b).toHaveTextContent("B電鉄1,080———");
    expect(c).toHaveTextContent("C観光0———");
    expect(table).not.toHaveTextContent(/Not shown|%.*%.*%.*%/);
    // Three operators, three rows: nothing pools them.
    expect(within(table).getAllByRole("row")).toHaveLength(4);
    expect(screen.getByText(/not combined into one figure/)).toBeInTheDocument();
    const how = screen.getAllByText("How the figures were made");
    expect(how).toHaveLength(1);
    expect(how[0].closest("details")).not.toHaveAttribute("open");
    expect(within(how[0].closest("details")!).getByRole("heading", { level: 3, name: "A交通" })).toBeInTheDocument();
  });

  it("quotes the width of an interval too wide to show beside the others", () => {
    const [a, b, c] = place.operators;
    const wide = { ...b, observed: { ...b.observed, reason: "ci_wide" as const, ci_half_width: 4.2, coverage_pct: 91 } };
    stubPlace({ ...place, operators: [a, wide, c] });
    renderPage();
    expect(within(screen.getByTestId("place-withheld")).getAllByRole("note").map((n) => n.textContent)).toContain(
      "On-time % and mean delay are not shown for B電鉄. On-time % interval ±4.2 points (wider than ±3).",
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
    stubPlace({ ...place, combined: { hours: [], excluded: [3], gaps_unread: [] } });
    renderPage();
    expect(screen.getByText("The timetables read plan no departure here on this day type.")).toBeInTheDocument();
  });

  it("never reads operators whose timetables could not be read as planning nothing", () => {
    const unread = place.operators.map((o) => ({
      ...o,
      planned: { status: "no_timetable" as const, static_version_id: null, typical_day: null, departures: null, hours: null },
    }));
    stubPlace({ ...place, operators: unread, combined: { hours: [], excluded: [1, 2, 3], gaps_unread: [] } });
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
    expect(within(screen.getByTestId("place-withheld")).getAllByRole("note").map((n) => n.textContent)).toEqual([
      "On-time % and mean delay are not shown for A交通. Observation coverage can't be measured (the plan could not be read).",
      "On-time % and mean delay are not shown for B電鉄. Observation coverage can't be measured (this feed's trips can't be matched to the timetable).",
      "On-time % and mean delay are not shown for C観光. Observation coverage can't be measured (no timetable plans the days observed).",
    ]);
    // No operator's on-time % or delay is shown, so the table has no column for them.
    const table = screen.getByRole("table", { name: /Each operator's departures at this place/ });
    expect(within(table).getAllByRole("row")[0]).toHaveTextContent(/^OperatorDepartures observedCoverage$/);
    // The counts still rest on the stamp's sources and dedup rule.
    expect(screen.getByText("How the figures were made")).toBeInTheDocument();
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
  it("reads a bare place URL in the period ending at the newest data end among its operators", () => {
    vi.spyOn(hooks, "useAgencies").mockReturnValue({
      data: [agency(1, "2026-02-20"), agency(2, "2026-02-27"), agency(9, "2026-01-10")],
    } as unknown as ReturnType<typeof hooks.useAgencies>);
    localStorage.setItem("transit.lastAgency", "9");
    const hook = stubPlace();
    renderPage("/places/86319b5721cea2b6");
    // The last-chosen agency's end stands in until the operators are known.
    expect(hook).toHaveBeenCalledWith("86319b5721cea2b6", { date: "", dayType: "weekday", from: "2025-12-12", to: "2026-01-10" }, { enabled: true });
    expect(hook).toHaveBeenLastCalledWith("86319b5721cea2b6", { date: "", dayType: "weekday", from: "2026-01-29", to: "2026-02-27" });
    localStorage.removeItem("transit.lastAgency");
  });

  it("shows nothing for a bare place URL until its operators' data end is known", () => {
    vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: undefined, isPending: true } as unknown as ReturnType<typeof hooks.useAgencies>);
    const hook = stubPlace(place, { data: undefined });
    renderPage("/places/86319b5721cea2b6");
    // Only the disabled probe is asked for: no request goes out for a provisional period.
    expect(hook.mock.calls.every((call) => call[2]?.enabled === false)).toBe(true);
    expect(screen.getByText("Loading...")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Planned departures by hour" })).toBeNull();
  });

  it("keeps a period the URL states and asks for no provisional place", () => {
    vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: [agency(2, "2026-02-27")] } as unknown as ReturnType<typeof hooks.useAgencies>);
    const hook = stubPlace();
    renderPage();
    expect(hook).toHaveBeenCalledWith(expect.anything(), expect.anything(), { enabled: false });
    expect(hook).toHaveBeenLastCalledWith(expect.anything(), expect.objectContaining({ from: "2026-02-02", to: "2026-02-27" }));
  });

  it("states the period once, in the scope bar, not in the heading or the table caption", () => {
    stubPlace();
    renderPage();
    expect(screen.getByText("All operators", { selector: ".ui-page-header__eyebrow" })).toBeInTheDocument();
    const caption = screen.getByRole("table", { name: /Each operator's departures at this place/ }).querySelector("caption")!;
    expect(caption).toHaveTextContent(/^Each operator's departures at this place$/);
  });

  it("dims the figures while another period or day type loads", () => {
    stubPlace(place, { isPlaceholderData: true });
    renderPage();
    expect(screen.getByRole("heading", { name: "Planned departures by hour" }).closest("[aria-busy]")).toHaveAttribute("aria-busy", "true");
  });

  it("draws one bar per hour with a summary line of the day's service", () => {
    stubPlace();
    renderPage();
    expect(screen.getByTestId("place-summary")).toHaveTextContent(
      "First departure in the 6:00 hour, last in the 7:00 hour. Busiest is the 7:00 hour with 6 departures; the average interval is 12.0 min.",
    );
    const bars = screen.getAllByTestId("place-bar");
    expect(bars.map((b) => b.getAttribute("data-hour"))).toEqual(["6", "7"]);
    expect(bars[1]).toHaveAccessibleName("07:00–08:00 · 6 departures (A交通 4, B電鉄 2)");
  });

  it("leads with the day type's departures, each operator's share and what they are counted from", () => {
    stubPlace();
    renderPage();
    const lead = screen.getByRole("region", { name: "Weekday departures" });
    expect(within(lead).getByTestId("place-lead-total")).toHaveTextContent(/^10 departures$/);
    // Two operators read: the lead names them with their departures, in the chart's fixed order.
    const legend = within(lead).getByRole("list", { name: "Operators" });
    expect(within(legend).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["A交通 8", "B電鉄 2"]);
    expect(within(lead).getByText("From each operator's timetable in force on Feb 10, 2026, on its typical day.")).toBeInTheDocument();
    expect(lead.compareDocumentPosition(screen.getByTestId("place-summary")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("names the lead's day from the place it shows, not a day type still loading", () => {
    stubPlace({ ...place, day_type: "saturday" }, { isPlaceholderData: true });
    renderPage();
    expect(screen.getByRole("region", { name: "Saturday departures" })).toBeInTheDocument();
  });

  it("keeps the lead's day, date and left-out operators when the timetables read plan no departure", () => {
    stubPlace({ ...place, day_type: "saturday", combined: { hours: [], excluded: [3], gaps_unread: [] } }, { isPlaceholderData: true });
    renderPage();
    const lead = screen.getByRole("region", { name: "Saturday departures" });
    expect(within(lead).getByTestId("place-lead-total")).toHaveTextContent(/^0 departures$/);
    expect(within(lead).queryByRole("listitem")).not.toBeInTheDocument();
    expect(within(lead).getByText("C観光 is not counted, as its timetable could not be read.")).toBeInTheDocument();
    expect(within(lead).getByText("From each operator's timetable in force on Feb 10, 2026, on its typical day.")).toBeInTheDocument();
  });

  it("gives the lead no total when no operator's timetable could be read", () => {
    const unread = place.operators.map((o) => ({
      ...o,
      planned: { status: "no_timetable" as const, static_version_id: null, typical_day: null, departures: null, hours: null },
    }));
    stubPlace({ ...place, operators: unread, combined: { hours: [], excluded: [1, 2, 3], gaps_unread: [] } });
    renderPage();
    const lead = screen.getByRole("region", { name: "Weekday departures" });
    expect(within(lead).queryByTestId("place-lead-total")).not.toBeInTheDocument();
    expect(within(lead).getByText(/A交通.*B電鉄.*C観光/)).toBeInTheDocument();
  });

  it("groups the digits of each operator's departures in the lead", () => {
    const [a, b, c] = place.operators;
    const busy = { ...a, planned: { ...a.planned, departures: 1200, hours: [{ hour: 6, departures: 1200 }] } };
    stubPlace({
      ...place,
      operators: [busy, b, c],
      combined: { ...place.combined, hours: [{ hour: 6, departures: 1200, interval_min: 0.05, longest_gap_min: 1 }, { hour: 7, departures: 2, interval_min: 30, longest_gap_min: 30 }] },
    });
    renderPage();
    const lead = screen.getByRole("region", { name: "Weekday departures" });
    expect(within(lead).getByText("A交通 1,200")).toBeInTheDocument();
  });

  it("says in the lead whose timetables its total leaves out", () => {
    stubPlace();
    renderPage();
    const lead = screen.getByRole("region", { name: "Weekday departures" });
    expect(within(lead).getByText("C観光 is not counted, as its timetable could not be read.")).toBeInTheDocument();
  });

  it("says nothing left out when every operator's timetable was read", () => {
    stubPlace(soloPlace());
    renderPage();
    expect(screen.queryByText(/not counted/)).not.toBeInTheDocument();
  });

  it("names each operator a lone folded series draws, with its own departures", () => {
    const base = place.operators[0];
    const unread = { ...base.planned, status: "not_built" as const, departures: null, hours: null };
    const many = [1, 2, 3, 4, 5].map((id) => ({
      ...base,
      agency_id: id,
      agency_name: `O${id}`,
      planned: id <= 3 ? unread : { ...base.planned, hours: [{ hour: 7, departures: id }] },
    }));
    stubPlace({ ...place, operators: many, combined: { hours: [{ hour: 7, departures: 9, interval_min: 7, longest_gap_min: 9 }], excluded: [1, 2, 3], gaps_unread: [] } });
    renderPage();
    const lead = screen.getByRole("region", { name: "Weekday departures" });
    const items = within(within(lead).getByRole("list", { name: "Operators" })).getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual(["O4 4", "O5 5"]);
    expect(lead.querySelector(".place-chart__swatch")).toBeNull();
  });

  it("says the observed figures cover every day of the period, whatever the day type", () => {
    stubPlace();
    renderPage();
    const observed = screen.getByRole("heading", { name: "Observed, by operator" }).closest("section")!;
    expect(within(observed).getByText("These figures cover every day of the period, whatever the day type.")).toBeInTheDocument();
  });

  it("keeps how departures and intervals are counted in one closed disclosure", () => {
    stubPlace();
    renderPage();
    const how = screen.getByText("How departures and intervals are counted").closest("details")!;
    expect(how).not.toHaveAttribute("open");
    expect(within(how).getByText(/counts only the hours with a departure/)).toBeInTheDocument();
    expect(within(how).getByText(/Planned departures come from the timetables/)).toBeInTheDocument();
    expect(within(how).getByText("A交通: gtfs_a, typical day 2026-02-02")).toBeInTheDocument();
    // What could not be read stays in view.
    expect(within(how).queryByText("C観光: this timetable has not been computed yet")).not.toBeInTheDocument();
  });

  it("sets the day type from the scope bar's days, not from a control of its own", async () => {
    const hook = stubPlace();
    renderPage();
    expect(screen.queryByRole("combobox", { name: "Day type" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Days Weekday" }));
    await userEvent.click(within(screen.getByRole("radiogroup", { name: "Day type" })).getByRole("radio", { name: "Saturday" }));
    expect(hook).toHaveBeenLastCalledWith("86319b5721cea2b6", expect.objectContaining({ dayType: "saturday" }));
    expect(screen.getByRole("button", { name: "Days Saturday" })).toBeInTheDocument();
  });

  it("reads the day type from the URL and ignores the days another screen set", () => {
    const hook = stubPlace();
    renderPage("/places/86319b5721cea2b6?from=2026-02-02&to=2026-02-27&day_type=sunday_holiday&dow=sat");
    expect(screen.getByRole("button", { name: "Days Sunday & holiday" })).toBeInTheDocument();
    expect(hook).toHaveBeenLastCalledWith("86319b5721cea2b6", expect.objectContaining({ dayType: "sunday_holiday" }));
  });

  it("fills the hours between the first and last departure so a gap in service shows", () => {
    const [a, b, c] = place.operators;
    const gap = {
      ...place,
      operators: [{ ...a, planned: { ...a.planned, hours: [{ hour: 6, departures: 4 }, { hour: 9, departures: 2 }] } }, b, c],
      combined: {
        hours: [{ hour: 6, departures: 4, interval_min: 15, longest_gap_min: 15 }, { hour: 9, departures: 2, interval_min: 30, longest_gap_min: 30 }],
        excluded: [3],
        gaps_unread: [],
      },
    };
    stubPlace(gap);
    renderPage();
    const bars = screen.getAllByTestId("place-bar");
    expect(bars.map((x) => x.getAttribute("data-hour"))).toEqual(["6", "7", "8", "9"]);
    expect(bars[2]).toHaveAccessibleName("08:00–09:00 · 0 departures");
  });

  it("keeps the table as a collapsed view of the chart's figures", () => {
    stubPlace();
    renderPage();
    const summary = screen.getByText("View as a table");
    expect(summary.closest("details")).not.toHaveAttribute("open");
    expect(within(summary.closest("details")!).getByRole("table")).toBeInTheDocument();
  });

  it("with one operator, draws a single neutral fill, no swatch and no all-operators column", () => {
    stubPlace(soloPlace());
    renderPage();
    const lead = screen.getByRole("region", { name: "Weekday departures" });
    expect(within(lead).getByTestId("place-lead-total")).toHaveTextContent(/^8 departures$/);
    expect(within(lead).getByRole("listitem")).toHaveTextContent(/^A交通 8$/);
    expect(lead.querySelector(".place-chart__swatch")).toBeNull();
    expect(screen.getAllByTestId("place-bar")[0].querySelector(".place-seg--single")).not.toBeNull();
    const table = screen.getByRole("table", { name: /Planned departures on a typical day/ });
    expect(within(table).getAllByRole("row")[0]).toHaveTextContent("HourA交通Average interval (min)Longest wait (min)");
    expect(within(table).queryByText("All operators")).not.toBeInTheDocument();
  });

  it("drops the all-operators column whenever one timetable alone was read", () => {
    const [a, b, c] = place.operators;
    stubPlace({ ...place, operators: [a, { ...b, planned: { ...b.planned, status: "no_timetable" as const, hours: null } }, c], combined: { ...place.combined, excluded: [2, 3] } });
    renderPage();
    expect(screen.queryByText("All operators", { selector: "th" })).not.toBeInTheDocument();
  });

  it("folds operators beyond the validated slots into one neutral series", () => {
    const base = place.operators[0];
    const many = [1, 2, 3, 4, 5].map((id) => ({ ...base, agency_id: id, agency_name: `O${id}`, planned: { ...base.planned, hours: [{ hour: 7, departures: id }] } }));
    stubPlace({ ...place, operators: many, combined: { hours: [{ hour: 7, departures: 15, interval_min: 4, longest_gap_min: 9 }], excluded: [], gaps_unread: [] } });
    renderPage();
    const items = within(screen.getByRole("list", { name: "Operators" })).getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual(["O1 1", "O2 2", "O3 3", "Other (2 operators) 9"]);
    expect(screen.getByTestId("place-bar")).toHaveAccessibleName("07:00–08:00 · 15 departures (O1 1, O2 2, O3 3, Other (2 operators) 9)");
  });

  it("says why figures are withheld in one sentence with no nested colon", () => {
    stubPlace();
    renderPage();
    for (const note of within(screen.getByTestId("place-withheld")).getAllByRole("note")) {
      expect(note.textContent).not.toMatch(/:/);
    }
  });

  it("puts the map after the chart and before the tables", async () => {
    stubPlace();
    renderPage();
    const map = await screen.findByRole("img", { name: "Map of the stops at this place" });
    const chart = screen.getByTestId("place-summary");
    const observed = screen.getByRole("heading", { name: "Observed, by operator" });
    expect(chart.compareDocumentPosition(map) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(map.compareDocumentPosition(observed) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("collapses same-name stops of one operator into one row with a count", () => {
    const [a, b, c] = place.members;
    stubPlace({ ...place, members: [a, { ...a, stop_id: "K2" }, { ...a, stop_id: "K3" }, b, c] });
    renderPage();
    expect(screen.getByText("A交通: 紙屋町 (3 platforms)")).toBeInTheDocument();
    expect(screen.getAllByText(/紙屋町/).filter((el) => el.tagName === "LI")).toHaveLength(2);
    // The same name under another operator stays its own row.
    expect(screen.getByText("B電鉄: 紙屋町")).toBeInTheDocument();
  });

  it("names a collapsed row's platforms when each stop has its own code", () => {
    const [a, b, c] = place.members;
    const k = (stop_id: string, platform_code: string | null) => ({ ...a, stop_id, platform_code });
    stubPlace({ ...place, members: [k("K1", "10"), k("K2", "2"), k("K3", "1"), b, c] });
    renderPage();
    expect(screen.getByText("A交通: 紙屋町 (platforms 1, 2, 10)")).toBeInTheDocument();
  });

  it("keeps the count when a stop has no code or two name the same platform", () => {
    const [a, b, c] = place.members;
    const k = (stop_id: string, platform_code: string | null) => ({ ...a, stop_id, platform_code });
    stubPlace({ ...place, members: [k("K1", "1"), k("K2", null), b, c] });
    const { unmount } = renderPage();
    expect(screen.getByText("A交通: 紙屋町 (2 platforms)")).toBeInTheDocument();
    unmount();
    stubPlace({ ...place, members: [k("K1", "1"), k("K2", "1"), b, c] });
    const second = renderPage();
    expect(screen.getByText("A交通: 紙屋町 (2 platforms)")).toBeInTheDocument();
    second.unmount();
    stubPlace({ ...place, members: [k("K1", "2"), k("K2", "２"), b, c] });
    renderPage();
    expect(screen.getByText("A交通: 紙屋町 (2 platforms)")).toBeInTheDocument();
  });
});
