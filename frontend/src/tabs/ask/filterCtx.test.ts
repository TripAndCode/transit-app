import { afterEach, describe, expect, it, vi } from "vitest";
import {
  notebookScope,
  patchThreadFilter,
  rerunFilter,
  resolvedFilterCtx,
  splitNotebookPatch,
  threadScope,
} from "./filterCtx";

describe("resolvedFilterCtx", () => {
  afterEach(() => vi.useRealTimers());

  it("fills a stored filter's missing dates with the default period, which stops at the data", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-10-02T14:59:59Z")); // 2026-10-02 23:59:59 JST
    const fc = resolvedFilterCtx({ dow: "weekend" }, "2026-09-28");
    expect(fc.from_date).toBe("2026-08-30");
    expect(fc.to_date).toBe("2026-09-28");
    expect(fc.dow).toBe("weekend");
  });

  it("keeps the dates a stored filter does carry", () => {
    const fc = resolvedFilterCtx({ from_date: "2026-06-01", to_date: "2026-06-30" }, "2026-09-28");
    expect(fc.from_date).toBe("2026-06-01");
    expect(fc.to_date).toBe("2026-06-30");
  });
});

describe("threadScope", () => {
  it("reads a stored thread filter the way a link's params are read", () => {
    const scope = threadScope({ from_date: "2026-09-01", to_date: "2026-09-07", dow: "weekday", time_band: "bogus", routes: ["R1"] }, "2026-09-30");
    expect(scope).toMatchObject({ from: "2026-09-01", to: "2026-09-07", dow: "weekday", time_band: "all", service: "all", routes: ["R1"] });
    expect(scope).toMatchObject({ hour: null, stop: null, dir: null, late: null, early: null });
  });

  it("falls back to the default period for a thread stored without dates", () => {
    expect(threadScope({}, "2026-09-30")).toMatchObject({ from: "2026-09-01", to: "2026-09-30" });
  });
});

describe("rerunFilter", () => {
  const thread = { from_date: "2026-09-01", to_date: "2026-09-07", dow: "weekend" as const, routes: ["R1"] };
  const recorded = {
    dow: "weekday",
    time_band: "all",
    service: "all",
    from_date: "2026-08-01",
    to_date: "2026-08-14",
    routes: [],
  };

  it("asks under the conditions the result was answered under, not the thread's current ones", () => {
    expect(rerunFilter(thread, recorded, {}, "2026-09-30")).toEqual({
      from_date: "2026-08-01",
      to_date: "2026-08-14",
      dow: "weekday",
      time_band: undefined,
      service: undefined,
      routes: undefined,
    });
  });

  it("narrows the result's conditions by the patch", () => {
    expect(rerunFilter(thread, recorded, { time_band: "morning" }, "2026-09-30")).toMatchObject({
      dow: "weekday",
      time_band: "morning",
      from_date: "2026-08-01",
    });
  });

  it("keeps the thread's period and routes for a result recorded without them", () => {
    const old = { dow: "weekday", time_band: "all", service: "all" };
    expect(rerunFilter(thread, old, { time_band: "morning" }, "2026-09-30")).toEqual({
      from_date: "2026-09-01",
      to_date: "2026-09-07",
      dow: "weekday",
      time_band: "morning",
      service: undefined,
      routes: ["R1"],
    });
  });

  it("drops a recorded value the scope does not accept", () => {
    expect(rerunFilter(thread, { ...recorded, dow: "someday" }, {}, "2026-09-30").dow).toBeUndefined();
  });
});

describe("patchThreadFilter", () => {
  const stored = { from_date: "2026-09-01", to_date: "2026-09-07", dow: "weekday" as const, routes: ["R1"] };

  it("changes only the condition the patch names", () => {
    expect(patchThreadFilter(stored, { time_band: "evening" }, "2026-09-30")).toEqual({
      from_date: "2026-09-01",
      to_date: "2026-09-07",
      dow: "weekday",
      time_band: "evening",
      service: undefined,
      routes: ["R1"],
    });
  });

  it("keeps a picked set of weekdays in its canonical spelling", () => {
    expect(patchThreadFilter(stored, { dow: "wed,mon" as never }, "2026-09-30").dow).toBe("mon,wed");
  });

  it("clears the routes and restores the default period on a reset", () => {
    const next = patchThreadFilter(stored, { routes: null, from: null, to: null, dow: "all" }, "2026-09-30");
    expect(next).toMatchObject({ from_date: "2026-09-01", to_date: "2026-09-30", dow: undefined, routes: undefined });
  });
});

describe("notebookScope", () => {
  const url = threadScope({ from_date: "2026-09-01", to_date: "2026-09-07" }, "2026-09-30");
  const linked = { ...url, stop: "S1", late: 120, hour: [7, 9] as [number, number] };

  it("keeps the URL's conditions a thread does not store while no thread is open", () => {
    expect(notebookScope({ dow: "weekday" }, linked, "2026-09-30")).toMatchObject({ dow: "weekday", stop: "S1", late: 120, hour: [7, 9] });
  });

  it("shows an open thread's conditions alone", () => {
    expect(notebookScope({ dow: "weekday" }, null, "2026-09-30")).toMatchObject({ stop: null, late: null, hour: null });
  });
});

describe("splitNotebookPatch", () => {
  it("sends the conditions a thread does not store to the URL", () => {
    expect(splitNotebookPatch({ time_band: "evening", hour: null, stop: null })).toEqual({
      thread: { time_band: "evening" },
      url: { hour: null, stop: null },
    });
  });
});
