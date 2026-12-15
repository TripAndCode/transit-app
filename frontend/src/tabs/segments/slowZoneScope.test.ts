import { describe, expect, it } from "vitest";
import { SLOW_ZONE_DAY_TYPES } from "./slowZonesApi";
import { slowZoneDayType, slowZoneDow, slowZonePeriod } from "./slowZoneScope";

describe("slowZoneDow", () => {
  it("writes each day type as the scope's preset that reads back as it", () => {
    expect(slowZoneDow("weekday")).toBe("weekday");
    expect(slowZoneDow("weekend_holiday")).toBe("weekend");
    for (const dayType of SLOW_ZONE_DAY_TYPES) expect(slowZoneDayType(slowZoneDow(dayType))).toBe(dayType);
  });
});

describe("slowZonePeriod", () => {
  it("runs from the first week's Monday to the last week's Sunday", () => {
    expect(slowZonePeriod(["2026-03-16", "2026-03-23", "2026-04-06"])).toEqual({ from: "2026-03-16", to: "2026-04-12" });
  });

  it("is unknown until the weeks arrive", () => {
    expect(slowZonePeriod([])).toBeNull();
  });
});
