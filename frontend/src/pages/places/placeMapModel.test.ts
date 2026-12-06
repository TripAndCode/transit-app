import { describe, expect, it } from "vitest";
import { memberFeatures } from "./placeMapModel";

describe("memberFeatures", () => {
  it("draws only the stops with a position", () => {
    const features = memberFeatures([
      { agency_id: 1, agency_name: "A", stop_id: "K1", in_timetable: true, stop_name: "紙屋町", lat: 34.39, lon: 132.45, platform_code: null },
      { agency_id: 2, agency_name: "B", stop_id: "gone", in_timetable: false, stop_name: null, lat: null, lon: null, platform_code: null },
    ]).features;
    expect(features.map((f) => f.geometry.coordinates)).toEqual([[132.45, 34.39]]);
  });
});
