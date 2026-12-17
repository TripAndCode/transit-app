import { describe, expect, it } from "vitest";
import { departureAxis, hourBars, legendSeries, operatorSeries, seriesTotals, serviceSummary } from "./placeChartModel";
import type { PlaceOperator, PlaceResponse } from "./placesApi";

function operator(id: number, hours: [number, number][] | null): PlaceOperator {
  return {
    agency_id: id,
    agency_name: `O${id}`,
    stop_ids: [],
    planned: {
      status: hours ? "ok" : "no_timetable",
      static_version_id: null,
      typical_day: null,
      departures: null,
      hours: hours ? hours.map(([hour, departures]) => ({ hour, departures })) : null,
    },
  } as unknown as PlaceOperator;
}

function placeOf(operators: PlaceOperator[]): PlaceResponse {
  const total = new Map<number, number>();
  for (const o of operators) for (const h of o.planned.hours ?? []) total.set(h.hour, (total.get(h.hour) ?? 0) + h.departures);
  const hours = [...total].sort(([a], [b]) => a - b).map(([hour, departures]) => ({ hour, departures, interval_min: 60 / departures, longest_gap_min: null }));
  return { operators, combined: { hours, excluded: [], gaps_unread: [] } } as unknown as PlaceResponse;
}

describe("operatorSeries", () => {
  it("assigns slots by agency id, not by the order given or by the figures", () => {
    const series = operatorSeries([operator(9, [[7, 50]]), operator(2, [[7, 1]]), operator(5, [[7, 3]])]);
    expect(series.map((s) => [s.agencyId, s.slot])).toEqual([[2, 1], [5, 2], [9, 3]]);
  });

  it("folds operators past the validated slots into one series with slot 0", () => {
    const series = operatorSeries([1, 2, 3, 4, 5].map((id) => operator(id, [[7, 1]])));
    expect(series.map((s) => s.slot)).toEqual([1, 2, 3, 0]);
    expect(series[3].operators.map((o) => o.agency_id)).toEqual([4, 5]);
  });

  it("keeps a survivor's slot when another operator's timetable cannot be read", () => {
    const both = legendSeries(placeOf([operator(1, [[7, 1]]), operator(2, [[7, 1]])]));
    const one = legendSeries(placeOf([operator(1, null), operator(2, [[7, 1]])]));
    expect(both.map((s) => [s.agencyId, s.slot])).toEqual([[1, 1], [2, 2]]);
    expect(one.map((s) => [s.agencyId, s.slot])).toEqual([[2, 2]]);
  });
});

describe("hourBars", () => {
  it("runs from the first to the last hour, zero between, and stacks by series", () => {
    const bars = hourBars(placeOf([operator(1, [[6, 4], [9, 2]]), operator(2, [[9, 1]])]));
    expect(bars.map((b) => [b.hour, b.departures])).toEqual([[6, 4], [7, 0], [8, 0], [9, 3]]);
    expect(bars[3].segments).toEqual([
      { agencyId: 1, slot: 1, departures: 2 },
      { agencyId: 2, slot: 2, departures: 1 },
    ]);
    expect(bars[1].segments).toEqual([]);
  });

  it("is empty when nothing departs", () => {
    expect(hourBars(placeOf([operator(1, [])]))).toEqual([]);
  });
});

describe("seriesTotals", () => {
  it("sums each series' departures over the day by slot, the folded operators together", () => {
    const bars = hourBars(placeOf([operator(1, [[6, 4], [9, 2]]), operator(2, [[9, 1]]), operator(3, [[7, 1]]), operator(4, [[7, 2]]), operator(5, [[8, 5]])]));
    expect(seriesTotals(bars)).toEqual(new Map([[1, 6], [2, 1], [3, 1], [0, 7]]));
  });

  it("leaves out a series with no departure", () => {
    expect(seriesTotals(hourBars(placeOf([operator(1, [[6, 4]]), operator(2, [])])))).toEqual(new Map([[1, 4]]));
  });
});

describe("serviceSummary", () => {
  it("gives the first and last hour, the earliest busiest hour on a tie, and the interval of the hours served", () => {
    const bars = hourBars(placeOf([operator(1, [[6, 4], [9, 4], [10, 2]])]));
    // 10 departures in 3 served hours: 60 * 3 / 10 = 18 minutes; hours 7 and 8 are not counted.
    expect(serviceSummary(bars)).toEqual({ firstHour: 6, lastHour: 10, busiestHour: 6, busiestDepartures: 4, averageIntervalMin: 18, totalDepartures: 10 });
  });

  it("is null without a departure", () => {
    expect(serviceSummary([])).toBeNull();
  });
});

describe("departureAxis", () => {
  it("rounds up to a step with at most four intervals", () => {
    expect(departureAxis(3)).toEqual({ top: 3, ticks: [0, 1, 2, 3] });
    expect(departureAxis(6)).toEqual({ top: 6, ticks: [0, 2, 4, 6] });
    expect(departureAxis(13)).toEqual({ top: 15, ticks: [0, 5, 10, 15] });
  });
});
