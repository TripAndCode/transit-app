import type { CorridorPoint } from "./corridorsApi";

type Placed = CorridorPoint & { lat: number; lon: number };

/** The points drawn: each place once, in order, a merged point standing in
 *  its neighbour's place. */
export function placedPoints(points: CorridorPoint[]): Placed[] {
  return points.filter((p): p is Placed => p.state === "ok" && p.lat != null && p.lon != null);
}

/** The corridor's places as numbered points, and the line joining each to
 *  the next where they are neighbours (no unresolved point between them). */
export function corridorFeatures(points: CorridorPoint[]): GeoJSON.FeatureCollection<GeoJSON.Point | GeoJSON.LineString> {
  const placed = placedPoints(points);
  const lines: GeoJSON.Feature<GeoJSON.LineString>[] = [];
  for (let i = 1; i < placed.length; i++) {
    const [a, b] = [placed[i - 1], placed[i]];
    const between = points.slice(a.position + 1, b.position);
    if (between.some((p) => p.state !== "merged")) continue;
    lines.push({
      type: "Feature",
      geometry: { type: "LineString", coordinates: [[a.lon, a.lat], [b.lon, b.lat]] },
      properties: {},
    });
  }
  return {
    type: "FeatureCollection",
    features: [
      ...lines,
      ...placed.map((p, i) => ({
        type: "Feature" as const,
        geometry: { type: "Point" as const, coordinates: [p.lon, p.lat] },
        properties: { order: i + 1 },
      })),
    ],
  };
}
