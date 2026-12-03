import { useEffect, useEffectEvent, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { buildStyle, getMapStyleOverride, readMapStylePref } from "../../styles/mapStyle";
import { accentColorResolved, surfaceColorResolved } from "../../styles/tokens";
import { createSafeMap } from "../../tabs/map/createSafeMap";
import { whenStyleReady } from "../../tabs/map/styleReady";
import type { CorridorPoint } from "./corridorsApi";
import { corridorFeatures, placedPoints } from "./corridorMapModel";

const SOURCE = "corridor";
const LINE = "corridor-line";
const POINTS = "corridor-points";

/** The corridor's places in order on a small map, joined where they are
 *  neighbours. Its own chunk, so MapLibre loads only here. */
export function CorridorMap({ points }: { points: CorridorPoint[] }) {
  const { t, i18n } = useTranslation();
  const container = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  const placed = placedPoints(points);
  const key = points.map((p) => `${p.position}:${p.place_id ?? ""}:${p.state}`).join("|");

  const build = useEffectEvent((element: HTMLDivElement): (() => void) | undefined => {
    if (placed.length === 0) return;
    const lons = placed.map((p) => p.lon);
    const lats = placed.map((p) => p.lat);
    const created = createSafeMap(
      {
        container: element,
        style: getMapStyleOverride() ?? buildStyle(readMapStylePref(), i18n.language),
        bounds: [
          [Math.min(...lons), Math.min(...lats)],
          [Math.max(...lons), Math.max(...lats)],
        ],
        fitBoundsOptions: { padding: 40, maxZoom: 16 },
      },
      () => setFailed(true),
    );
    if (!created.map) return created.cleanup;
    const map = created.map;
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }));
    const detach = whenStyleReady(map, () => {
      map.addSource(SOURCE, { type: "geojson", data: corridorFeatures(points) });
      map.addLayer({
        id: LINE,
        type: "line",
        source: SOURCE,
        filter: ["==", ["geometry-type"], "LineString"],
        paint: { "line-color": accentColorResolved(), "line-width": 3, "line-opacity": 0.6 },
      });
      map.addLayer({
        id: POINTS,
        type: "circle",
        source: SOURCE,
        filter: ["==", ["geometry-type"], "Point"],
        paint: {
          "circle-radius": 6,
          "circle-color": accentColorResolved(),
          "circle-opacity": 0.9,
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

  // Rebuilt only when the points or the language change.
  useEffect(() => (container.current ? build(container.current) : undefined), [key, i18n.language]);

  if (placed.length === 0) return null;
  return (
    <div>
      <div ref={container} role="img" aria-label={t("corridors.map_label")} style={{ height: failed ? 0 : 280, borderRadius: 6 }} />
      {failed && <p style={{ color: "var(--text-secondary)", fontSize: "var(--text-sm)" }}>{t("supply.map_unavailable")}</p>}
    </div>
  );
}
