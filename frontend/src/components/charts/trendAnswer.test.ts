import { describe, expect, it } from "vitest";
import type { TrendPayload } from "../../api/types";
import { rangeDaysOf, trendAnswer, trendBasis } from "./trendAnswer";

const worst = { dow: 3, band: "morning" as const, expected_avg_min: 3.5, samples: 18640, source: "baseline" as const };

// Wednesdays 10-07, 10-14, 10-21, 10-28, 11-04; Thursday 10-08.
const hourly: TrendPayload["hourly"] = [
  { date: "2026-10-07", hour: 6, avg_min: 3, samples: 100 },
  { date: "2026-10-07", hour: 8, avg_min: 4, samples: 100 },
  { date: "2026-10-14", hour: 7, avg_min: 3, samples: 50 },
  { date: "2026-10-21", hour: 7, avg_min: null, samples: 0 },
  { date: "2026-10-28", hour: 12, avg_min: 2, samples: 80 },
  { date: "2026-10-08", hour: 7, avg_min: 2, samples: 70 },
  // 05:00 past midnight on Wednesday's service day: still Wednesday, and morning.
  { date: "2026-11-04", hour: 29, avg_min: 5, samples: 10 },
];

function payload(w: typeof worst | null = worst): TrendPayload {
  return { days: [], hourly, dow_band: { grid: [], worst: w } };
}

describe("rangeDaysOf", () => {
  it("counts both ends of the range", () => {
    expect(rangeDaysOf("2026-10-01", "2026-10-14")).toBe(14);
    expect(rangeDaysOf("2026-10-01", "2026-10-01")).toBe(1);
  });
});

describe("trendAnswer", () => {
  it("names the worst weekday and band with its figure, and counts the days behind it", () => {
    expect(trendAnswer(payload(), 35)).toEqual({ dow: 3, band: "morning", avgMin: 3.5, samples: 18640, days: 3 });
  });
  it("has no answer without a worst cell, over a single day, or without a payload", () => {
    expect(trendAnswer(payload(null), 35)).toBeNull();
    expect(trendAnswer(payload(), 1)).toBeNull();
    expect(trendAnswer(undefined, 35)).toBeNull();
  });
  it("has no answer when no hourly cell backs the worst weekday and band", () => {
    expect(trendAnswer(payload({ ...worst, dow: 1 }), 35)).toBeNull();
  });
});

describe("trendBasis", () => {
  it("counts the days that have observations and sums them", () => {
    expect(trendBasis(hourly)).toEqual({ days: 5, samples: 410 });
  });
});
