import { describe, it, expect, vi, afterEach } from "vitest";
import { act, screen, fireEvent, within } from "@testing-library/react";
import { MemoryRouter, Routes, Route, Link } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import { BusTownPage } from "./BusTownPage";
import * as hooks from "../../api/hooks";
import * as mediaQuery from "../../hooks/useMediaQuery";
import * as replayModule from "./useBusTownReplay";
import * as playbackModule from "./useBusTownPlayback";
import { buildBusTownModel, mergeReplayWindows } from "./busTownModel";
import type { ReplayResponse } from "../../api/types";
import type { BusTownReplay } from "./useBusTownReplay";
import type { BusTownPlayback } from "./useBusTownPlayback";
import { formatDate } from "../../utils/format";
import { rememberScreenScope } from "../../api/screenScope";

const SAMPLE_WINDOW: ReplayResponse = {
  date: "2026-01-05",
  from_hour: 4,
  to_hour: 7,
  available_dates: ["2026-01-05", "2026-01-04"],
  departures_by_hour: [],
  stops: { id: ["s1", "s2"], lat: [35.0, 35.1], lon: [139.0, 139.1] },
  routes: [{ code: "R1", name: "Red Line", color: null }],
  trips: [{ trip_id: "t1", route_code: "R1", stop_idx: [0, 1], t: [4 * 3600, 4 * 3600 + 600], delay: [30, 400] }],
};

function nonEmptyReplay(overrides: Partial<BusTownReplay> = {}): BusTownReplay {
  const trips = mergeReplayWindows([SAMPLE_WINDOW]);
  return {
    loading: false,
    error: null,
    loaded: true,
    date: "2026-01-05",
    availableDates: ["2026-01-05", "2026-01-04"],
    departuresByHour: [
      { hour: 4, departures: 2 },
      { hour: 5, departures: 5 },
      { hour: 6, departures: 1 },
    ],
    originHour: 4,
    minSec: 4 * 3600,
    maxSec: 28 * 3600,
    playhead: 4 * 3600,
    model: buildBusTownModel(trips),
    trips,
    stopPoints: [{ id: "s1", lat: 35.0, lon: 139.0 }, { id: "s2", lat: 35.1, lon: 139.1 }],
    stopPairs: [{ lat0: 35.0, lon0: 139.0, lat1: 35.1, lon1: 139.1 }],
    routeNames: { R1: "Red Line" },
    ...overrides,
  };
}

function emptyReplay(overrides: Partial<BusTownReplay> = {}): BusTownReplay {
  return {
    loading: false,
    error: null,
    loaded: true,
    date: "2026-01-05",
    availableDates: ["2026-01-05"],
    departuresByHour: [],
    originHour: null,
    minSec: 4 * 3600,
    maxSec: 28 * 3600,
    playhead: 4 * 3600,
    model: new Map(),
    trips: new Map(),
    stopPoints: [],
    stopPairs: [],
    routeNames: {},
    ...overrides,
  };
}

function mockPlayback(overrides: Partial<BusTownPlayback> = {}): BusTownPlayback {
  return {
    playing: false,
    play: vi.fn(),
    pause: vi.fn(),
    seek: vi.fn(),
    canvasRef: vi.fn(),
    ...overrides,
  };
}

const dayLabel = (iso: string) => formatDate(iso, { year: false, weekday: true });

function dayButton(iso: string) {
  return within(screen.getByRole("group", { name: "Day to replay" })).getByRole("button", { name: dayLabel(iso) });
}

const LOCKED_REASON = "Bus Town replays one day you pick, so it uses no period, day, time or route condition.";

