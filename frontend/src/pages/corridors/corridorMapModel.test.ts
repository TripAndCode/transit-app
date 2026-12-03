import { describe, expect, it } from "vitest";
import type { CorridorPoint } from "./corridorsApi";
import { corridorFeatures } from "./corridorMapModel";

const point = (position: number, state: CorridorPoint["state"], lon: number | null): CorridorPoint => ({
  position,
  place_id: lon == null ? null : `p${position}`,
  state,
  name: null,
  lat: lon == null ? null : 34.4,
  lon,
});

describe("corridorFeatures", () => {
  it("numbers the places in order and joins neighbours only", () => {
    const features = corridorFeatures([
      point(0, "ok", 132.47),
      point(1, "ok", 132.46),
      point(2, "merged", 132.46),
      point(3, "ok", 132.45),
      point(4, "unresolved", null),
      point(5, "ok", 132.44),
    ]).features;
    const lines = features.filter((f) => f.geometry.type === "LineString");
    const labels = features.filter((f) => f.geometry.type === "Point").map((f) => f.properties?.order);
    expect(labels).toEqual([1, 2, 3, 4]);
    // 1–2 and 2–3 across the merged point; none across the unresolved one.
    expect(lines).toHaveLength(2);
  });

  it("joins no line across a point repeating an earlier place", () => {
    const features = corridorFeatures([point(0, "ok", 132.47), point(1, "repeated", 132.47), point(2, "ok", 132.45)]).features;
    expect(features.filter((f) => f.geometry.type === "LineString")).toHaveLength(0);
  });
});
