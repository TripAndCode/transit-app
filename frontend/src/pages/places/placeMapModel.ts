import type { PlaceMember } from "./placesApi";

type Placed = PlaceMember & { lat: number; lon: number };

export function placed(members: PlaceMember[]): Placed[] {
  return members.filter((m): m is Placed => m.lat != null && m.lon != null);
}

/** The place's stops with a position, as GeoJSON points. */
export function memberFeatures(members: PlaceMember[]): GeoJSON.FeatureCollection<GeoJSON.Point> {
  return {
    type: "FeatureCollection",
    features: placed(members).map((m) => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: [m.lon, m.lat] },
      properties: {},
    })),
  };
}


/** The map's height in px, which the page also holds while the map's chunk loads. */
export const PLACE_MAP_HEIGHT = 260;
