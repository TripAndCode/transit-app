import { describe, it, expect } from "vitest";
import { dwellShare, orderByDwellShare } from "./dwellShare";

const r = (route_code: string, dwell_avg_sec: number | null, run_avg_sec: number | null) =>
  ({ route_code, dwell_avg_sec, run_avg_sec }) as Parameters<typeof orderByDwellShare>[0][number];

describe("dwellShare", () => {
  it("is dwell over dwell plus running, and null without a usable total", () => {
    expect(dwellShare(r("a", 30, 90))).toBe(0.25);
    expect(dwellShare(r("a", 0, 90))).toBe(0);
    expect(dwellShare(r("a", null, 90))).toBeNull();
    expect(dwellShare(r("a", 30, null))).toBeNull();
    expect(dwellShare(r("a", 0, 0))).toBeNull();
  });
});

describe("orderByDwellShare", () => {
  it("sorts largest share first, ties by route code ascending, shareless last in code order, without mutating", () => {
    const input = [r("9", 1, 3), r("B", 1, 1), r("Z", null, 5), r("A", 1, 1), r("0", 0, 0), r("5", 3, 1)];
    expect(orderByDwellShare(input).map((x) => x.route_code)).toEqual(["5", "A", "B", "9", "0", "Z"]);
    expect(input[0].route_code).toBe("9");
  });
});
