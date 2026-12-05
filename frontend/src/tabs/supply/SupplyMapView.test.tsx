import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { UseQueryResult } from "@tanstack/react-query";
import { renderWithProviders } from "../../test/renderWithProviders";
import i18n from "../../i18n";
import { formatDateRange } from "../../utils/format";
import { MemoryRouter } from "react-router-dom";
import * as hooks from "../../api/hooks";
import * as placesApi from "../../pages/places/placesApi";
import * as supplyApi from "./supplyApi";
import type { SupplyMapResponse, SupplyStopDetail } from "./supplyApi";
import { SupplyMapView } from "./SupplyMapView";
import { JAPAN_VIEW } from "../../styles/mapStyle";

type Handler = (event?: unknown) => void;
type Captured = {
  options: Record<string, unknown>;
  fitBounds: ReturnType<typeof vi.fn>;
  handlers: Record<string, Handler[]>;
  setStyle: ReturnType<typeof vi.fn>;
  setPaintProperty: ReturnType<typeof vi.fn>;
};
const maps: Captured[] = [];
let stopBoundsHook: { mock: { calls: unknown[][] } };

vi.mock("maplibre-gl", async () => {
  const mock = await import("../../test/maplibreMock");
  class CapturedMap extends mock.MockMap {
    fitBounds = vi.fn();
    setStyle = vi.fn();
    setPaintProperty = vi.fn();
    // The layer the view adds is there to repaint.
    getLayer = vi.fn(() => ({}) as unknown as undefined);
    constructor(options: Record<string, unknown>) {
      super(options);
      maps.push(this as unknown as Captured);
    }
  }
  return { ...mock, Map: CapturedMap };
});

const response: SupplyMapResponse = {
  date: "2026-04-06",
  day_type: "weekday",
  from_hour: 10,
  to_hour: 16,
  agencies: [
    {
      agency_id: 1,
      agency_name: "広島バス",
      status: "ok",
      static_version_id: "gtfs_static_20260401",
      typical_day: "2026-04-06",
      stops: {
        stop_id: ["S1", "S2", "S3"],
        lat: [34.39, 34.6, null],
        lon: [132.45, 132.7, null],
        departures: [24, 1, 0],
        longest_gap_min: [25, 240, 360],
      },
    },
    { agency_id: 2, agency_name: "芸陽バス", status: "not_built", static_version_id: "gtfs_static_20260402", typical_day: null, stops: null },
    { agency_id: 3, agency_name: "備北交通", status: "no_timetable", static_version_id: null, typical_day: null, stops: null },
  ],
};

const detail: SupplyStopDetail = {
  agency_id: 1,
  stop_id: "S1",
  stop_name: "紙屋町",
  departures: 24,
  per_hour: 4,
  longest_gap_min: 25,
  first_sec: 6 * 3600,
  last_sec: 24 * 3600 + 20 * 60,
  hours: [
    { hour: 10, departures: 4, observed: null },
    { hour: 11, departures: 4, observed: null },
  ],
  observed_window: null,
  definition: null,
};

const observed: SupplyStopDetail = {
  ...detail,
  hours: [
    {
      hour: 10,
      departures: 4,
      observed: {
        departures: 6,
        per_day: 2,
        on_time: 3,
        on_time_pct: 50,
        uncertain: true,
        avg_delay_min: 3.1,
        wait: { days: 2, p50_min: 7, p90_min: 12.5, scheduled_p50_min: 5, scheduled_p90_min: 9 },
      },
    },
    {
      hour: 11,
      departures: 4,
      observed: {
        departures: 0,
        per_day: 0,
        on_time: 0,
        on_time_pct: null,
        uncertain: false,
        avg_delay_min: null,
        wait: null,
      },
    },
  ],
  // Friday to Tuesday: three weekdays, the weekend between them in the span.
  observed_window: { first: "2026-03-27", last: "2026-03-31", days: 3 },
  definition: null,
};

function stubSupply(data: SupplyMapResponse | undefined, opened: SupplyStopDetail = detail) {
  vi.spyOn(placesApi, "usePlaceOfStop").mockReturnValue({ data: undefined } as unknown as UseQueryResult<{ place_id: string } | null>);
  vi.spyOn(supplyApi, "useSupplyStop").mockImplementation(
    (_query, stop) => ({ data: stop?.stopId === "S1" ? opened : undefined }) as unknown as UseQueryResult<SupplyStopDetail>,
  );
  return vi.spyOn(supplyApi, "useNetworkSupply").mockReturnValue({
    data,
    error: null,
    refetch: vi.fn(),
  } as unknown as UseQueryResult<SupplyMapResponse>);
}

function renderView() {
  return renderWithProviders(
    <MemoryRouter initialEntries={["/agencies/9/why"]}>
      <SupplyMapView />
    </MemoryRouter>,
  );
}