function renderBusTown(search = "") {
  renderWithProviders(
    <MemoryRouter initialEntries={[`/agencies/8/bus-town${search}`]}>
      <Routes>
        <Route path="/agencies/:agencyId/bus-town" element={<BusTownPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("BusTownPage", () => {
  afterEach(() => vi.restoreAllMocks());

  function setup(replay: BusTownReplay, playback = mockPlayback(), reducedMotion = false) {
    vi.spyOn(replayModule, "useBusTownReplay").mockReturnValue(replay);
    const playbackSpy = vi.spyOn(playbackModule, "useBusTownPlayback").mockReturnValue(playback);
    vi.spyOn(hooks, "useStopBounds").mockReturnValue({ data: [139.0, 35.0, 139.2, 35.2] } as never);
    vi.spyOn(mediaQuery, "useMediaQuery").mockReturnValue(reducedMotion);
    return { playbackSpy, playback };
  }

  it("renders the day's legend, canvas and both stat cards once loaded", () => {
    setup(nonEmptyReplay());
    renderBusTown();
    expect(screen.getByRole("img", { name: /schematic map/i })).toBeInTheDocument();
    expect(screen.getByText("On time right now")).toBeInTheDocument();
    expect(screen.getByText("Slowest route")).toBeInTheDocument();
    expect(screen.getByText(/Red Line/)).toBeInTheDocument();
    // The shared delay legend's own step labels.
    expect(screen.getByText("under 1.5 min")).toBeInTheDocument();
    expect(screen.getByText("5 min or more")).toBeInTheDocument();
  });

  it("toggles play and pause", () => {
    const { playback } = setup(nonEmptyReplay(), mockPlayback({ playing: false }));
    renderBusTown();
    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    expect(playback.play).toHaveBeenCalledTimes(1);
  });

  it("shows pause once playing", () => {
    setup(nonEmptyReplay(), mockPlayback({ playing: true }));
    renderBusTown();
    expect(screen.getByRole("button", { name: "Pause" })).toBeInTheDocument();
  });

  it("passes the pressed speed pill's value down to the playback hook", () => {
    const { playbackSpy } = setup(nonEmptyReplay());
    renderBusTown();
    fireEvent.click(screen.getByRole("button", { name: /6 simulated minutes per second/ }));
    const lastCall = playbackSpy.mock.calls.at(-1)!;
    expect(lastCall[0].speed).toBe(360);
  });

  it("seeks when the scrubber moves", () => {
    const { playback } = setup(nonEmptyReplay());
    renderBusTown();
    fireEvent.change(screen.getByRole("slider", { name: /scrub/i }), { target: { value: String(5 * 3600) } });
    expect(playback.seek).toHaveBeenCalledWith(5 * 3600);
  });

  it("gives the scrubber a spoken value matching the hidden clock overlay", () => {
    setup(nonEmptyReplay());
    renderBusTown();
    expect(screen.getByRole("slider", { name: /scrub/i })).toHaveAttribute("aria-valuetext", "04:00");
  });

  it("floats the clock readout inside the canvas's own frame", () => {
    setup(nonEmptyReplay());
    renderBusTown();
    expect(document.querySelector(".bus-town-canvas-frame .bus-town-clock")).toBeInTheDocument();
    expect(document.querySelector(".bus-town-canvas-frame .bus-town-clock")).toHaveTextContent("04:00");
  });

  it("shows the most-observed hour under the scrubber once the day's hourly totals arrive", () => {
    setup(nonEmptyReplay());
    renderBusTown();
    expect(screen.getByText("Most observations: 05:00")).toBeInTheDocument();
  });

  it("shows no hour strip for a day with no hourly aggregate yet", () => {
    setup(nonEmptyReplay({ departuresByHour: [] }));
    renderBusTown();
    expect(screen.queryByText(/Most observations/)).not.toBeInTheDocument();
  });

  it("lays every available day out as a button, the replayed one pressed", () => {
    setup(nonEmptyReplay());
    renderBusTown();
    const days = within(screen.getByRole("group", { name: "Day to replay" })).getAllByRole("button");
    expect(days.map((b) => b.textContent)).toEqual([dayLabel("2026-01-05"), dayLabel("2026-01-04")]);
    expect(dayButton("2026-01-05")).toHaveAttribute("aria-pressed", "true");
    expect(dayButton("2026-01-04")).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByText("You can pick from the 2 most recent days with observations.")).toBeInTheDocument();
  });

  it("presses the picked day once another is chosen", () => {
    setup(nonEmptyReplay());
    renderBusTown();
    fireEvent.click(dayButton("2026-01-04"));
    expect(dayButton("2026-01-04")).toHaveAttribute("aria-pressed", "true");
    expect(dayButton("2026-01-05")).toHaveAttribute("aria-pressed", "false");
  });

  it("keeps the picked day in the period while that day is still loading", () => {
    vi.spyOn(replayModule, "useBusTownReplay").mockImplementation((_agencyId, selectedDate) =>
      selectedDate === "2026-01-04" ? nonEmptyReplay({ date: null, loading: true, loaded: false }) : nonEmptyReplay(),
    );
    vi.spyOn(playbackModule, "useBusTownPlayback").mockReturnValue(mockPlayback());
    vi.spyOn(hooks, "useStopBounds").mockReturnValue({ data: [139.0, 35.0, 139.2, 35.2] } as never);
    vi.spyOn(mediaQuery, "useMediaQuery").mockReturnValue(false);
    renderBusTown();
    const before = screen.getByRole("button", { name: /^Period / }).textContent;
    fireEvent.click(dayButton("2026-01-04"));
    const during = screen.getByRole("button", { name: /^Period / }).textContent;
    expect(during).not.toBe(before);
    expect(during).toMatch(/1\/4|Jan 4/);
  });

  it("names no period while its first day is still loading, rather than one it does not use", () => {
    setup(nonEmptyReplay({ date: null, loading: true, loaded: false }));
    renderBusTown();
    expect(screen.getByRole("button", { name: /^Period / })).toHaveTextContent("Loading...");
  });

  it("names no period for an agency with no day to replay", () => {
    setup(emptyReplay({ date: null, availableDates: [] }));
    renderBusTown();
    expect(screen.getByRole("button", { name: /^Period / })).toHaveTextContent("No day");
  });

  it("calls a day with stop events but nothing to draw empty, not unrecorded", () => {
    setup(emptyReplay({ originHour: 4, departuresByHour: [{ hour: 7, departures: 30 }] }));
    renderBusTown();
    expect(screen.getByText("No buses ran that we can replay")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /There is no record to replay/ })).not.toBeInTheDocument();
  });

  it("locks the period, day, time and route conditions, saying why once", () => {
    setup(nonEmptyReplay());
    renderBusTown();
    for (const name of [/^Period /, /^Days All/, /^Time All day/, /^Routes All/]) {
      const chip = screen.getByRole("button", { name });
      expect(chip).toHaveAttribute("aria-disabled", "true");
      expect(chip).toHaveAccessibleDescription(LOCKED_REASON);
    }
    expect(screen.getAllByText(LOCKED_REASON)).toHaveLength(1);
  });

  it("leads up to Live, the screen it sits under, and no longer back to Pulse", () => {
    setup(nonEmptyReplay());
    renderBusTown();
    expect(screen.getByRole("link", { name: "Live" })).toHaveAttribute("href", "/agencies/8/live");
    expect(screen.queryByText(/Pulse/)).not.toBeInTheDocument();
  });

  it("leads up to Live as Live was last left, as the rail's Live stop does", () => {
    rememberScreenScope("8", "live", "routes=R1");
    try {
      setup(nonEmptyReplay());
      renderBusTown("?dow=weekday");
      expect(screen.getByRole("link", { name: "Live" })).toHaveAttribute("href", "/agencies/8/live?routes=R1");
    } finally {
      rememberScreenScope("8", "live", "");
    }
  });

  it("opens Time on the unreplayable day alone, not on conditions Bus Town never used", () => {
    setup(emptyReplay({ departuresByHour: [{ hour: 7, departures: 30 }] }));
    renderBusTown("?dow=weekday&time_band=am_peak&from=2026-06-01&to=2026-06-07");
    expect(screen.getByRole("link", { name: "Open this day on Time" })).toHaveAttribute(
      "href",
      "/agencies/8/time?from=2026-01-05&to=2026-01-05",
    );
  });

  it("says a day with nothing to replay has no record, and offers its day on Time instead", () => {
    setup(emptyReplay({ departuresByHour: [{ hour: 7, departures: 30 }] }));
    renderBusTown();
    expect(
      screen.getByRole("heading", { name: `There is no record to replay for ${dayLabel("2026-01-05")}` }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "This day's observations per hour are still in the aggregates, but the original records that move each bus stop by stop could not be found.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open this day on Time" })).toHaveAttribute(
      "href",
      "/agencies/8/time?from=2026-01-05&to=2026-01-05",
    );
    expect(screen.queryByText("On time right now")).not.toBeInTheDocument();
  });

  it("shows how many observations each hour of an unreplayable day still holds", () => {
    setup(
      emptyReplay({
        departuresByHour: [
          { hour: 6, departures: 400 },
          { hour: 7, departures: 2118 },
          { hour: 8, departures: 900 },
        ],
      }),
    );
    renderBusTown();
    expect(screen.getByRole("heading", { name: `Observations per hour on ${dayLabel("2026-01-05")}` })).toBeInTheDocument();
    expect(screen.getByText("Most observations fall in the 7:00 hour (2,118).")).toBeInTheDocument();
  });

  it("drops the aggregate sentence when an unreplayable day has no hourly totals either", () => {
    setup(emptyReplay());
    renderBusTown();
    expect(
      screen.getByText("The original records that move each bus stop by stop could not be found for this day."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Observations per hour/)).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open this day on Time" })).not.toBeInTheDocument();
  });

  it("shows an error banner when the day fails to load", () => {
    setup(emptyReplay({ date: null, error: new Error("boom"), loaded: false }));
    renderBusTown();
    expect(screen.getByRole("alert")).toBeInTheDocument();
  });

  it("opens paused under reduced motion, but play still works", () => {
    const { playbackSpy } = setup(nonEmptyReplay(), mockPlayback({ playing: false }), true);
    renderBusTown();
    const lastCall = playbackSpy.mock.calls.at(-1)!;
    expect(lastCall[0].autoplay).toBe(false);
    expect(screen.getByRole("button", { name: "Play" })).toBeInTheDocument();
  });

  it("shows a note that positions between stops are estimated", () => {
    setup(nonEmptyReplay());
    renderBusTown();
    expect(screen.getByText("Positions between stops are estimated.")).toBeInTheDocument();
  });

  it("shows the day picker in the empty state so another day can still be chosen", () => {
    setup(emptyReplay());
    renderBusTown();
    expect(screen.getByRole("heading", { name: /There is no record to replay/ })).toBeInTheDocument();
    expect(dayButton("2026-01-05")).toBeInTheDocument();
  });

  it("shows the day picker in the error state so another day can still be chosen", () => {
    setup(emptyReplay({ date: null, error: new Error("boom"), loaded: false }));
    renderBusTown();
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(dayButton("2026-01-05")).toBeInTheDocument();
  });

  it("keys the playback loop's restart on the picked day, not the resolved one", () => {
    const { playbackSpy } = setup(nonEmptyReplay({ date: "2026-01-05" }));
    renderBusTown();
    expect(playbackSpy.mock.calls.at(-1)![0].dayKey).toBeNull();

    fireEvent.click(dayButton("2026-01-04"));
    expect(playbackSpy.mock.calls.at(-1)![0].dayKey).toBe("2026-01-04");
  });

  it("resets the playhead to null when another day is picked, so it re-resolves to that day's own first departure", () => {
    const { playbackSpy } = setup(nonEmptyReplay());
    const replaySpy = vi.mocked(replayModule.useBusTownReplay);
    renderBusTown();

    // Stand in for playback having advanced the playhead away from null,
    // the way the real playback loop's own `setSec` calls would.
    const setSec = playbackSpy.mock.calls.at(-1)![0].setSec;
    act(() => setSec(6 * 3600));
    expect(replaySpy.mock.calls.at(-1)![2]).toBe(6 * 3600);

    fireEvent.click(dayButton("2026-01-04"));

    const lastCall = replaySpy.mock.calls.at(-1)!;
    expect(lastCall[1]).toBe("2026-01-04");
    expect(lastCall[2]).toBeNull();
  });

  it("resets the picked date when the agency switches", () => {
    setup(nonEmptyReplay());
    const replaySpy = vi.mocked(replayModule.useBusTownReplay);

    renderWithProviders(
      <MemoryRouter initialEntries={["/agencies/8/bus-town"]}>
        <Routes>
          <Route
            path="/agencies/:agencyId/bus-town"
            element={
              <>
                <Link to="/agencies/9/bus-town">switch agency</Link>
                <BusTownPage />
              </>
            }
          />
        </Routes>
      </MemoryRouter>,
    );

    fireEvent.click(dayButton("2026-01-04"));
    expect(replaySpy.mock.calls.at(-1)![0]).toBe(8);
    expect(replaySpy.mock.calls.at(-1)![1]).toBe("2026-01-04");

    fireEvent.click(screen.getByText("switch agency"));
    expect(replaySpy.mock.calls.at(-1)![0]).toBe(9);
    expect(replaySpy.mock.calls.at(-1)![1]).toBeNull();
  });
});
