import type { ComponentType } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useSearchParams } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import { AgencyDataEndProvider } from "../../api/AgencyDataEndProvider";
import * as hooks from "../../api/hooks";
import { SCOPE_EXTRAS_NONE, useScope, type Scope } from "../../api/scope";
import type { ScopeCoverage, ScopeSummary } from "../../api/types";
import { DaysControl, EarlyControl, PeriodControl, RoutesControl, TimeControl, ToleranceControl, type ControlProps } from "./scopeControls";

const apply = () => screen.getByRole("button", { name: /^Apply/ });

const BASE_SCOPE: Scope = {
  ...SCOPE_EXTRAS_NONE,
  from: "2026-09-01",
  to: "2026-09-28",
  dow: "all",
  time_band: "all",
  service: "all",
  routes: [],
};

const TWO_ROUTES = [
  { route_id: "r101", route_short_name: "1", route_long_name: "Coast", route_code: "101", trip_headsigns: [] },
  { route_id: "r102", route_short_name: "2", route_long_name: "Hill", route_code: "102", trip_headsigns: [] },
];

/** Mounts a control directly on a given scope and update spy, bypassing
 *  useScope's URL binding -- so a test can assert on `update`'s call count and
 *  arguments precisely, which an integration mount through the URL cannot. */
function directMount(scope: Scope, update = vi.fn(), close?: () => void, Component: ComponentType<ControlProps> = RoutesControl) {
  vi.spyOn(hooks, "useRoutes").mockReturnValue({ data: TWO_ROUTES, isPending: false } as never);
  renderWithProviders(
    <MemoryRouter initialEntries={["/agencies/1/time"]}>
      <Routes>
        <Route path="/agencies/:agencyId/time" element={<Component scope={scope} update={update} close={close} />} />
      </Routes>
    </MemoryRouter>,
  );
  return update;
}

function Probe() {
  const [params] = useSearchParams();
  return <div data-testid="params">{params.toString()}</div>;
}

const SUMMARY: ScopeSummary = {
  earliest: "2026-06-01",
  latest: "2026-09-28",
  window_from: "2026-06-30",
  ctx: { from: "2026-09-01", to: "2026-09-28", dow: "all", time_band: "all" },
  days: [
    { date: "2026-09-27", avg_min: 1.2, samples: 100 },
    { date: "2026-09-28", avg_min: 2.0, samples: 100 },
  ],
  weekdays: [
    { dow: "mon", avg_min: 2.3, samples: 200 },
    { dow: "sat", avg_min: 5.1, samples: 50 },
  ],
  routes: [{ route_code: "101", avg_min: 1.0, samples: 300 }],
  tolerance: [
    { late_sec: 0, on_time_pct: 10 },
    { late_sec: 60, on_time_pct: 34 },
    { late_sec: 180, on_time_pct: 60 },
    { late_sec: 300, on_time_pct: 75 },
    { late_sec: 600, on_time_pct: 92 },
  ],
  day_types: ["weekday", "saturday", "sunday_holiday"],
  feed_missing: [],
};

/** 9/1..9/28, the feed holding no data on the given days. */
function septemberCoverage(missing: string[]): ScopeCoverage {
  const observed = Array.from({ length: 28 }, (_, i) => `2026-09-${String(i + 1).padStart(2, "0")}`).filter(
    (d) => !missing.includes(d),
  );
  return {
    days: 28,
    observed_days: observed.length,
    first_observed: observed[0] ?? null,
    last_observed: observed.at(-1) ?? null,
    missing,
    pending: [],
    ctx: { from: "2026-09-01", to: "2026-09-28", dow: "all", time_band: "all" },
  };
}

function Harness({ C, summary, coverage }: { C: ComponentType<ControlProps>; summary?: ScopeSummary; coverage?: ScopeCoverage }) {
  const [scope, update] = useScope();
  return <C scope={scope} update={update} summary={summary} coverage={coverage} />;
}

