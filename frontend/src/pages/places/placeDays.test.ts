import { describe, expect, it } from "vitest";
import { dayTypeOfDow, placeDow, placeScopePatch } from "./placeDays";

describe("placeDow / dayTypeOfDow", () => {
  it("round-trips every day type", () => {
    for (const d of ["weekday", "saturday", "sunday_holiday"] as const) expect(dayTypeOfDow(placeDow(d))).toBe(d);
  });

  it("reads the weekday timetable as the scope's default, so it is not a change", () => {
    expect(placeDow("weekday")).toBe("all");
  });

  it("reads any other pick of days as weekdays", () => {
    expect(dayTypeOfDow("all")).toBe("weekday");
    expect(dayTypeOfDow("mon,tue")).toBe("weekday");
    expect(dayTypeOfDow(null)).toBe("weekday");
  });
});

describe("placeScopePatch", () => {
  it("files the days as the day type and leaves the scope's days alone", () => {
    const next = placeScopePatch(new URLSearchParams("from=2026-12-01&to=2026-12-07"), { dow: "sat" });
    expect(next.get("day_type")).toBe("saturday");
    expect(next.has("dow")).toBe(false);
    expect(next.get("from")).toBe("2026-12-01");
  });

  it("drops the day type on reset to weekdays", () => {
    const next = placeScopePatch(new URLSearchParams("day_type=sunday_holiday&dow=sat"), { dow: "all" });
    expect(next.has("day_type")).toBe(false);
    expect(next.get("dow")).toBe("sat");
  });

  it("writes the day type and the other conditions in one patch", () => {
    const next = placeScopePatch(new URLSearchParams("day_type=saturday"), { dow: "all", from: "2026-11-01", to: "2026-11-30" });
    expect(next.has("day_type")).toBe(false);
    expect(next.get("from")).toBe("2026-11-01");
    expect(next.get("to")).toBe("2026-11-30");
  });

  it("keeps the day type when the patch does not name the days", () => {
    const next = placeScopePatch(new URLSearchParams("day_type=saturday"), { from: "2026-11-01" });
    expect(next.get("day_type")).toBe("saturday");
  });
});
