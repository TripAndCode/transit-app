import { describe, expect, it } from "vitest";

import type { OverviewServiceSplitDay } from "../../api/types";
import { observedSpan } from "./observedSpan";

function day(date: string): OverviewServiceSplitDay {
  return { date, day_type: "weekday", avg_min: 2, samples: 100 };
}

describe("observedSpan", () => {
  it("is null when no day has data", () => {
    expect(observedSpan([])).toBeNull();
  });

  it("counts the days and names the first and last", () => {
    expect(observedSpan([day("2026-11-10"), day("2026-11-11"), day("2026-11-14")])).toEqual({
      count: 3,
      first: "2026-11-10",
      last: "2026-11-14",
    });
  });

  it("orders by date, not by the rows' order", () => {
    expect(observedSpan([day("2026-11-12"), day("2026-11-10"), day("2026-11-11")])).toEqual({
      count: 3,
      first: "2026-11-10",
      last: "2026-11-12",
    });
  });
});