describe("SupplyMapView", () => {
  beforeEach(async () => {
    maps.length = 0;
    stopBoundsHook = vi.spyOn(hooks, "useStopBounds").mockReturnValue({ data: [140.6, 40.7, 140.9, 40.9] } as never);
    await i18n.changeLanguage("en");
  });
  afterEach(() => vi.restoreAllMocks());

  it("asks for a weekday 10:00 to 16:00 by default and summarises the stops", () => {
    const hook = stubSupply(response);
    renderView();
    expect(hook).toHaveBeenCalledWith({ date: "", dayType: "weekday", fromHour: 10, toHour: 16 });
    expect(screen.getByText("Operators read: 1 · stops: 3 · with a gap over 60 min: 2")).toBeInTheDocument();
    expect(screen.getByText("1 stop has no position in the current timetable and is not drawn.")).toBeInTheDocument();
  });

  it("names the operators it cannot show and why, never as zero", () => {
    stubSupply(response);
    renderView();
    expect(screen.getByText("芸陽バス: this timetable has not been computed yet")).toBeInTheDocument();
    expect(screen.getByText("備北交通: no timetable in force on this date")).toBeInTheDocument();
    expect(screen.getByText("広島バス: gtfs_static_20260401, typical day 2026-04-06")).toBeInTheDocument();
  });

  it("recounts the gaps against a chosen threshold and passes a chosen band on", async () => {
    const hook = stubSupply(response);
    renderView();
    await userEvent.selectOptions(screen.getByLabelText("Highlight gaps over"), "20");
    expect(screen.getByText("Operators read: 1 · stops: 3 · with a gap over 20 min: 3")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Day type"), "saturday");
    await userEvent.selectOptions(screen.getByLabelText("To"), "25");
    expect(hook).toHaveBeenLastCalledWith({ date: "", dayType: "saturday", fromHour: 10, toHour: 25 });
  });

  it("downloads the places to monitor for the map's band, against the map's gap when the list takes it", async () => {
    stubSupply(response);
    renderView();
    const excel = () => new URL(screen.getByRole("link", { name: /Places to monitor \(Excel\)/ }).getAttribute("href") ?? "", "http://x");
    expect(Object.fromEntries(excel().searchParams)).toEqual({
      day_type: "weekday",
      from_hour: "10",
      to_hour: "16",
      max_gap_min: "60",
      format: "xlsx",
      lang: "en",
    });
    await userEvent.selectOptions(screen.getByLabelText("Highlight gaps over"), "90");
    await userEvent.type(screen.getByLabelText("Comparison date (optional)"), "2025-06-11");
    expect(excel().searchParams.get("max_gap_min")).toBe("90");
    expect(excel().searchParams.get("compare")).toBe("2025-06-11");
    const csv = screen.getByRole("link", { name: /Places to monitor \(CSV\)/ }).getAttribute("href") ?? "";
    expect(new URL(csv, "http://x").searchParams.get("format")).toBe("csv");
    // A 30-minute highlight is shorter than the list decides exactly: it asks for an hour.
    await userEvent.selectOptions(screen.getByLabelText("Highlight gaps over"), "30");
    expect(excel().searchParams.get("max_gap_min")).toBe("60");
  });

  it("offers no list over a band no gap can outlast an hour in", async () => {
    stubSupply(response);
    renderView();
    await userEvent.selectOptions(screen.getByLabelText("To"), "11");
    expect(screen.queryByRole("link", { name: /Places to monitor/ })).not.toBeInTheDocument();
    expect(screen.getByText(/The list needs a band longer than an hour/)).toBeInTheDocument();
  });

  it("shows nothing of the last band once the band ends before it starts", async () => {
    stubSupply(response);
    renderView();
    await userEvent.selectOptions(screen.getByLabelText("From"), "16");
    await userEvent.selectOptions(screen.getByLabelText("To"), "10");
    expect(screen.getByRole("alert")).toHaveTextContent("The end must be after the start.");
    expect(screen.queryByText(/^Operators read:/)).not.toBeInTheDocument();
    expect(screen.queryByText(/has no position/)).not.toBeInTheDocument();
    expect(screen.queryByText(/芸陽バス/)).not.toBeInTheDocument();
  });

  it("opens a stop clicked on the map, its last departure past midnight", () => {
    stubSupply(response);
    renderView();
    const click = maps[0].handlers.click[0];
    act(() => click({ features: [{ properties: { key: "1:S1" } }] }));
    expect(
      screen.getByText("紙屋町: 24 departures in the hours (4 an hour), longest gap 25 min, first 6:00, last 24:20"),
    ).toBeInTheDocument();
    expect(supplyApi.useSupplyStop).toHaveBeenLastCalledWith(
      { date: "", dayType: "weekday", fromHour: 10, toHour: 16 },
      { agencyId: 1, stopId: "S1" },
    );
  });

  it("links an opened stop to its place, where every operator serving it is read", () => {
    stubSupply(response);
    const placeOf = vi.spyOn(placesApi, "usePlaceOfStop").mockReturnValue({
      data: { place_id: "86319b5721cea2b6" },
    } as unknown as UseQueryResult<{ place_id: string } | null>);
    renderWithProviders(
      <MemoryRouter initialEntries={["/agencies/9/why?from=2026-02-02&to=2026-02-27"]}>
        <SupplyMapView />
      </MemoryRouter>,
    );
    act(() => maps[0].handlers.click[0]({ features: [{ properties: { key: "1:S1" } }] }));
    expect(placeOf).toHaveBeenLastCalledWith(1, "S1");
    // The weekday read on the server's today: the day type goes along, no date,
    // and the period the supply map is read in.
    expect(screen.getByRole("link", { name: "All operators at this place →" })).toHaveAttribute(
      "href",
      "/places/86319b5721cea2b6?day_type=weekday&from=2026-02-02&to=2026-02-27",
    );
  });

  it("sets dashes beside each hour's planned departures when no day of its day type ran on the same timetable", () => {
    stubSupply(response);
    renderView();
    act(() => maps[0].handlers.click[0]({ features: [{ properties: { key: "1:S1" } }] }));
    expect(screen.getAllByRole("row").map((row) => row.textContent)).toEqual([
      "HourPlannedObserved a dayOn timeMean delayWait (min)",
      "10:004————",
      "11:004————",
    ]);
    expect(screen.getByText(/^Nothing observed:/)).toBeInTheDocument();
    expect(screen.queryByText(/^On time counts the observed departures only/)).not.toBeInTheDocument();
    expect(screen.queryByText(/^Wait is how long/)).not.toBeInTheDocument();
  });

  it("sets each hour's observed departures, on-time and waits beside its planned ones", () => {
    stubSupply(response, observed);
    renderView();
    act(() => maps[0].handlers.click[0]({ features: [{ properties: { key: "1:S1" } }] }));
    const rows = screen.getAllByRole("row").map((row) => row.textContent);
    expect(rows).toEqual([
      "HourPlannedObserved a dayOn timeMean delayWait (min)",
      "10:0042.050.0% (wide margin)3.1 min7.0 / 12.5 (5.0 / 9.0)",
      "11:0040.0———",
    ]);
    expect(screen.getByText("50.0%").closest("td")).toHaveAttribute("title", "6 observed over 3 days, 3 on time");
    expect(screen.getByText("7.0 / 12.5").closest("td")).toHaveAttribute(
      "title",
      "As run on 2 days: half of riders waited 7.0 min or less, 9 in 10 waited 12.5 min or less. As timetabled: 5.0 and 9.0 min.",
    );
    expect(screen.getByText(/^Wait is how long a rider arriving at a random moment/)).toBeInTheDocument();
    expect(
      screen.getByText(
        `Observed on the 3 days of this day type on the same timetable between ${formatDateRange("2026-03-27", "2026-03-31")}. The definition below covers that whole period.`,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(/^On time counts the observed departures only/)).toBeInTheDocument();
  });

  it("repaints rather than reloading the stops when the mode changes, and switches the legend", async () => {
    stubSupply(response);
    renderView();
    expect(screen.getByText("3 or more an hour")).toBeInTheDocument();
    const map = maps[0];
    map.setPaintProperty.mockClear();
    await userEvent.selectOptions(screen.getByLabelText("Show"), "gap");
    expect(screen.getByText("A gap over 60 min")).toBeInTheDocument();
    expect(screen.queryByText("3 or more an hour")).not.toBeInTheDocument();
    expect(map.setPaintProperty).toHaveBeenCalledWith(
      "supply-stops-circles",
      "circle-opacity",
      ["case", [">", ["get", "gap"], 60], 0.9, 0.18],
    );
  });

  it("restyles the basemap in the new language", async () => {
    stubSupply(response);
    renderView();
    await act(() => i18n.changeLanguage("ja"));
    expect(maps[0].setStyle).toHaveBeenCalledTimes(1);
    await act(() => i18n.changeLanguage("en"));
  });

  it("says when no operator's stops can be read", () => {
    stubSupply({ ...response, agencies: [response.agencies[2]] });
    renderView();
    expect(screen.getByText("No operator's stops can be read for this date and day type.")).toBeInTheDocument();
  });

  it("opens on the agency's stops, never on a fixed city", () => {
    stubSupply(undefined);
    renderView();
    expect(stopBoundsHook.mock.calls[0]).toEqual([9]);
    expect(maps[0].options).toMatchObject({ center: JAPAN_VIEW.center, zoom: JAPAN_VIEW.zoom });
    expect(maps[0].fitBounds).toHaveBeenCalledWith(
      [
        [140.6, 40.7],
        [140.9, 40.9],
      ],
      expect.objectContaining({ duration: 0 }),
    );
  });

  it("keeps the agency's stops framed once every operator's stops arrive", () => {
    stubSupply(response);
    renderView();
    expect(maps[0].fitBounds).toHaveBeenLastCalledWith(
      [
        [140.6, 40.7],
        [140.9, 40.9],
      ],
      expect.objectContaining({ duration: 0 }),
    );
  });

  it("frames the supply stops when the agency's own extent is unknown", () => {
    stopBoundsHook = vi.spyOn(hooks, "useStopBounds").mockReturnValue({ data: undefined } as never);
    stubSupply(response);
    renderView();
    expect(maps[0].fitBounds).toHaveBeenLastCalledWith(
      [
        [132.45, 34.39],
        [132.7, 34.6],
      ],
      expect.objectContaining({ duration: 0 }),
    );
  });
});
