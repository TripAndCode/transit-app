import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, within } from "@testing-library/react";
import type { UseQueryResult } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import i18n from "../../i18n";
import * as corridorsApi from "./corridorsApi";
import type { CorridorSegmentsResponse, StretchOperator } from "./corridorsApi";
import { CorridorSegments } from "./CorridorSegments";

function operator(over: Partial<StretchOperator>): StretchOperator {
  return {
    agency_id: 1, agency_name: "A交通", status: "read", unavailable_reason: null, last_checked: null,
    value_basis: "feed_prediction", samples: 42, run_p50_sec: 200, scheduled_run_sec: 120, excess_sec: 80, slow_weeks: 3,
    routes: ["R1"],
    ...over,
  };
}

const none = { operators: [] };

const segments: CorridorSegmentsResponse = {
  id: 3,
  name: "広島駅–紙屋町",
  day_type: "weekday",
  time_band: "morning",
  weeks: ["2026-02-16", "2026-02-23", "2026-03-02", "2026-03-09", "2026-03-16", "2026-03-23", "2026-03-30", "2026-04-06"],
  thresholds: { excess_sec: 60, min_scheduled_sec: 60, min_weeks: 3, min_samples: 21 },
  points: [
    { position: 0, place_id: "p0", state: "ok", name: "広島駅", lat: 34.3975, lon: 132.4753 },
    { position: 1, place_id: "p1", state: "ok", name: "八丁堀", lat: 34.394, lon: 132.4617 },
    { position: 2, place_id: "p2", state: "ok", name: "紙屋町", lat: 34.3955, lon: 132.4558 },
  ],
  stretches: [
    { from_position: 0, to_position: 1, directions: { forward: none, reverse: none } },
    {
      from_position: 1,
      to_position: 2,
      directions: {
        forward: {
          operators: [
            operator({}),
            operator({ agency_id: 2, agency_name: "B電鉄", status: "too_few_runs", samples: 20, run_p50_sec: null, scheduled_run_sec: null, excess_sec: null, slow_weeks: 0 }),
            operator({ agency_id: 3, agency_name: "C観光", status: "unavailable", unavailable_reason: "never_probed", samples: null, run_p50_sec: null, scheduled_run_sec: null, excess_sec: null, slow_weeks: 0 }),
          ],
        },
        reverse: {
          operators: [
            operator({ status: "no_direct_pair", samples: null, run_p50_sec: null, scheduled_run_sec: null, excess_sec: null, slow_weeks: 0 }),
            operator({ agency_id: 2, agency_name: "B電鉄", status: "no_runs_newest_week", samples: null, run_p50_sec: null, scheduled_run_sec: null, excess_sec: null, slow_weeks: 0 }),
            operator({ agency_id: 3, agency_name: "C観光", slow_weeks: 1, run_p50_sec: 150, excess_sec: 30 }),
          ],
        },
      },
    },
  ],
};

function stub(data: CorridorSegmentsResponse | undefined = segments) {
  return vi
    .spyOn(corridorsApi, "useCorridorSegments")
    .mockReturnValue({ data, error: null, refetch: vi.fn() } as unknown as UseQueryResult<CorridorSegmentsResponse>);
}

function render(entry = "/corridors/3") {
  return renderWithProviders(
    <MemoryRouter initialEntries={[entry]}>
      <CorridorSegments corridorId="3" />
    </MemoryRouter>,
  );
}

function group(name: string): HTMLElement {
  const header = screen.getByRole("rowheader", { name });
  const body = header.closest("tbody");
  if (!body) throw new Error(`no group ${name}`);
  return body;
}

