import { describe, expect, it } from "vitest";
import { REPORT_ROWS_MAX } from "../../api/hooks";
import type { RouteShapeStop, RouteVariant, ReportResponse } from "../../api/types";
import { initialStop, largestRises, missingStopKey, pickableVariants, previousWindow, reverseVariant, routeStanding } from "./routeDossier";

function stop(stop_sequence: number, stop_name: string, avg_min: number | null): RouteShapeStop {
  return { stop_sequence, stop_name, lon: 132, lat: 34, avg_min, samples: avg_min == null ? 0 : 10 };
}

function variant(shape_id: string, first: string, last: string, share_pct: number): RouteVariant {
  return { shape_id, first_stop_name: first, last_stop_name: last, stop_count: 5, samples: 10, share_pct };
}

describe("previousWindow", () => {
  it("is the window of the same length that ends the day before", () => {
    expect(previousWindow("2026-09-24", "2026-10-23")).toEqual({ from: "2026-08-25", to: "2026-09-23" });
  });

  it("is the day before for a one-day window", () => {
    expect(previousWindow("2026-03-01", "2026-03-01")).toEqual({ from: "2026-02-28", to: "2026-02-28" });
  });
});

describe("largestRises", () => {
  const stops = [stop(1, "A", 0), stop(2, "B", 1), stop(3, "C", 2.2), stop(4, "D", 2.5), stop(5, "E", null)];

  it("names the segments where delay grows most, largest first", () => {
    const rises = largestRises(
      [
        { from_sequence: 2, to_sequence: 3, increase_min: 1.2, pairs: 30 },
        { from_sequence: 3, to_sequence: 4, increase_min: 0.3, pairs: 30 },
        { from_sequence: 4, to_sequence: 5, increase_min: 0.47, pairs: 30 },
      ],
      stops,
    );
    expect(rises.map((r) => [r.from.stop_name, r.to.stop_name, r.increaseMin])).toEqual([
      ["B", "C", 1.2],
      ["D", "E", 0.47],
    ]);
  });

  it("breaks a tie by stop order", () => {
    const rises = largestRises(
      [
        { from_sequence: 3, to_sequence: 4, increase_min: 0.5, pairs: 30 },
        { from_sequence: 2, to_sequence: 3, increase_min: 0.5, pairs: 30 },
      ],
      stops,
    );
    expect(rises.map((r) => r.from.stop_name)).toEqual(["B", "C"]);
  });

  it("leaves out a fall, a rise that rounds to nothing, and a segment whose stops are not listed", () => {
    const rises = largestRises(
      [
        { from_sequence: 2, to_sequence: 3, increase_min: -0.4, pairs: 30 },
        { from_sequence: 3, to_sequence: 4, increase_min: 0.04, pairs: 30 },
        { from_sequence: 8, to_sequence: 9, increase_min: 2, pairs: 30 },
      ],
      stops,
    );
    expect(rises).toEqual([]);
  });

  it("is empty without segments", () => {
    expect(largestRises(undefined, stops)).toEqual([]);
  });
});

describe("reverseVariant", () => {
  const variants = [
    variant("out", "広島駅", "観音新町三丁目", 31.8),
    variant("in", "観音新町三丁目", "広島駅", 25),
    variant("in-short", "観音新町三丁目", "広島駅", 0.7),
    variant("loop", "青森駅", "青森駅", 5),
  ];

  it("is the most observed variant running between the same two stops the other way", () => {
    expect(reverseVariant(variants, "out")?.shape_id).toBe("in");
    expect(reverseVariant(variants, "in-short")?.shape_id).toBe("out");
  });

  it("is null for a loop or a variant nothing runs back along", () => {
    expect(reverseVariant(variants, "loop")).toBeNull();
    expect(reverseVariant([variant("a", "X", "Y", 50)], "a")).toBeNull();
    expect(reverseVariant(variants, null)).toBeNull();
  });
});