function mount(C: ComponentType<ControlProps>, search = "", summary?: ScopeSummary, coverage?: ScopeCoverage) {
  vi.spyOn(hooks, "useAgencies").mockReturnValue({
    data: [{ agency_id: 1, agency_name: "Aomori", feed_url: "", static_url: null, latest_data_date: "2026-09-28" }],
    isLoading: false,
  } as never);
  vi.spyOn(hooks, "useRoutes").mockReturnValue({
    data: [{ route_id: "r101", route_short_name: "1", route_long_name: "Coast", route_code: "101", trip_headsigns: [] }],
    isPending: false,
  } as never);
  renderWithProviders(
    <MemoryRouter initialEntries={[`/agencies/1/time${search}`]}>
      <Routes>
        <Route
          path="/agencies/:agencyId/time"
          element={
            <AgencyDataEndProvider>
              <Harness C={C} summary={summary} coverage={coverage} />
              <Probe />
            </AgencyDataEndProvider>
          }
        />
      </Routes>
    </MemoryRouter>,
  );
}

const params = () => new URLSearchParams(screen.getByTestId("params").textContent ?? "");

describe("scope controls", () => {
  afterEach(() => vi.restoreAllMocks());

  describe("days", () => {
    it("stages a tick without writing the scope, and only Apply writes it", async () => {
      mount(DaysControl);
      await userEvent.click(screen.getByRole("button", { name: "Mon" }));
      expect(params().has("dow")).toBe(false);
      await userEvent.click(apply());
      expect(params().get("dow")).toBe("tue,wed,thu,fri,sat,sun");
    });

    it("refuses to turn the last day off", async () => {
      directMount({ ...BASE_SCOPE, dow: "mon" }, vi.fn(), undefined, DaysControl);
      await userEvent.click(screen.getByRole("button", { name: "Mon" }));
      expect(screen.getByRole("button", { name: "Mon" })).toHaveAttribute("aria-pressed", "true");
      expect(apply()).toBeDisabled();
    });

    it("disables Apply while the draft matches the committed days, and again once a toggle is undone", async () => {
      const update = directMount({ ...BASE_SCOPE }, vi.fn(), undefined, DaysControl);
      expect(apply()).toBeDisabled();
      await userEvent.click(screen.getByRole("button", { name: "Mon" }));
      expect(apply()).toBeEnabled();
      await userEvent.click(screen.getByRole("button", { name: "Mon" }));
      expect(apply()).toBeDisabled();
      expect(update).not.toHaveBeenCalled();
    });

    it("discards the draft on Cancel, with no update call, and closes", async () => {
      const close = vi.fn();
      const update = directMount({ ...BASE_SCOPE }, vi.fn(), close, DaysControl);
      await userEvent.click(screen.getByRole("button", { name: "Mon" }));
      await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
      expect(screen.getByRole("button", { name: "Mon" })).toHaveAttribute("aria-pressed", "true");
      expect(update).not.toHaveBeenCalled();
      expect(close).toHaveBeenCalledTimes(1);
    });

    it("closes through the close prop on Apply", async () => {
      const close = vi.fn();
      directMount({ ...BASE_SCOPE }, vi.fn(), close, DaysControl);
      await userEvent.click(screen.getByRole("button", { name: "Mon" }));
      await userEvent.click(apply());
      expect(close).toHaveBeenCalledTimes(1);
    });

    it("discards a staged draft on a preset pick, even re-picking the already-checked preset", async () => {
      mount(DaysControl);
      await userEvent.click(screen.getByRole("button", { name: "Mon" }));
      expect(apply()).toBeEnabled();
      await userEvent.click(screen.getByRole("radio", { name: "All" }));
      expect(apply()).toBeDisabled();
      expect(screen.getByRole("button", { name: "Mon" })).toHaveAttribute("aria-pressed", "true");
    });

    it("unchecks the preset while a draft is pending, and restores it on Cancel", async () => {
      mount(DaysControl);
      expect(screen.getByRole("radio", { name: "All" })).toBeChecked();
      await userEvent.click(screen.getByRole("button", { name: "Mon" }));
      expect(screen.getByRole("radio", { name: "All" })).not.toBeChecked();
      await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
      expect(screen.getByRole("radio", { name: "All" })).toBeChecked();
    });

    it("shows the Apply label with the staged day count", async () => {
      mount(DaysControl);
      expect(screen.getByRole("button", { name: "Apply · 7 days" })).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Mon" }));
      expect(screen.getByRole("button", { name: "Apply · 6 days" })).toBeInTheDocument();
    });

    it("applies a preset and the timetable at once", async () => {
      mount(DaysControl);
      await userEvent.click(screen.getByRole("radio", { name: "Weekdays" }));
      expect(params().get("dow")).toBe("weekday");
      await userEvent.selectOptions(screen.getByRole("combobox", { name: "Timetable type" }), "平日");
      expect(params().get("service")).toBe("平日");
    });

    it("offers the timetables the agency's calendar splits the period into", () => {
      mount(DaysControl, "", { ...SUMMARY, day_types: ["weekday", "weekend_holiday"] });
      const select = screen.getByRole("combobox", { name: "Timetable type" });
      expect([...select.querySelectorAll("option")].map((o) => o.textContent)).toEqual([
        "All services",
        "Weekday",
        "Weekend/Holiday",
      ]);
    });

    it("offers weekday, Saturday and Sunday/holiday on a three-way feed", async () => {
      mount(DaysControl, "", SUMMARY);
      const select = screen.getByRole("combobox", { name: "Timetable type" });
      expect([...select.querySelectorAll("option")].map((o) => o.textContent)).toEqual([
        "All services",
        "Weekday",
        "Saturday",
        "Sunday/Holiday",
      ]);
      await userEvent.selectOptions(select, "土曜"); // i18n-ignore: query contract
      expect(params().get("service")).toBe("土曜"); // i18n-ignore: query contract
    });

    it("shows a Saturday link on a two-way feed as the weekend timetable, leaving the URL alone", () => {
      mount(DaysControl, "?service=%E5%9C%9F%E6%9B%9C", { ...SUMMARY, day_types: ["weekday", "weekend_holiday"] });
      expect(screen.getByRole("combobox", { name: "Timetable type" })).toHaveDisplayValue("Weekend/Holiday");
      expect(params().get("service")).toBe("土曜"); // i18n-ignore: query contract
    });

    it("keeps a legacy weekend-and-holiday link working on a three-way feed", () => {
      mount(DaysControl, "?service=%E5%9C%9F%E6%97%A5%E7%A5%9D", SUMMARY);
      const select = screen.getByRole("combobox", { name: "Timetable type" });
      expect(select).toHaveDisplayValue("Weekend/Holiday");
      expect(params().get("service")).toBe("土日祝"); // i18n-ignore: query contract
    });

    it("shows each weekday's mean delay once the data is in", () => {
      mount(DaysControl, "", SUMMARY);
      const mon = screen.getByRole("button", { name: "Mon 2.3 min" });
      // jsdom substitutes no var() and the token stylesheet is not loaded, so
      // the computed background is the initial value; the inline declaration
      // is what the component sets.
      expect(mon.querySelector<HTMLElement>(".scope-mini-bar")!.style.background).toBe("var(--d1)");
      expect(screen.getByRole("button", { name: "Sat 5.1 min" })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Tue" })).toBeInTheDocument();
    });

    it("says what the weekday colours mean once they show", () => {
      mount(DaysControl, "", SUMMARY);
      expect(screen.getByText("Colour = average delay on that weekday")).toBeInTheDocument();
    });

    it("explains no colours before there are any", () => {
      mount(DaysControl);
      expect(screen.queryByText("Colour = average delay on that weekday")).toBeNull();
    });

    it("marks the selected days", () => {
      mount(DaysControl, "?dow=weekend");
      expect(screen.getByRole("button", { name: "Sat" })).toHaveAttribute("aria-pressed", "true");
      expect(screen.getByRole("button", { name: "Mon" })).toHaveAttribute("aria-pressed", "false");
    });
  });

  describe("time", () => {
    it("selects no band while an hour range is set", () => {
      mount(TimeControl, "?hour=7-9");
      for (const radio of screen.getAllByRole("radio")) expect(radio).toHaveAttribute("aria-checked", "false");
    });

    it("picks a band and drops an hour range", async () => {
      mount(TimeControl, "?hour=7-9");
      await userEvent.click(screen.getByRole("radio", { name: "Morning (05–09)" }));
      expect(params().get("time_band")).toBe("morning");
      expect(params().has("hour")).toBe(false);
    });

    it("lays the bands out two to a row", () => {
      mount(TimeControl);
      expect(screen.getByRole("radiogroup")).toHaveStyle({ gridTemplateColumns: "repeat(2, 1fr)" });
    });

    it("makes no promises about features to come", () => {
      mount(TimeControl);
      expect(screen.queryByText(/arrives with/)).not.toBeInTheDocument();
    });
  });

  describe("period", () => {
    afterEach(() => vi.useRealTimers());

    it("shows the default period as the 30-day preset when the data stops before yesterday", () => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(new Date("2026-10-03T03:00:00Z"));
      mount(PeriodControl);
      expect(screen.getByRole("radio", { name: "Last 30 days" })).toHaveAttribute("aria-checked", "true");
    });

    it("ends the presets where the default period ends, leaving out a partial today", async () => {
      vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
      vi.setSystemTime(new Date("2026-09-29T03:00:00Z"));
      mount(PeriodControl, "", { ...SUMMARY, latest: "2026-09-29" });
      expect(screen.getByRole("radio", { name: "Last 30 days" })).toHaveAttribute("aria-checked", "true");
      await userEvent.click(screen.getByRole("radio", { name: "Last 7 days" }));
      expect(params().get("to")).toBe("2026-09-28");
    });

    it("anchors a preset on the agency's latest data", async () => {
      mount(PeriodControl);
      await userEvent.click(screen.getByRole("radio", { name: "Last 7 days" }));
      expect(params().get("from")).toBe("2026-09-22");
      expect(params().get("to")).toBe("2026-09-28");
    });

    it("offers two weeks and the whole collection once the data is in", async () => {
      mount(PeriodControl, "", SUMMARY);
      await userEvent.click(screen.getByRole("radio", { name: "Last 14 days" }));
      expect(params().get("from")).toBe("2026-09-15");
      await userEvent.click(screen.getByRole("radio", { name: "Since collection began" }));
      expect(params().get("from")).toBe("2026-06-01");
      expect(params().get("to")).toBe("2026-09-28");
    });

    it("draws the daily bars once the data is in, and nothing without it", () => {
      mount(PeriodControl, "", SUMMARY);
      expect(screen.getByRole("img", { name: "Daily mean delay" })).toBeInTheDocument();
    });

    it("says under the bars which of the period's days the feed holds no data on", () => {
      mount(PeriodControl, "?from=2026-09-01&to=2026-09-28", SUMMARY, septemberCoverage(["2026-09-01", "2026-09-02"]));
      expect(screen.getByText("Observed on 26 days (9/3 – 9/28). No data on 9/1 – 9/2.")).toBeInTheDocument();
    });

    it("says nothing about coverage when the feed holds data on every day", () => {
      mount(PeriodControl, "?from=2026-09-01&to=2026-09-28", SUMMARY, septemberCoverage([]));
      expect(screen.getByRole("img", { name: "Daily mean delay" })).toBeInTheDocument();
      expect(screen.queryByText(/^Observed on|^No data/)).toBeNull();
    });

    it("offers one choice per range when the collection spans exactly a preset", () => {
      mount(PeriodControl, "?from=2026-09-22&to=2026-09-28", { ...SUMMARY, earliest: "2026-09-22" });
      expect(screen.queryByRole("radio", { name: "Since collection began" })).toBeNull();
      expect(screen.getByRole("radio", { name: "Last 7 days" })).toHaveAttribute("aria-checked", "true");
    });

    it("lays the presets out two to a row", () => {
      mount(PeriodControl, "", SUMMARY);
      expect(screen.getByRole("radiogroup", { name: "Period" })).toHaveStyle({ gridTemplateColumns: "repeat(2, 1fr)" });
    });

    it("leaves out the bars and the collection preset without data", () => {
      mount(PeriodControl);
      expect(screen.queryByRole("img", { name: "Daily mean delay" })).toBeNull();
      expect(screen.queryByRole("radio", { name: "Since collection began" })).toBeNull();
    });

    it("ignores a start after the end", () => {
      mount(PeriodControl, "?from=2026-09-01&to=2026-09-10");
      fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-09-20" } });
      expect(params().get("from")).toBe("2026-09-01");
      fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-09-05" } });
      expect(params().get("from")).toBe("2026-09-05");
    });

    it("selects no preset while a custom range is set", () => {
      mount(PeriodControl, "?from=2026-09-01&to=2026-09-10");
      for (const radio of screen.getAllByRole("radio")) expect(radio).toHaveAttribute("aria-checked", "false");
    });
  });

  describe("tolerance", () => {
    it("applies presets, with five minutes, the industry window's, as the default", async () => {
      mount(ToleranceControl, "?late=60");
      expect(screen.getByRole("radio", { name: "1 min" })).toHaveAttribute("aria-checked", "true");
      await userEvent.click(screen.getByRole("radio", { name: "3 min" }));
      expect(params().get("late")).toBe("180");
      await userEvent.click(screen.getByRole("radio", { name: "5 min" }));
      expect(params().has("late")).toBe(false);
    });

    it("checks five minutes when the scope names no tolerance", () => {
      mount(ToleranceControl);
      expect(screen.getByRole("radio", { name: "5 min" })).toHaveAttribute("aria-checked", "true");
    });

    it("checks no preset while the tolerance is one the slider set", () => {
      mount(ToleranceControl, "?late=90");
      const group = screen.getByRole("radiogroup", { name: "Counted on time up to" });
      for (const radio of within(group).getAllByRole("radio")) expect(radio).toHaveAttribute("aria-checked", "false");
    });

    it("names each preset's on-time share once the data is in", () => {
      mount(ToleranceControl, "", SUMMARY);
      expect(screen.getByRole("radio", { name: "1 min 34% on time" })).toBeInTheDocument();
      expect(screen.getByRole("radio", { name: "3 min 60% on time" })).toBeInTheDocument();
      expect(screen.getByRole("radio", { name: "5 min 75% on time" })).toBeInTheDocument();
    });

    it("draws the on-time curve with a marker at the current tolerance", () => {
      mount(ToleranceControl, "?late=180", SUMMARY);
      const curve = screen.getByRole("img", { name: "On-time share by tolerance" });
      expect(curve.querySelector(".scope-curve__marker")?.getAttribute("cx")).toBe("72");
    });

    it("says the figures cover the whole day when a time band is set", () => {
      mount(ToleranceControl, "?time_band=morning", SUMMARY);
      expect(screen.getByText("These figures cover the whole day")).toBeInTheDocument();
    });

    it("stretches the curve to the slider's width and keeps the marker on it", () => {
      mount(ToleranceControl, "?late=900", SUMMARY);
      const curve = screen.getByRole("img", { name: "On-time share by tolerance" });
      expect(curve.getAttribute("preserveAspectRatio")).toBe("none");
      expect(curve.querySelector(".scope-curve__marker")?.getAttribute("cx")).toBe("240");
    });

    it("reads out the share at the current tolerance", () => {
      mount(ToleranceControl, "?late=180", SUMMARY);
      expect(screen.getByText("Up to 3 min late: 60% on time")).toBeInTheDocument();
    });

    it("labels the curve's axis: allowed lateness from 0 to 10 min", () => {
      mount(ToleranceControl, "", SUMMARY);
      const axis = document.querySelector(".scope-curve-axis")!;
      expect([...axis.children].map((c) => c.textContent)).toEqual(["0 min", "Allowed lateness", "10 min"]);
    });

    it("leaves out the whole-day note when there are no figures", () => {
      const empty: ScopeSummary = { ...SUMMARY, days: [], weekdays: [], routes: [], tolerance: [] };
      mount(ToleranceControl, "?time_band=morning", empty);
      expect(screen.queryByText("These figures cover the whole day")).toBeNull();
    });

    it("says the figures cover every stop when a stop is set", () => {
      mount(ToleranceControl, "?stop=S1", SUMMARY);
      expect(screen.getByText("These figures cover the whole day, every stop and both directions")).toBeInTheDocument();
    });

    it("draws no curve without the data", () => {
      mount(ToleranceControl);
      expect(screen.queryByRole("img", { name: "On-time share by tolerance" })).toBeNull();
    });

    it("limits early departures to one minute by default, and counts them all on request", async () => {
      mount(ToleranceControl);
      const group = screen.getByRole("radiogroup", { name: "Early departures" });
      const counted = within(group).getByRole("radio", { name: "Count early departures as on time" });
      const limited = within(group).getByRole("radio", { name: "Not on time if more than 1 min early" });
      expect(limited).toHaveAttribute("aria-checked", "true");
      expect(counted).toHaveAttribute("aria-checked", "false");
      await userEvent.click(counted);
      expect(params().get("early")).toBe("any");
      expect(counted).toHaveAttribute("aria-checked", "true");
      await userEvent.click(limited);
      expect(params().has("early")).toBe(false);
    });

    it("is the industry window, no more than one minute early and five late, with nothing set", () => {
      mount(ToleranceControl);
      expect(screen.getByRole("radio", { name: "5 min" })).toHaveAttribute("aria-checked", "true");
      expect(screen.getByRole("radio", { name: "Not on time if more than 1 min early" })).toHaveAttribute("aria-checked", "true");
      expect([params().get("early"), params().get("late")]).toEqual([null, null]);
    });

    it("reaches the legacy definition, every early departure and up to one minute late", async () => {
      mount(ToleranceControl);
      await userEvent.click(screen.getByRole("radio", { name: "1 min" }));
      await userEvent.click(screen.getByRole("radio", { name: "Count early departures as on time" }));
      expect([params().get("early"), params().get("late")]).toEqual(["any", "60"]);
    });

    it("says what an early tolerance neither choice names is, pressing neither", () => {
      mount(ToleranceControl, "?early=120");
      const group = screen.getByRole("radiogroup", { name: "Early departures" });
      for (const radio of within(group).getAllByRole("radio")) expect(radio).toHaveAttribute("aria-checked", "false");
      expect(screen.getByText("Now: early by up to 2 min")).toBeInTheDocument();
    });

    it("writes the slider only when the drag ends", () => {
      mount(ToleranceControl);
      const slider = screen.getByRole("slider", { name: "Counted on time up to" });
      fireEvent.change(slider, { target: { value: "240" } });
      expect(params().has("late")).toBe(false);
      fireEvent.pointerUp(slider);
      expect(params().get("late")).toBe("240");
    });

    it("keeps the applied preset checked until a drag onto another one lands", () => {
      mount(ToleranceControl);
      const slider = screen.getByRole("slider", { name: "Counted on time up to" });
      fireEvent.change(slider, { target: { value: "180" } });
      expect(screen.getByRole("radio", { name: "5 min" })).toHaveAttribute("aria-checked", "true");
      expect(screen.getByRole("radio", { name: "3 min" })).toHaveAttribute("aria-checked", "false");
      fireEvent.pointerUp(slider);
      expect(screen.getByRole("radio", { name: "3 min" })).toHaveAttribute("aria-checked", "true");
    });
  });

  describe("early", () => {
    it("offers the same early-departure choice as the tolerance control", async () => {
      mount(EarlyControl, "?early=any");
      expect(screen.getByRole("radio", { name: "Count early departures as on time" })).toHaveAttribute("aria-checked", "true");
      await userEvent.click(screen.getByRole("radio", { name: "Not on time if more than 1 min early" }));
      expect(params().has("early")).toBe(false);
    });

    it("stacks its sentence-long choices one to a row", () => {
      mount(EarlyControl);
      expect(screen.getByRole("radiogroup", { name: "Early departures" })).toHaveStyle({ gridTemplateColumns: "repeat(1, 1fr)" });
    });
  });

  describe("routes with data", () => {
    it("shows a route's mean delay beside it", () => {
      mount(RoutesControl, "", SUMMARY);
      expect(screen.getByText("1.0 min")).toBeInTheDocument();
    });

    it("shows nothing beside a route without the data", () => {
      mount(RoutesControl);
      expect(screen.queryByText("1.0 min")).toBeNull();
    });
  });

  describe("routes", () => {
    it("names its search box for assistive technology, not by placeholder alone", () => {
      mount(RoutesControl);
      expect(screen.getByRole("textbox", { name: "Search routes" })).toBeInTheDocument();
    });

    it("stages a tick without writing the scope, and only Apply writes it", async () => {
      mount(RoutesControl);
      await userEvent.click(screen.getByRole("button", { name: /^1 ?Coast$/ }));
      expect(params().has("routes")).toBe(false);
      await userEvent.click(screen.getByRole("button", { name: "Apply · 1 route" }));
      expect(params().get("routes")).toBe("101");
    });

    it("commits an empty draft as no filter at all, offered as showing all routes", async () => {
      mount(RoutesControl, "?routes=101");
      await userEvent.click(screen.getByRole("button", { name: /^1 ?Coast$/ }));
      const apply = screen.getByRole("button", { name: "Show all routes" });
      expect(apply).toBeEnabled();
      await userEvent.click(apply);
      expect(params().has("routes")).toBe(false);
    });

    it("commits the whole draft in exactly one update call, not one per tick", async () => {
      const update = directMount({ ...BASE_SCOPE, routes: [] });
      await userEvent.click(screen.getByRole("button", { name: /^1 ?Coast$/ }));
      await userEvent.click(screen.getByRole("button", { name: /^2 ?Hill$/ }));
      expect(update).not.toHaveBeenCalled();
      await userEvent.click(screen.getByRole("button", { name: "Apply · 2 routes" }));
      expect(update).toHaveBeenCalledTimes(1);
      expect(update).toHaveBeenCalledWith({ routes: ["101", "102"] });
    });

    it("disables Apply while the draft matches what is picked, including the same set reordered", async () => {
      directMount({ ...BASE_SCOPE, routes: ["101", "102"] });
      const apply = () => screen.getByRole("button", { name: /^Apply/ });
      expect(apply()).toBeDisabled();
      await userEvent.click(screen.getByRole("button", { name: /^1 ?Coast$/ })); // untick 101
      expect(apply()).toBeEnabled();
      await userEvent.click(screen.getByRole("button", { name: /^1 ?Coast$/ })); // re-tick, now ["102", "101"]
      expect(apply()).toBeDisabled();
    });

    it("discards the draft on Cancel, with no update call", async () => {
      const update = directMount({ ...BASE_SCOPE, routes: [] });
      await userEvent.click(screen.getByRole("button", { name: /^1 ?Coast$/ }));
      await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
      expect(update).not.toHaveBeenCalled();
    });

    it("closes through the close prop on Cancel", async () => {
      const close = vi.fn();
      directMount({ ...BASE_SCOPE, routes: [] }, vi.fn(), close);
      await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
      expect(close).toHaveBeenCalledTimes(1);
    });

    it("closes through the close prop on Apply", async () => {
      const close = vi.fn();
      directMount({ ...BASE_SCOPE, routes: [] }, vi.fn(), close);
      await userEvent.click(screen.getByRole("button", { name: /^1 ?Coast$/ }));
      await userEvent.click(screen.getByRole("button", { name: "Apply · 1 route" }));
      expect(close).toHaveBeenCalledTimes(1);
    });

    it("applies the draft on a clean Enter in the search field", async () => {
      const update = directMount({ ...BASE_SCOPE, routes: [] });
      await userEvent.click(screen.getByRole("button", { name: /^1 ?Coast$/ }));
      fireEvent.keyDown(screen.getByRole("textbox", { name: "Search routes" }), { key: "Enter" });
      expect(update).toHaveBeenCalledWith({ routes: ["101"] });
    });

    it("does nothing on Enter while the draft is unchanged, as the disabled Apply would", () => {
      const close = vi.fn();
      const update = directMount({ ...BASE_SCOPE, routes: ["101"] }, vi.fn(), close);
      fireEvent.keyDown(screen.getByRole("textbox", { name: "Search routes" }), { key: "Enter" });
      expect(update).not.toHaveBeenCalled();
      expect(close).not.toHaveBeenCalled();
    });

    it("keeps its search text after its own Apply, where it stays mounted in the pinned strip", async () => {
      mount(RoutesControl);
      const search = screen.getByRole("textbox", { name: "Search routes" });
      await userEvent.type(search, "Coast");
      await userEvent.click(screen.getByRole("button", { name: /^1 ?Coast$/ }));
      await userEvent.click(screen.getByRole("button", { name: "Apply · 1 route" }));
      expect(params().get("routes")).toBe("101");
      expect(screen.getByRole("textbox", { name: "Search routes" })).toHaveValue("Coast");
    });

    it("hands focus to the search field when a tray button removes itself", async () => {
      directMount({ ...BASE_SCOPE, routes: ["101", "102"] });
      await userEvent.click(screen.getByRole("button", { name: /^Remove route .*\(101\)$/ }));
      expect(screen.getByRole("textbox", { name: "Search routes" })).toHaveFocus();
      await userEvent.click(screen.getByRole("button", { name: "Clear" }));
      expect(screen.getByRole("textbox", { name: "Search routes" })).toHaveFocus();
    });
  });
});
