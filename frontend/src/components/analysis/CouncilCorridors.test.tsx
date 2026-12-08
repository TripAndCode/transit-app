import { describe, expect, it } from "vitest";
import { screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import i18n from "../../i18n";
import type { CouncilCorridor, CouncilCorridors, DefinitionMeta, ReportResponse } from "../../api/types";
import type { OperatorObserved } from "../../pages/places/placesApi";
import { renderWithProviders } from "../../test/renderWithProviders";
import { CouncilSummaryBlock } from "./CouncilSummaryBlock";
import { compareCouncilCorridors } from "../snapshotCompare";

type CouncilReport = Extract<ReportResponse, { report_type: "council_summary" }>;

const DEFINITION: DefinitionMeta = {
  preset: "standard_m1_p5",
  early_tolerance_sec: 60,
  late_tolerance_sec: 300,
  early_departure_sec: 60,
  exclusion_threshold_sec: 7200,
  measurement_point: "all_stops_all_observations",
  dedup_rule: "latest_observation_per_stop_event",
  method_version: "2026.11.0",
  source: "aggregates",
  built_at: null,
  value_basis: "feed_prediction",
  timetable_versions: null,
  source_mix: null,
};

function observed(over: Partial<OperatorObserved> = {}): OperatorObserved {
  return {
    samples: 1200, days: 20, shown: true, reason: "predicted_basis", on_time: 960, on_time_pct: 80, ci_low: 77.6,
    ci_high: 82.2, ci_half_width: 2.3, avg_delay_min: 1.4, observed_trips: 1200, coverage_planned_trips: 1500,
    planned_trips: 1600, delivered_missing: null, coverage_pct: 80, clamp_pct: 0,
    ...over,
  };
}

const CORRIDOR: CouncilCorridor = {
  id: 3,
  name: "広島駅–紙屋町",
  points: [
    { position: 0, place_id: "p0", state: "ok", name: "広島駅", lat: null, lon: null },
    { position: 1, place_id: null, state: "unresolved", name: null, lat: null, lon: null },
    { position: 2, place_id: "p2", state: "ok", name: "紙屋町", lat: null, lon: null },
  ],
  broken: true,
  planned: [
    { day_type: "weekday", trips: 14, own_trips: 12, own_share_pct: 85.7, not_read: [] },
    { day_type: "saturday", trips: 0, own_trips: 0, own_share_pct: null, not_read: [] },
    {
      day_type: "sunday_holiday",
      trips: 2,
      own_trips: null,
      own_share_pct: null,
      not_read: [{ agency_id: 1, agency_name: "A交通", status: "read_failed" }],
    },
  ],
  observed: [{ position: 0, place_id: "p0", observed: observed() }],
  others: [{ agency_id: 2, agency_name: "B電鉄" }],
};

function section(corridors: CouncilCorridor[] | null): CouncilCorridors {
  return {
    date: "2026-02-27",
    min_consecutive_places: 2,
    corridors,
    definition: null,
    comparability: { min_coverage_pct: 70, max_ci_half_width_pp: 3, max_clamp_pct: 5 },
  };
}

function report(corridors?: CouncilCorridors): CouncilReport {
  return {
    report_type: "council_summary",
    rendered_at: "2026-06-01T00:00:00Z",
    text: "Header\nOn time 80.0%.\n* A footnote\n\n[Corridors this operator runs along]\nWeekday planned trips: 14",
    rows: [[80, 1.4, 1200, 1600, 1500, 93.8, 1.0]],
    definition: DEFINITION,
    ctx: { from: "2026-02-02", to: "2026-02-27", dow: "all", time_band: "all" },
    ...(corridors === undefined ? {} : { corridors }),
  } as CouncilReport;
}

function show(r: CouncilReport) {
  return renderWithProviders(
    <MemoryRouter>
      <CouncilSummaryBlock report={r} />
    </MemoryRouter>,
  );
}

describe("CouncilSummaryBlock's corridors", () => {
  it("shows each corridor from its figures, never the server's corridor prose", () => {
    show(report(section([CORRIDOR])));
    const corridors = screen.getByRole("region", { name: "Corridors this operator runs along" });
    expect(screen.queryByText(/Weekday planned trips/)).toBeNull();
    expect(within(corridors).getByRole("link", { name: "広島駅–紙屋町" }).getAttribute("href")).toBe(
      "/corridors/3?from=2026-02-02&to=2026-02-27&date=2026-02-27",
    );
    expect(within(corridors).getByText("広島駅 → A place that can no longer be found → 紙屋町")).toBeTruthy();
    expect(within(corridors).getByText(/This corridor is broken/)).toBeTruthy();
    const planned = within(corridors).getByRole("table", { name: /Planned trips along the corridor/ });
    const [, weekday, saturday, sunday] = within(planned).getAllByRole("row");
    expect(within(weekday).getAllByRole("cell").map((c) => c.textContent)).toEqual(["Weekday", "14", "12", "85.7%"]);
    expect(within(saturday).getAllByRole("cell").map((c) => c.textContent)).toEqual(["Saturday", "0", "0", ""]);
    // An unread plan is unknown, never zero, and named with its reason.
    expect(within(sunday).getAllByRole("cell").map((c) => c.textContent)).toEqual(["Sunday & holiday", "2", "Unknown", ""]);
    expect(within(corridors).getByText(/A交通: its timetable could not be read just now/)).toBeTruthy();
  });

  it("gives the operator's own figures per place and names the others with no figure", () => {
    show(report(section([CORRIDOR])));
    const corridors = screen.getByRole("region", { name: "Corridors this operator runs along" });
    const own = within(corridors).getByRole("table", { name: /This operator's observed figures/ });
    expect(within(own).getAllByRole("columnheader")[0].textContent).toBe("Place");
    const [, station] = within(own).getAllByRole("row");
    expect(within(station).getAllByRole("cell")[0].textContent).toBe("広島駅");
    expect(station.textContent).toContain("80.0%");
    expect(within(corridors).getByText("Other operators running along it: B電鉄")).toBeTruthy();
    // Labelled with the note the council section keeps as its own.
    expect(within(corridors).getByText(i18n.t("reports.council.corridors.observed_note"))).toBeTruthy();
  });

  it("says no corridor is run along in one line, and an unread section is not that", () => {
    show(report(section([])));
    expect(screen.getByText("This operator runs along no corridor (calling at 2 or more of its neighbouring places in a row).")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("says an unread section could not be read", () => {
    show(report(section(null)));
    expect(screen.getByText("The corridors could not be read.")).toBeTruthy();
    expect(screen.queryByText(/runs along no corridor/)).toBeNull();
  });

  it("shows nothing of corridors for a report that has no section, such as an older snapshot", () => {
    show(report());
    expect(screen.queryByRole("region", { name: "Corridors this operator runs along" })).toBeNull();
    expect(screen.getByText("On time 80.0%.")).toBeTruthy();
    expect(screen.getByText("* A footnote")).toBeTruthy();
  });
});

describe("snapshot corridor comparison", () => {
  const compare = (before: CouncilCorridors | undefined, after: CouncilCorridors | undefined) =>
    compareCouncilCorridors(before, after, i18n.t);

  it("marks a changed corridor even when no headline figure changed", () => {
    const today = { ...CORRIDOR, planned: CORRIDOR.planned.map((day) => ({ ...day, trips: 18 })) };
    const result = compare(section([CORRIDOR]), section([today]));
    expect(result.marks).toEqual(new Map([[3, "changed"]]));
    expect(result.count).toBe(1);
  });

  it("compares displayed precision and ignores hidden observations and prose", () => {
    const today = {
      ...CORRIDOR,
      name: "Renamed corridor",
      planned: CORRIDOR.planned.map((day) => ({ ...day, own_share_pct: day.own_share_pct == null ? null : 85.74 })).reverse(),
      observed: [{ position: 0, place_id: "p0", observed: observed({ on_time_pct: 80.04, ci_low: 77.64, avg_delay_min: 1.44, days: 21, on_time: 999 }) }],
    };
    expect(compare(section([CORRIDOR]), section([today])).count).toBe(0);
  });

  it("compares each displayed observed value, interval and withheld reason", () => {
    for (const change of [{ samples: 1300 }, { on_time_pct: 82 }, { ci_low: 75 }, { avg_delay_min: 1.8 }, { coverage_pct: 75 }]) {
      const today = { ...CORRIDOR, observed: [{ position: 0, place_id: "p0", observed: observed(change) }] };
      expect(compare(section([CORRIDOR]), section([today])).marks.get(3)).toBe("changed");
    }
    const before = { ...CORRIDOR, observed: [{ position: 0, place_id: "p0", observed: observed({ shown: false }) }] };
    const hiddenChange = { ...before, observed: [{ position: 0, place_id: "p0", observed: observed({ shown: false, on_time_pct: 99, avg_delay_min: 8 }) }] };
    expect(compare(section([before]), section([hiddenChange])).count).toBe(0);
    const tooWide = (width: number) => ({ ...before, observed: [{ position: 0, place_id: "p0", observed: observed({ shown: false, reason: "ci_wide", ci_half_width: width }) }] });
    expect(compare(section([tooWide(3.1)]), section([tooWide(4.2)])).marks.get(3)).toBe("changed");
  });

  it("matches persistent ids across reordered corridors and marks additions and removals", () => {
    const other = { ...CORRIDOR, id: 8, name: "Other corridor" };
    expect(compare(section([CORRIDOR, other]), section([other, CORRIDOR])).count).toBe(0);
    expect(compare(section([CORRIDOR]), section([other])).marks).toEqual(new Map([[3, "snapshot"], [8, "today"]]));
  });

  it("does not interpret unread sections as deleted or added corridors", () => {
    for (const [before, after] of [[section([CORRIDOR]), section(null)], [section(null), section([CORRIDOR])], [section(null), section(null)]]) {
      expect(compare(before, after)).toEqual({ marks: new Map(), sectionMark: null, unavailable: true, count: 0 });
    }
  });

  it("distinguishes an older snapshot with no section from a known empty section", () => {
    expect(compare(undefined, undefined).count).toBe(0);
    expect(compare(undefined, section([]))).toEqual({ marks: new Map(), sectionMark: "today", unavailable: false, count: 1 });
    expect(compare(section([CORRIDOR]), undefined).marks.get(3)).toBe("snapshot");
    expect(compare(section([]), section([CORRIDOR])).marks.get(3)).toBe("today");
  });

  it("marks a changed place scope or unread-plan reason", () => {
    const newPlace = { ...CORRIDOR, points: CORRIDOR.points.map((point) => ({ ...point, place_id: "replacement" })) };
    expect(compare(section([CORRIDOR]), section([newPlace])).marks.get(3)).toBe("changed");
    const today = { ...CORRIDOR, planned: CORRIDOR.planned.map((day) => ({ ...day, not_read: day.not_read.map((o) => ({ ...o, status: "no_timetable" as const })) })) };
    expect(compare(section([CORRIDOR]), section([today])).marks.get(3)).toBe("changed");
  });

  it("marks a changed minimum-place scope even when both sections have no corridor rows", () => {
    expect(compare(section([]), { ...section([]), min_consecutive_places: 3 })).toEqual({
      marks: new Map(), sectionMark: "changed", unavailable: false, count: 1,
    });
  });
});