describe("initialStop", () => {
  it("opens on the stop with the largest delay, not on a first stop that reads 0", () => {
    expect(initialStop([stop(1, "A", 0), stop(2, "B", 4.2), stop(3, "C", 5.1), stop(4, "D", null)])?.stop_name).toBe("C");
  });

  it("falls back to the first stop when nothing was observed", () => {
    expect(initialStop([stop(1, "A", null), stop(2, "B", null)])?.stop_name).toBe("A");
    expect(initialStop([])).toBeUndefined();
  });
});

function envelope(report_type: string, rows: unknown[], rows_total: number | null = null): ReportResponse {
  return { report_type, rendered_at: "", text: "", rows, rows_total, definition: {} } as unknown as ReportResponse;
}

describe("routeStanding", () => {
  const ranking = envelope("ranking", [["A", null, "5.10", "4", "9", 500], ["R", null, "3.06", "2", "8", 143516]]);
  const onTime = envelope("on_time", [["A", null, "41.7", "5.10", 500, false, 0.3], ["R", null, "49.0", "3.06", 143516, false, 0.3]]);
  const worst = envelope("worst_5min", [["A", null, 300, "5.10", 500], ["R", null, 26192, "3.06", 143516]]);

  it("reads the route's figures from the agency's own route lists", () => {
    expect(routeStanding("R", { ranking, onTime, worst })).toEqual({
      avgMin: 3.06,
      rank: 2,
      ranked: 2,
      rankingComplete: true,
      onTimePct: 49,
      onTimeRank: 2,
      late5Pct: (26192 / 143516) * 100,
      late5Count: 26192,
      p50Min: 2,
      p90Min: 8,
      samples: 143516,
      unlisted: false,
    });
  });

  it("reads a route no list names as having no figures", () => {
    expect(routeStanding("Z", { ranking, onTime, worst })).toEqual({
      avgMin: null, rank: null, ranked: null, rankingComplete: true, onTimePct: null, onTimeRank: null,
      late5Pct: null, late5Count: null, p50Min: null, p90Min: null, samples: null, unlisted: true,
    });
  });

  it("calls a route unlisted only when every list was read whole", () => {
    const cut = envelope("ranking", [["A", null, "5.10", "4", "9", 500]], 600);
    expect(routeStanding("Z", { ranking: cut, onTime, worst }).unlisted).toBe(false);
    expect(routeStanding("Z", { ranking, onTime }).unlisted).toBe(false);
  });

  it("ranks by competition: one plus the routes strictly more delayed", () => {
    const four = envelope("ranking", [["A", null, "5.1"], ["B", null, "3.06"], ["R", null, "3.06"], ["C", null, "1.0"]]);
    expect(routeStanding("R", { ranking: four })).toMatchObject({ rank: 2, ranked: 4 });
    expect(routeStanding("C", { ranking: four })).toMatchObject({ rank: 4 });
  });

  it("gives every route tied at the top the first place", () => {
    const tied = envelope("ranking", [["A", null, "5.1"], ["R", null, "5.1"], ["C", null, "1.0"]]);
    expect(routeStanding("R", { ranking: tied }).rank).toBe(1);
    expect(routeStanding("A", { ranking: tied }).rank).toBe(1);
  });

  it("counts the routes a cut list leaves out, and claims no reason for a route missing from it", () => {
    const cut = envelope("ranking", [["A", null, "5.1"], ["B", null, "4.0"]], 300);
    expect(routeStanding("A", { ranking: cut })).toMatchObject({ rank: 1, ranked: 300, rankingComplete: false });
    expect(routeStanding("R", { ranking: cut, onTime })).toMatchObject({ rank: null, ranked: null, rankingComplete: false });
  });

  it("reads a list without a total as complete while it is shorter than the page limit", () => {
    expect(routeStanding("Q", { ranking: envelope("ranking", [["A", null, "5.1"]]) }).rankingComplete).toBe(true);
    const full = envelope("ranking", Array.from({ length: REPORT_ROWS_MAX }, (_, i) => [`r${i}`, null, "1.0"]));
    expect(routeStanding("Q", { ranking: full }).rankingComplete).toBe(false);
  });

  it("ranks the on-time rate lowest first among the ranked routes only", () => {
    const withUnranked = envelope("on_time", [["U", null, "10.0", "9.0", 30], ...(onTime.rows as unknown[][])]);
    expect(routeStanding("A", { ranking, onTime: withUnranked })).toMatchObject({ onTimeRank: 1 });
    expect(routeStanding("R", { ranking, onTime: withUnranked })).toMatchObject({ onTimeRank: 2 });
  });

  it("gives every route tied at the lowest on-time rate the first place", () => {
    const tied = envelope("on_time", [["A", null, "49.0"], ["R", null, "49.0"]]);
    expect(routeStanding("R", { ranking, onTime: tied }).onTimeRank).toBe(1);
  });

  it("shows no on-time rank unless it is out of the same routes as the delay rank", () => {
    const missingOne = envelope("on_time", [["R", null, "49.0", "3.06", 143516]]);
    expect(routeStanding("R", { ranking, onTime: missingOne }).onTimeRank).toBeNull();
    const cutOnTime = envelope("on_time", onTime.rows, 9);
    expect(routeStanding("R", { ranking, onTime: cutOnTime }).onTimeRank).toBeNull();
    const cutRanking = envelope("ranking", ranking.rows, 9);
    expect(routeStanding("R", { ranking: cutRanking, onTime }).onTimeRank).toBeNull();
    const unrankedRoute = envelope("on_time", [["U", null, "10.0", "9.0", 30], ...(onTime.rows as unknown[][])]);
    expect(routeStanding("U", { ranking, onTime: unrankedRoute }).onTimeRank).toBeNull();
  });

  it("reads a listed route missing from a complete late list as never more than 5 minutes late", () => {
    const standing = routeStanding("R", { ranking, onTime, worst: envelope("worst_5min", []) });
    expect(standing).toMatchObject({ late5Pct: 0, late5Count: 0 });
  });

  it("claims nothing about lateness when the late list is cut", () => {
    const full = envelope("worst_5min", Array.from({ length: REPORT_ROWS_MAX }, (_, i) => [`r${i}`, null, 9, "1.0", 90]));
    expect(routeStanding("R", { ranking, onTime, worst: full })).toMatchObject({ late5Pct: null, late5Count: null });
  });

  it("takes the average from the on-time list for a route observed too rarely to rank", () => {
    const standing = routeStanding("R", { ranking: envelope("ranking", [], 0), onTime, worst });
    expect(standing).toMatchObject({ avgMin: 3.06, rank: null, ranked: null, rankingComplete: true, p50Min: null, samples: 143516 });
  });

  it("takes the average and count from the late list for a route only it names", () => {
    const standing = routeStanding("S", { ranking, onTime, worst: envelope("worst_5min", [["S", null, 4, "-0.30", 15]]) });
    expect(standing).toMatchObject({ avgMin: -0.3, late5Count: 4, samples: 15, rank: null, unlisted: false });
  });
});