describe("CorridorSegments", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("en");
  });
  afterEach(() => vi.restoreAllMocks());

  it("asks for the URL's band and days, and changes them", () => {
    const hook = stub();
    render("/corridors/3?segment_band=evening&segment_days=weekend_holiday");

    expect(hook).toHaveBeenLastCalledWith("3", "evening", "weekend_holiday");
    fireEvent.change(screen.getByLabelText("Days"), { target: { value: "weekday" } });
    expect(hook).toHaveBeenLastCalledWith("3", "evening", "weekday");
  });

  it("shows each operator's own figures side by side, in the order given", () => {
    stub();
    render();

    const rows = within(group("八丁堀 → 紙屋町")).getAllByRole("row").slice(1);
    expect(rows.map((r) => within(r).getAllByRole("cell")[0].textContent)).toEqual(["A交通", "B電鉄", "C観光"]);
    expect(within(rows[0]).getAllByRole("cell").map((c) => c.textContent)).toEqual(["A交通", "200", "120", "80", "3 (slow for weeks)", "42"]);
  });

  it("says why an operator has no figure, never showing one", () => {
    stub();
    render();

    const forward = within(group("八丁堀 → 紙屋町"));
    expect(forward.getByText("Too few runs to read: 20 in the newest week, 21 needed.")).toBeTruthy();
    expect(forward.getByText(/not confirmed to send arrival times/)).toBeTruthy();
    const reverse = within(group("紙屋町 → 八丁堀"));
    expect(reverse.getByText(/^Not read: none of its timetables/)).toBeTruthy();
    expect(reverse.getByText("No run observed in the newest week.")).toBeTruthy();
    const b = forward.getAllByRole("row").find((r) => r.textContent?.startsWith("B電鉄"));
    expect(b && within(b).getAllByRole("cell")).toHaveLength(2);
  });

  it("says a planned pair with no observed run is unobserved, not missing", () => {
    const forward = segments.stretches[1].directions.forward;
    stub({
      ...segments,
      stretches: [
        segments.stretches[0],
        {
          ...segments.stretches[1],
          directions: {
            ...segments.stretches[1].directions,
            forward: { operators: [{ ...forward.operators[0], status: "no_observed_runs", samples: null, run_p50_sec: null, scheduled_run_sec: null, excess_sec: null, slow_weeks: 0 }] },
          },
        },
      ],
    });
    render();

    const group1 = within(group("八丁堀 → 紙屋町"));
    expect(group1.getByText(/^No run observed in these weeks on a stop pair running directly/)).toBeTruthy();
    expect(group1.queryByText(/^Not read/)).toBeNull();
  });

  it("marks a streak short of the rule as a plain count", () => {
    stub();
    render();

    expect(screen.getByText(/newest 3 or more weeks in a row were slow/)).toBeTruthy();

    const c = within(group("紙屋町 → 八丁堀"))
      .getAllByRole("row")
      .find((r) => r.textContent?.startsWith("C観光"));
    expect(c && within(c).getAllByRole("cell")[4].textContent).toBe("1");
  });

  it("says when no operator has stops at both places of a stretch", () => {
    stub();
    render();

    expect(within(group("広島駅 → 八丁堀")).getByText("No operator has stops at both places.")).toBeTruthy();
  });

  it("says a repeated point breaks the corridor too", () => {
    stub({ ...segments, points: segments.points.map((p) => (p.position === 2 ? { ...p, state: "repeated" } : p)), stretches: [] });
    render();

    expect(screen.getByText(/or repeats an earlier one, so the stretches across it are not read/)).toBeTruthy();
  });

  it("says a broken corridor's stretches across the break are not read", () => {
    stub({ ...segments, points: segments.points.map((p) => (p.position === 1 ? { ...p, place_id: null, state: "unresolved", name: null } : p)), stretches: [] });
    render();

    expect(screen.getByText("No two neighbouring places of the corridor can be read.")).toBeTruthy();
    expect(screen.getByText(/the stretches across it are not read/)).toBeTruthy();
  });

  it("states the figures' basis in one line and keeps how stretches are read in a closed disclosure", () => {
    stub();
    render();

    const basis = screen.getByText("Estimates from each operator's predicted delays, not observed passages; never added up across operators.");
    expect(basis.closest("details")).toBeNull();
    const how = screen.getByText("How stretches are read").closest("details")!;
    expect(how).not.toHaveAttribute("open");
    expect(within(how).getByText(/ranking stretches by minutes lost waits for observed vehicle positions/)).toBeTruthy();
    expect(within(how).getByText(/newest 3 or more weeks in a row were slow/)).toBeTruthy();
    expect(within(how).getByText(/is read from the stop pairs of each operator's timetable/)).toBeTruthy();
  });
});
