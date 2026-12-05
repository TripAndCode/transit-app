import { useEffect, useEffectEvent, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { buildStyle, getMapStyleOverride, readMapStylePref } from "../../styles/mapStyle";
import { accentColorResolved, surfaceColorResolved } from "../../styles/tokens";
import { createSafeMap } from "../../tabs/map/createSafeMap";
import { whenStyleReady } from "../../tabs/map/styleReady";
import type { PlaceMember } from "./placesApi";
import { PLACE_MAP_HEIGHT, memberFeatures, placed } from "./placeMapModel";

const SOURCE = "place-stops";
const LAYER = "place-stops-circles";

/** The place's stops on a small map: one dot per stop, every operator alike,
 *  framed to the stops. Its own chunk, so MapLibre loads only here. */
export function PlaceMap({ members }: { members: PlaceMember[] }) {
  const { t, i18n } = useTranslation();
  const container = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  const stops = placed(members);
  const key = stops.map((m) => `${m.agency_id}:${m.stop_id}`).join("|");

  const build = useEffectEvent((element: HTMLDivElement): (() => void) | undefined => {
    if (stops.length === 0) return;
    const lons = stops.map((m) => m.lon);
    const lats = stops.map((m) => m.lat);
    const created = createSafeMap(
      {
        container: element,
        style: getMapStyleOverride() ?? buildStyle(readMapStylePref(), i18n.language),
        bounds: [
          [Math.min(...lons), Math.min(...lats)],
          [Math.max(...lons), Math.max(...lats)],
        ],
        fitBoundsOptions: { padding: 40, maxZoom: 17 },
      },
      () => setFailed(true),
    );
    if (!created.map) return created.cleanup;
    const map = created.map;
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }));
    const detach = whenStyleReady(map, () => {
      map.addSource(SOURCE, { type: "geojson", data: memberFeatures(members) });
      map.addLayer({
        id: LAYER,
        type: "circle",
        source: SOURCE,
        paint: {
          "circle-radius": 6,
          "circle-color": accentColorResolved(),
          "circle-opacity": 0.85,
          "circle-stroke-width": 1.5,
          "circle-stroke-color": surfaceColorResolved(),
        },
      });
    });
    return () => {
      detach();
      map.remove();
    };
  });

  // Rebuilt only when the stops or the language change.
  useEffect(() => (container.current ? build(container.current) : undefined), [key, i18n.language]);

  if (stops.length === 0) return null;
  return (
    <div>
      <div
        ref={container}
        role="img"
        aria-label={t("places.map_label")}
        style={{ height: failed ? 0 : PLACE_MAP_HEIGHT, borderRadius: 6 }}
      />
      {failed && <p style={{ color: "var(--text-secondary)", fontSize: "var(--text-sm)" }}>{t("supply.map_unavailable")}</p>}
    </div>
  );
}
