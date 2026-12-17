import { describe, expect, it } from "vitest";
import { hourBars } from "../places/placeChartModel";
import type { CorridorResponse, PairDirection } from "./corridorsApi";
import { corridorChartSource, pairSummary } from "./corridorPlanModel";

function operator(id: number, hours: [number, number][] | null) {
  return {
    agency_id: id,
    agency_name: `O${id}`,
    planned: {
      status: hours ? "ok" : "no_timetable",
      static_version_id: null,
      typical_day: null,
      trips: hours ? hours.reduce((sum, [, trips]) => sum + trips, 0) : null,
      untimed: hours ? 0 : null,
      hours: hours ? hours.map(([hour, trips]) => ({ hour, trips })) : null,
      routes: hours ? ["R"] : null,
    },
    definition: null,
  };
}

function corridorOf(operators: ReturnType<typeof operator>[]): CorridorResponse {
  const total = new Map<number, number>();
  for (const o of operators) for (const h of o.planned.hours ?? []) total.set(h.hour, (total.get(h.hour) ?? 0) + h.trips);
  const hours = [...total].sort(([a], [b]) => a - b).map(([hour, trips]) => ({ hour, trips }));
  return { operators, combined: { hours, trips: null, excluded: [] } } as unknown as CorridorResponse;
}

describe("corridorChartSource", () => {
  it("reads trips as the chart's departures and keeps an unread operator unread", () => {
    const source = corridorChartSource(corridorOf([operator(2, [[7, 3]]), operator(5, null)]));
    expect(source.operators).toEqual([
      { agency_id: 2, agency_name: "O2", planned: { hours: [{ hour: 7, departures: 3 }] } },
      { agency_id: 5, agency_name: "O5", planned: { hours: null } },
    ]);
    expect(source.combined.hours).toEqual([{ hour: 7, departures: 3 }]);
  });

  it("stacks the corridor's hours by operator, slots by agency id", () => {
    const bars = hourBars(corridorChartSource(corridorOf([operator(9, [[7, 1]]), operator(2, [[6, 2], [7, 4]])])));
    expect(bars.map((b) => [b.hour, b.departures])).toEqual([[6, 2], [7, 5]]);
    expect(bars[1].segments).toEqual([
      { agencyId: 2, slot: 1, departures: 4 },
      { agencyId: 9, slot: 2, departures: 1 },
    ]);
  });
});

function direction(hours: [number, number, number | null][]): PairDirection {
  return {
    departures: hours.reduce((sum, [, d]) => sum + d, 0),
    not_read: [],
    hours: hours.map(([hour, departures, longest]) => ({ hour, departures, interval_min: 60 / departures, longest_gap_min: longest })),
    run_min_median: null,
    operators: [],
  };
}

describe("pairSummary", () => {
  it("gives the span, the per-hour range and the longest wait", () => {
    expect(pairSummary(direction([[7, 6, 15], [8, 4, 20], [9, 5, 12]]))).toEqual({
      firstHour: 7,
      lastHour: 9,
      minPerHour: 4,
      maxPerHour: 6,
      quietHours: 0,
      longest: { minutes: 20, hour: 8 },
    });
  });

  it("takes the earliest hour on a tie for the longest wait", () => {
    expect(pairSummary(direction([[7, 4, 15], [8, 4, 15]]))?.longest).toEqual({ minutes: 15, hour: 7 });
  });

  it("counts the hours inside the span with no departure", () => {
    const summary = pairSummary(direction([[7, 2, 30], [10, 3, 25]]));
    expect(summary?.quietHours).toBe(2);
    expect([summary?.minPerHour, summary?.maxPerHour]).toEqual([2, 3]);
  });

  it("has no longest wait when no hour has two departures", () => {
    expect(pairSummary(direction([[7, 1, null], [8, 1, null]]))?.longest).toBeNull();
  });

  it("says nothing when the direction is unread, empty or untimed", () => {
    expect(pairSummary({ ...direction([]), departures: null })).toBeNull();
    expect(pairSummary(direction([]))).toBeNull();
    expect(pairSummary({ ...direction([]), departures: 3 })).toBeNull();
  });
});