describe("pickableVariants", () => {
  const observed = [variant("out", "広島駅", "観音新町三丁目", 60), variant("in", "観音新町三丁目", "広島駅", 40)];
  const stops = [stop(1, "広島駅", null), stop(2, "紙屋町", null), stop(3, "江波", null)];

  it("is the observed variants when the one shown is among them", () => {
    expect(pickableVariants(observed, "out", stops)).toEqual(observed);
  });

  it("adds a pinned variant the window never observed, named by its own stops", () => {
    expect(pickableVariants(observed, "rare", stops).at(-1)).toEqual({
      shape_id: "rare", first_stop_name: "広島駅", last_stop_name: "江波", stop_count: 3, samples: 0, share_pct: 0,
    });
  });

  it("adds nothing without a variant shown or stops to name it by", () => {
    expect(pickableVariants(observed, null, stops)).toEqual(observed);
    expect(pickableVariants(observed, "rare", [])).toEqual(observed);
  });
});

describe("missingStopKey", () => {
  const stops = [stop(1, "A", 1), stop(2, "B", null), stop(3, "C", null)];

  it("calls the last stop the last stop, since nothing departs it, and any other unobserved stop missing", () => {
    expect(missingStopKey(stops[2], stops)).toBe("terminus");
    expect(missingStopKey(stops[1], stops)).toBe("missing");
  });
});
