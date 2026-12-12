import { describe, expect, it } from "vitest";
import type { RouteShapeStop } from "../../api/types";
import { barShare, matchedPrevious, orderedStops, stopBarScale, stopSamplesRange } from "./stopSeries";

function stop(stop_sequence: number, avg_min: number | null, samples: number): RouteShapeStop {
  return { stop_sequence, stop_name: `Stop ${stop_sequence}`, lon: 0, lat: 0, avg_min, samples };
}

describe("stopBarScale", () => {
  it("rounds the largest mean up to the next five minutes", () => {
    expect(stopBarScale([stop(1, 2, 9), stop(2, 11.9, 9)])).toEqual({ max: 15, ticks: [0, 5, 10, 15] });
  });

  it("never draws less than ten minutes, so the 5-minute line sits inside", () => {
    expect(stopBarScale([stop(1, 3, 9)])).toEqual({ max: 10, ticks: [0, 5, 10] });
    expect(stopBarScale([stop(1, null, 0)])).toEqual({ max: 10, ticks: [0, 5, 10] });
    expect(stopBarScale([stop(1, -2, 9)])).toEqual({ max: 10, ticks: [0, 5, 10] });
  });

  it("steps by ten past twenty minutes, keeping the 5-minute tick", () => {
    expect(stopBarScale([stop(1, 23.4, 9)])).toEqual({ max: 30, ticks: [0, 5, 10, 20, 30] });
  });

  it("keeps five-minute steps up to twenty", () => {
    expect(stopBarScale([stop(1, 20, 9)])).toEqual({ max: 20, ticks: [0, 5, 10, 15, 20] });
  });
});

describe("barShare", () => {
  it("is the mean's share of the scale, clamped to it", () => {
    expect(barShare(5, 10)).toBe(0.5);
    expect(barShare(20, 10)).toBe(1);
  });

  it("draws no bar for an early (negative) or missing mean", () => {
    expect(barShare(-1, 10)).toBe(0);
    expect(barShare(null, 10)).toBe(0);
  });
});

describe("stopSamplesRange", () => {
  it("spans the observed stops only", () => {
    expect(stopSamplesRange([stop(1, null, 0), stop(2, 3, 8), stop(3, 4, 14), stop(4, 5, 9)])).toEqual({ min: 8, max: 14 });
  });

  it("is null when no stop was observed", () => {
    expect(stopSamplesRange([stop(1, null, 0)])).toBeNull();
  });
});

describe("matchedPrevious", () => {
  const seen: RouteShapeStop = { stop_id: "A", stop_name: "A", stop_sequence: 1, avg_min: 2, samples: 5, lon: 140, lat: 40 };

  it("does not compare different stops, directions or loop visits at the same index", () => {
    expect(matchedPrevious(seen, [{ ...seen, stop_id: "B" }])).toBeNull();
    expect(matchedPrevious(seen, [{ ...seen, stop_sequence: 8 }])).toBeNull();
    expect(matchedPrevious(seen, [{ ...seen, avg_min: 0 }])).toBe(0);
    expect(matchedPrevious({ ...seen, stop_id: null }, [seen])).toBeNull();
  });
});

describe("orderedStops", () => {
  it("keeps missing stops as gaps rather than zero delay", () => {
    const seen = stop(2, 2, 5);
    const rows = orderedStops({ route: "1", geometry: null, stops: [seen], unobserved_stops: [{ ...seen, stop_sequence: 1 }] });
    expect(rows.map((r) => r.avg_min)).toEqual([null, 2]);
  });
});
