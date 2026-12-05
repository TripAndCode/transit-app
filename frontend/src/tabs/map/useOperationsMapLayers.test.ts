import { act, renderHook } from "@testing-library/react";
import { useRef } from "react";
import { describe, expect, it, vi, afterEach } from "vitest";
import type { LiveTrip, LiveTripProgressResponse, LiveTripsResponse, RouteShapeResponse, RouteStopProfileRow } from "../../api/types";
import { makeMockMap, type MockLayer, type MockMap } from "../../test/mockMap";
import { accentColorResolved, delayRampResolved, delayRampStops, readableInkOn, surfaceColorResolved } from "../../styles/tokens";
import { applyTheme } from "../../styles/theme";
import {
  ACTIVE_ROUTE_FLOW_LAYER,
  FLOW_DASH,
  FLOW_CYCLE_MS,
  FLOW_PAINT_INTERVAL_MS,
  LIVE_TRIPS_LABEL_LAYER,
  LIVE_TRIPS_LAYER,
  LIVE_TRIPS_SOURCE,
  MARK_STROKE_WIDTH,
  SELECTED_RING_WIDTH,
  TRIP_LABEL_OFFSET_EM,
  TRIP_LABEL_SIZE,
  VEHICLE_RADIUS,
  activeRouteLinePaint,
  buildRouteLineGradient,
  flowDashArrayAtPhase,
  labelPaint,
  useOperationsMapLayers,
  vehicleCirclePaint,
} from "./useOperationsMapLayers";

function setReducedMotion(reduce: boolean) {
  vi.spyOn(window, "matchMedia").mockImplementation((query: string) => ({
    matches: reduce && query.includes("prefers-reduced-motion"),
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  }) as unknown as MediaQueryList);
}

function stopProfileRow(overrides: Partial<RouteStopProfileRow> = {}): RouteStopProfileRow {
  return {
    stop_sequence: 1,
    stop_id: "S1",
    stop_name: "stop",
    avg_delay_sec: 0,
    samples: 10,
    ...overrides,
  };
}

function liveTrip(overrides: Partial<LiveTrip> = {}): LiveTrip {
  return {
    trip_id: "trip-1",
    route_code: "12",
    service_type: "weekday",
    scheduled_time: "10:00:00",
    dep_delay: 420,
    captured_at: "2026-09-11T01:00:00Z",
    stop_id: "S1",
    stop_sequence: 3,
    stop_name: "中央駅",
    stop_lat: 40.8,
    stop_lon: 140.7,
    headsign: "市役所前",
    ...overrides,
  };
}

const LIVE: LiveTripsResponse = {
  latest_captured_at: "2026-09-11T01:00:00Z",
  rows: [
    liveTrip(),
    liveTrip({ trip_id: "trip-without-location", stop_lat: null, stop_lon: null }),
  ],
  truncated: false,
};

const SHAPE: RouteShapeResponse = {
  route: "12",
  geometry: { type: "LineString", coordinates: [[140.7, 40.8], [140.8, 40.9]] },
  stops: [],
  unobserved_stops: [],
};

const PROGRESS: LiveTripProgressResponse = {
  trip_id: "trip-1",
  route_code: "12",
  headsign: "市役所前",
  direction_id: 0,
  latest_captured_at: "2026-09-11T01:00:00Z",
  stops: [
    { stop_sequence: 2, stop_id: "S0", stop_name: "中央", stop_lat: 40.79, stop_lon: 140.69, scheduled_time: "09:55:00", dep_delay: 60, reported_at: "2026-09-11T00:55:00Z" },
    { stop_sequence: 3, stop_id: "S1", stop_name: "中央駅", stop_lat: 40.8, stop_lon: 140.7, scheduled_time: "10:00:00", dep_delay: 420, reported_at: "2026-09-11T01:00:00Z" },
  ],
};

describe("useOperationsMapLayers", () => {
  it("maps only located TripUpdates and labels their signed delay", () => {
    const map = makeMockMap();
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0);
    });

    const source = map.getSource(LIVE_TRIPS_SOURCE) as { data: GeoJSON.FeatureCollection<GeoJSON.Point> };
    expect(source.data.features).toHaveLength(1);
    expect(source.data.features[0].geometry.coordinates).toEqual([140.7, 40.8]);
    expect(source.data.features[0].properties).toMatchObject({
      trip_id: "trip-1",
      delay_label: "+7",
      selected: true,
    });
    expect(map.getLayer(LIVE_TRIPS_LAYER)).toBeDefined();
    expect(map.getLayer(LIVE_TRIPS_LABEL_LAYER)).toBeDefined();
  });

  it("draws the selected route with a concrete delay color", () => {
    const map = makeMockMap();
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0);
    });

    const routeLayer = map.getLayer("active-route-line") as MockLayer;
    // 7 min is the ramp's heaviest step; jsdom has no stylesheet, so the
    // light --d4 fallback is what resolves.
    expect(routeLayer.paint?.["line-color"]).toBe("#915041");
    expect(routeLayer.paint?.["line-color"]).not.toContain("var(");
  });

  it("draws a route chosen after the trail beneath the trail, so the trail and its highlight stay on top", () => {
    const map = makeMockMap();
    const { rerender } = renderHook(
      ({ route }: { route: string | null }) => {
        const mapRef = useRef(map as never);
        useOperationsMapLayers(mapRef, LIVE, SHAPE, route, 420, 1, 0, "trip-1", PROGRESS, undefined, 0);
      },
      { initialProps: { route: null as string | null } },
    );
    rerender({ route: "12" });
    const ids = map.layers.map((l) => l.id);
    expect(ids.indexOf("active-route-casing")).toBeLessThan(ids.indexOf("trip-progress-line"));
    expect(ids.indexOf("active-route-flow")).toBeLessThan(ids.indexOf("trip-progress-line"));
  });

  it("marks two trips sharing one reported stop as a stack, both ways round", () => {
    const map = makeMockMap();
    const stacked: LiveTripsResponse = {
      latest_captured_at: "2026-09-11T01:00:00Z",
      rows: [
        liveTrip({ trip_id: "trip-1" }),
        liveTrip({ trip_id: "trip-2", route_code: "8" }),
      ],
      truncated: false,
    };
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, stacked, SHAPE, null, 0, 1, 0);
    });

    const source = map.getSource(LIVE_TRIPS_SOURCE) as { data: GeoJSON.FeatureCollection<GeoJSON.Point> };
    for (const feature of source.data.features) {
      expect(feature.properties!.stack_count).toBe(2);
      expect(feature.properties!.trip_label).toContain("×2");
    }
  });

  it("does not mark a trip alone at its reported stop as a stack", () => {
    const map = makeMockMap();
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0);
    });

    const source = map.getSource(LIVE_TRIPS_SOURCE) as { data: GeoJSON.FeatureCollection<GeoJSON.Point> };
    expect(source.data.features[0].properties!.stack_count).toBe(1);
    expect(source.data.features[0].properties!.trip_label).not.toContain("×");
  });

  it("marks every vehicle on a picked route as selected when no trip is picked, and none off it", () => {
    const map = makeMockMap();
    const mixedRoutes: LiveTripsResponse = {
      latest_captured_at: "2026-09-11T01:00:00Z",
      rows: [
        liveTrip({ trip_id: "trip-1", route_code: "12", stop_lon: 140.71, stop_lat: 40.81 }),
        liveTrip({ trip_id: "trip-2", route_code: "12", stop_lon: 140.72, stop_lat: 40.82 }),
        liveTrip({ trip_id: "trip-3", route_code: "8", stop_lon: 140.73, stop_lat: 40.83 }),
      ],
      truncated: false,
    };
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, mixedRoutes, SHAPE, "12", 420, 1, 0);
    });

    const source = map.getSource(LIVE_TRIPS_SOURCE) as { data: GeoJSON.FeatureCollection<GeoJSON.Point> };
    const byTrip = new Map(source.data.features.map((feature) => [feature.properties!.trip_id as string, feature.properties!.selected]));
    expect(byTrip.get("trip-1")).toBe(true);
    expect(byTrip.get("trip-2")).toBe(true);
    expect(byTrip.get("trip-3")).toBe(false);
  });

  it("draws the selected trip on top of any other trip sharing its reported stop", () => {
    const map = makeMockMap();
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0, "trip-1");
    });

    const layer = map.getLayer(LIVE_TRIPS_LAYER) as MockLayer;
    expect(layer.layout?.["circle-sort-key"]).toEqual(["case", ["boolean", ["get", "selected"], false], 1, 0]);
  });

  it("draws the selected trip's report trail", () => {
    const map = makeMockMap();
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0, "trip-1", PROGRESS);
    });

    const progress = map.getSource("trip-progress") as { data: GeoJSON.FeatureCollection };
    expect(progress.data.features).toHaveLength(3);
    expect(map.getLayer("trip-progress-line")).toBeDefined();
    expect(map.getLayer("trip-progress-direction")).toBeDefined();
    expect(map.getLayer("trip-progress-stops")).toBeDefined();
  });

  it("a change of rest pitch alone (the relief toggling) does not re-feed the live layers", () => {
    const map = makeMockMap();
    const { rerender } = renderHook(
      ({ pitch }: { pitch: number }) => {
        const mapRef = useRef(map as never);
        useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0, null, undefined, undefined, pitch);
      },
      { initialProps: { pitch: 0 } },
    );
    const setData = vi.spyOn(map.getSource("live-trips") as unknown as { setData: (d: unknown) => void }, "setData");
    rerender({ pitch: 35 });
    expect(setData).not.toHaveBeenCalled();
  });

  it("removes the route overlay when all routes are selected", () => {
    const map = makeMockMap();
    const { rerender } = renderHook(
      ({ route }: { route: string | null }) => {
        const mapRef = useRef(map as never);
        useOperationsMapLayers(mapRef, LIVE, SHAPE, route, 420, 1, 0);
      },
      { initialProps: { route: "12" as string | null } },
    );

    expect(map.getLayer("active-route-line")).toBeDefined();
    rerender({ route: null });
    expect(map.getLayer("active-route-line")).toBeUndefined();
    expect(map.getSource("active-route")).toBeUndefined();
  });
});

// The paint builders are pure functions over the resolved theme colours, so
// the expression shape can be asserted without a map at all.
describe("operations-map mark paint (pure builders)", () => {
  it("keeps per-vehicle marks small, stepping up only past the severe threshold", () => {
    expect(VEHICLE_RADIUS.base).toBeLessThanOrEqual(6);
    expect(VEHICLE_RADIUS.severe).toBeGreaterThan(VEHICLE_RADIUS.base);
    expect(VEHICLE_RADIUS.selected).toBeGreaterThan(VEHICLE_RADIUS.severe);
    expect(vehicleCirclePaint()["circle-radius"]).toEqual([
      "case",
      ["boolean", ["get", "selected"], false], VEHICLE_RADIUS.selected,
      [">=", ["/", ["get", "delay_sec"], 60], 5], VEHICLE_RADIUS.severe,
      VEHICLE_RADIUS.base,
    ]);
  });

  it("gives an unselected vehicle mark a thin surface-derived ring instead of a heavy casing", () => {
    const paint = vehicleCirclePaint();
    expect(paint["circle-stroke-width"]).toEqual(["case", ["boolean", ["get", "selected"], false], 3, 1.5]);
    expect(paint["circle-stroke-color"]).toEqual([
      "case", ["boolean", ["get", "selected"], false], accentColorResolved(), surfaceColorResolved(),
    ]);
    expect(JSON.stringify(paint["circle-stroke-color"])).not.toContain("var(");
  });

  it("gives the selected vehicle a gentle accent ring rather than a second shape", () => {
    const [, , selectedWidth, unselectedWidth] = vehicleCirclePaint()["circle-stroke-width"] as [unknown, unknown, number, number];
    expect(selectedWidth).toBeGreaterThan(unselectedWidth);
    const [, , selectedColor, unselectedColor] = vehicleCirclePaint()["circle-stroke-color"] as [unknown, unknown, string, string];
    expect(selectedColor).toBe(accentColorResolved());
    expect(selectedColor).not.toBe(unselectedColor);
  });

  it("keeps circle-blur's own contribution to the fade band within half of every tier's stroke width", () => {
    const blur = vehicleCirclePaint()["circle-blur"] as number;
    const tiers = [
      { radius: VEHICLE_RADIUS.base, strokeWidth: MARK_STROKE_WIDTH },
      { radius: VEHICLE_RADIUS.severe, strokeWidth: MARK_STROKE_WIDTH },
      { radius: VEHICLE_RADIUS.selected, strokeWidth: SELECTED_RING_WIDTH },
    ];
    for (const { radius, strokeWidth } of tiers) {
      expect(blur * (radius + strokeWidth)).toBeLessThanOrEqual(strokeWidth / 2);
    }
  });

  it("keeps every live and trip-trail label at or above the 12px legibility floor", () => {
    const map = makeMockMap();
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0, "trip-1", PROGRESS);
    });
    const liveSizes = (map.getLayer(LIVE_TRIPS_LABEL_LAYER) as MockLayer).layout?.["text-size"] as unknown[];
    expect(liveSizes.slice(-2)).toEqual([TRIP_LABEL_SIZE.selected, TRIP_LABEL_SIZE.base]);
    const progressSize = (map.getLayer("trip-progress-labels") as MockLayer).layout?.["text-size"];
    expect(progressSize as number).toBeGreaterThanOrEqual(12);
  });

  it("keeps the trip label's offset clear of the mark it names, in every tier", () => {
    const tiers = [
      { name: "base", labelSize: TRIP_LABEL_SIZE.base, radius: VEHICLE_RADIUS.base, strokeWidth: MARK_STROKE_WIDTH },
      { name: "severe", labelSize: TRIP_LABEL_SIZE.base, radius: VEHICLE_RADIUS.severe, strokeWidth: MARK_STROKE_WIDTH },
      { name: "selected", labelSize: TRIP_LABEL_SIZE.selected, radius: VEHICLE_RADIUS.selected, strokeWidth: SELECTED_RING_WIDTH },
    ];
    for (const { name, labelSize, radius, strokeWidth } of tiers) {
      expect(TRIP_LABEL_OFFSET_EM * labelSize, name).toBeGreaterThanOrEqual(radius + strokeWidth);
    }
  });
});

describe("operations-map layers use resolved tokens, never literal hexes", () => {
  it("builds every marker layer from the token helpers", () => {
    const map = makeMockMap();
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0, "trip-1", PROGRESS);
    });

    expect((map.getLayer(LIVE_TRIPS_LAYER) as MockLayer).paint).toEqual(vehicleCirclePaint());
    // No heavy dark casing ring under each vehicle: the thin
    // surface-coloured stroke on the mark itself is what separates it.
    expect(map.getLayer("live-trip-casing")).toBeUndefined();
    expect((map.getLayer("trip-progress-line") as MockLayer).paint?.["line-color"]).not.toBe("#2bc5aa");
    // With no dark casing behind them, the marker labels take the theme's
    // ink and halo instead of a fixed white.
    expect((map.getLayer(LIVE_TRIPS_LABEL_LAYER) as MockLayer).paint).toEqual(labelPaint());
    expect(labelPaint()["text-color"]).not.toBe(labelPaint()["text-halo-color"]);
  });
});

describe("buildRouteLineGradient (pure builder)", () => {
  it("builds a line-progress gradient, ordered by stop_sequence, evenly spaced 0..1", () => {
    const stops = [
      stopProfileRow({ stop_sequence: 3, avg_delay_sec: 360 }),
      stopProfileRow({ stop_sequence: 1, avg_delay_sec: 0 }),
      stopProfileRow({ stop_sequence: 2, avg_delay_sec: 120 }),
    ];
    expect(buildRouteLineGradient(stops)).toEqual([
      "interpolate", ["linear"], ["line-progress"],
      0, delayRampResolved(0),
      0.5, delayRampResolved(2),
      1, delayRampResolved(6),
    ]);
  });

  it("falls back to undefined (no gradient) when there are fewer than two usable stops", () => {
    expect(buildRouteLineGradient(undefined)).toBeUndefined();
    expect(buildRouteLineGradient([])).toBeUndefined();
    expect(buildRouteLineGradient([stopProfileRow()])).toBeUndefined();
  });
});

describe("activeRouteLinePaint (pure builder)", () => {
  it("paints a line-gradient when a usable stop profile is available", () => {
    const stops = [stopProfileRow({ stop_sequence: 1, avg_delay_sec: 0 }), stopProfileRow({ stop_sequence: 2, avg_delay_sec: 360 })];
    const paint = activeRouteLinePaint(420, stops);
    expect(paint["line-gradient"]).toEqual(buildRouteLineGradient(stops));
    expect(paint["line-color"]).toBeUndefined();
  });

  it("falls back to the current single delay colour when no profile is available", () => {
    const paint = activeRouteLinePaint(420, undefined);
    expect(paint["line-color"]).toBe(delayRampResolved(7));
    expect(paint["line-gradient"]).toBeUndefined();
  });
});

describe("flowDashArrayAtPhase (pure builder)", () => {
  it("always sums to the base dash+gap period, at any elapsed time", () => {
    const period = FLOW_DASH.dash + FLOW_DASH.gap;
    for (const elapsed of [0, 1, 800, 1600, 3199, 3200, 4750, 32000]) {
      const array = flowDashArrayAtPhase(elapsed);
      const sum = array.reduce((a, b) => a + b, 0);
      expect(sum).toBeCloseTo(period, 10);
    }
  });

  it("is periodic on FLOW_CYCLE_MS", () => {
    expect(flowDashArrayAtPhase(0)).toEqual(flowDashArrayAtPhase(FLOW_CYCLE_MS));
    expect(flowDashArrayAtPhase(500)).toEqual(flowDashArrayAtPhase(500 + FLOW_CYCLE_MS));
  });

  it("starts at the base [dash, gap] pattern", () => {
    expect(flowDashArrayAtPhase(0)).toEqual([FLOW_DASH.dash, FLOW_DASH.gap, 0]);
  });

  it("shifts into the gap once phase passes the dash's share of the cycle", () => {
    // Halfway through the cycle lands inside the gap portion of the period
    // (dash=0.6, gap=2 -> gap starts at dash/period ≈ 0.23 of the cycle).
    const array = flowDashArrayAtPhase(FLOW_CYCLE_MS / 2);
    expect(array[0]).toBe(0);
    expect(array).toHaveLength(4);
  });
});

describe("active route line: gradient, casing and the calm flow overlay", () => {
  const LIGHT_ACCENT = "#3355E0";
  const DARK_ACCENT = "#86A2FF";

  afterEach(() => {
    document.documentElement.style.removeProperty("--accent");
    delete document.documentElement.dataset.theme;
    vi.restoreAllMocks();
  });

  const STOP_PROFILE: RouteStopProfileRow[] = [
    stopProfileRow({ stop_sequence: 1, avg_delay_sec: 0 }),
    stopProfileRow({ stop_sequence: 2, avg_delay_sec: 120 }),
    stopProfileRow({ stop_sequence: 3, avg_delay_sec: 360 }),
  ];

  it("enables lineMetrics and paints a per-stop gradient when a stop profile is available", () => {
    setReducedMotion(true); // isolate the gradient/casing assertions from the flow rAF loop
    const map = makeMockMap();
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0, null, undefined, STOP_PROFILE);
    });

    expect((map.getSource("active-route") as { lineMetrics?: boolean }).lineMetrics).toBe(true);
    const routeLayer = map.getLayer("active-route-line") as MockLayer;
    expect(routeLayer.paint?.["line-gradient"]).toEqual(buildRouteLineGradient(STOP_PROFILE));
    expect(routeLayer.paint?.["line-color"]).toBeUndefined();
  });

  it("falls back to a flat delay colour when no stop profile is available", () => {
    setReducedMotion(true);
    const map = makeMockMap();
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0);
    });

    const routeLayer = map.getLayer("active-route-line") as MockLayer;
    expect(routeLayer.paint?.["line-color"]).toBe(delayRampResolved(7));
    expect(routeLayer.paint?.["line-gradient"]).toBeUndefined();
  });

  it("adds a calm flow-dash layer above the casing and the route line", () => {
    setReducedMotion(true);
    const map = makeMockMap();
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0);
    });

    const flowLayer = map.getLayer(ACTIVE_ROUTE_FLOW_LAYER) as MockLayer;
    expect(flowLayer).toBeDefined();
    expect(flowLayer.paint?.["line-width"]).toBe(2);
    expect(flowLayer.paint?.["line-dasharray"]).toEqual([FLOW_DASH.dash, FLOW_DASH.gap]);
    const ids = map.layers.map((l) => l.id);
    expect(ids.indexOf("active-route-casing")).toBeLessThan(ids.indexOf(ACTIVE_ROUTE_FLOW_LAYER));
    expect(ids.indexOf("active-route-line")).toBeLessThan(ids.indexOf(ACTIVE_ROUTE_FLOW_LAYER));
  });

  it("removes the flow layer along with the rest of the route overlay when the route is cleared", () => {
    setReducedMotion(true);
    const map = makeMockMap();
    const { rerender } = renderHook(
      ({ route }: { route: string | null }) => {
        const mapRef = useRef(map as never);
        useOperationsMapLayers(mapRef, LIVE, SHAPE, route, 420, 1, 0);
      },
      { initialProps: { route: "12" as string | null } },
    );
    expect(map.getLayer(ACTIVE_ROUTE_FLOW_LAYER)).toBeDefined();
    rerender({ route: null });
    expect(map.getLayer(ACTIVE_ROUTE_FLOW_LAYER)).toBeUndefined();
  });

  it("schedules the flow animation loop when motion is allowed", () => {
    setReducedMotion(false);
    const raf = vi.spyOn(window, "requestAnimationFrame").mockReturnValue(1);
    const map = makeMockMap();
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0);
    });
    expect(raf).toHaveBeenCalled();
  });

  it("schedules no flow animation loop under prefers-reduced-motion: reduce", () => {
    setReducedMotion(true);
    const raf = vi.spyOn(window, "requestAnimationFrame").mockReturnValue(1);
    const map = makeMockMap();
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0);
    });
    expect(raf).not.toHaveBeenCalled();
  });

  it("advances the flow layer's dasharray on each animation frame", () => {
    setReducedMotion(false);
    let tick: FrameRequestCallback = () => {};
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => { tick = cb; return 1; });
    vi.spyOn(performance, "now").mockReturnValue(0);
    const map = makeMockMap();
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0);
    });

    // The clock starts on the first frame, so 500 ms later the dash is 500 ms on.
    tick(0);
    tick(500);
    expect(map.getPaintProperty(ACTIVE_ROUTE_FLOW_LAYER, "line-dasharray")).toEqual(flowDashArrayAtPhase(500));
  });

  it("throttles dasharray writes rather than repainting on every frame", () => {
    setReducedMotion(false);
    let tick: FrameRequestCallback = () => {};
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => { tick = cb; return 1; });
    vi.spyOn(performance, "now").mockReturnValue(0);
    const map = makeMockMap();
    const painted = vi.spyOn(map, "setPaintProperty");
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0);
    });
    tick(0);
    painted.mockClear();

    tick(1000);
    expect(painted).toHaveBeenCalledTimes(1);

    // A frame arriving well inside the throttle window carries no visible
    // change, so it must not reach the map at all.
    tick(1000 + FLOW_PAINT_INTERVAL_MS / 2);
    expect(painted).toHaveBeenCalledTimes(1);

    tick(1000 + FLOW_PAINT_INTERVAL_MS);
    expect(painted).toHaveBeenCalledTimes(2);
    expect(map.getPaintProperty(ACTIVE_ROUTE_FLOW_LAYER, "line-dasharray"))
      .toEqual(flowDashArrayAtPhase(1000 + FLOW_PAINT_INTERVAL_MS));
  });

  it("recolours the flow overlay when the theme toggles under a selected route", () => {
    setReducedMotion(true);
    document.documentElement.dataset.theme = "light";
    document.documentElement.style.setProperty("--accent", LIGHT_ACCENT);
    const map = makeMockMap();
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0);
    });
    expect((map.getLayer(ACTIVE_ROUTE_FLOW_LAYER) as MockLayer).paint?.["line-color"]).toBe(LIGHT_ACCENT);

    // The source already exists, so the re-run takes the update branch rather
    // than re-adding the layer — the path where a resolved colour can be left
    // behind at the theme that created it.
    document.documentElement.style.setProperty("--accent", DARK_ACCENT);
    act(() => applyTheme("dark"));

    expect(map.getPaintProperty(ACTIVE_ROUTE_FLOW_LAYER, "line-color")).toBe(DARK_ACCENT);
  });
});

describe("a theme toggle repaints layers whose source already exists", () => {
  const LIGHT = { "--accent": "#3355E0", "--bg-surface": "#ffffff", "--d4": "#915041" };
  const DARK = { "--accent": "#86A2FF", "--bg-surface": "#131B26", "--d4": "#DC8479" };

  function paintTokens(tokens: typeof LIGHT) {
    for (const [prop, value] of Object.entries(tokens)) document.documentElement.style.setProperty(prop, value);
  }

  afterEach(() => {
    for (const prop of Object.keys(LIGHT)) document.documentElement.style.removeProperty(prop);
    delete document.documentElement.dataset.theme;
    vi.restoreAllMocks();
  });

  /** Mounts with a trip inspected under the light theme, then toggles to dark.
   *  Every source exists by then, so the re-run takes the update branch. */
  function mountThenToggleToDark(): MockMap {
    setReducedMotion(true);
    document.documentElement.dataset.theme = "light";
    paintTokens(LIGHT);
    const map = makeMockMap();
    renderHook(() => {
      const mapRef = useRef(map as never);
      useOperationsMapLayers(mapRef, LIVE, SHAPE, "12", 420, 1, 0, "trip-1", PROGRESS);
    });
    paintTokens(DARK);
    act(() => applyTheme("dark"));
    return map;
  }

  function expectRepainted(map: MockMap, layerId: string, paint: Record<string, unknown>) {
    for (const [property, value] of Object.entries(paint)) {
      expect(map.getPaintProperty(layerId, property), `${layerId} ${property}`).toEqual(value);
    }
  }

  it("recolours the inspected trip's trail, direction arrows and stop marks", () => {
    const map = mountThenToggleToDark();

    expect(map.getPaintProperty("trip-progress-line", "line-color")).toBe(DARK["--accent"]);
    expect(map.getPaintProperty("trip-progress-direction", "text-color")).toBe(readableInkOn(DARK["--accent"]));
    expect(map.getPaintProperty("trip-progress-direction", "text-halo-color")).toBe(DARK["--accent"]);
    expect(map.getPaintProperty("trip-progress-stops", "circle-stroke-color")).toBe(DARK["--bg-surface"]);
    expect(map.getPaintProperty("trip-progress-stops", "circle-color")).toEqual(
      ["step", ["/", ["get", "delay_sec"], 60], ...delayRampStops()],
    );
    expect(delayRampStops()).toContain(DARK["--d4"]);
  });

  it("recolours the selected route's casing from the theme surface", () => {
    const map = mountThenToggleToDark();

    expect(map.getPaintProperty("active-route-casing", "line-color")).toBe(surfaceColorResolved());
    expect(map.getPaintProperty("active-route-casing", "line-color")).toBe(DARK["--bg-surface"]);
  });

  it("paints the inspected trip's stop labels with the theme's label ink and repaints them on a toggle", () => {
    const map = mountThenToggleToDark();

    expectRepainted(map, "trip-progress-labels", labelPaint());
    expect(map.getPaintProperty("trip-progress-labels", "text-halo-color")).toBe(DARK["--bg-surface"]);
  });

  it("recolours the live vehicle marks and labels", () => {
    const map = mountThenToggleToDark();

    expectRepainted(map, LIVE_TRIPS_LAYER, vehicleCirclePaint());
    expectRepainted(map, LIVE_TRIPS_LABEL_LAYER, labelPaint());
    const strokeColor = map.getPaintProperty(LIVE_TRIPS_LAYER, "circle-stroke-color") as unknown[];
    expect(strokeColor).toEqual(["case", ["boolean", ["get", "selected"], false], DARK["--accent"], DARK["--bg-surface"]]);
    expect(map.getPaintProperty(LIVE_TRIPS_LABEL_LAYER, "text-halo-color")).toBe(DARK["--bg-surface"]);
  });
});

describe("useOperationsMapLayers agency reveal", () => {
  afterEach(() => vi.restoreAllMocks());
  const HIRODEN: [number, number, number, number] = [132.18, 34.1, 132.92, 34.67];
  const NO_TRIPS: LiveTripsResponse = { ...LIVE, rows: [] };
  type Args = { live?: LiveTripsResponse; route?: string | null; agency?: number; bounds: [number, number, number, number] | null | "pending" };
  function mount(map: MockMap, initial: Args) {
    return renderHook(
      ({ live = NO_TRIPS, route = null, agency = 8, bounds }: Args) => {
        const mapRef = useRef(map as never);
        useOperationsMapLayers(mapRef, live, undefined, route, 0, agency, 0, null, undefined, undefined, 0, bounds);
      },
      { initialProps: initial },
    );
  }
  const framed = (fit: ReturnType<typeof vi.spyOn>, call = 0) =>
    (fit.mock.calls[call][0] as { toArray: () => number[][] }).toArray();

  it("frames the agency's stops on arrival, with no live trip to frame", () => {
    const map = makeMockMap();
    const fit = vi.spyOn(map, "fitBounds");
    mount(map, { bounds: HIRODEN });
    expect(fit).toHaveBeenCalledTimes(1);
    expect(framed(fit)).toEqual([[132.18, 34.1], [132.92, 34.67]]);
  });

  it("frames each agency once, not again on every poll, and frames the next agency it is switched to", () => {
    const map = makeMockMap();
    const fit = vi.spyOn(map, "fitBounds");
    const { rerender } = mount(map, { bounds: HIRODEN });
    rerender({ bounds: HIRODEN, live: LIVE });
    expect(fit).toHaveBeenCalledTimes(1);
    rerender({ agency: 1, bounds: [140.65, 40.74, 140.86, 40.95] });
    expect(fit).toHaveBeenCalledTimes(2);
    expect(framed(fit, 1)).toEqual([[140.65, 40.74], [140.86, 40.95]]);
  });

  it("waits for the agency's extent rather than framing the first trips to arrive", () => {
    const map = makeMockMap();
    const fit = vi.spyOn(map, "fitBounds");
    const { rerender } = mount(map, { bounds: "pending", live: LIVE });
    expect(fit).not.toHaveBeenCalled();
    rerender({ bounds: HIRODEN, live: LIVE });
    expect(framed(fit)).toEqual([[132.18, 34.1], [132.92, 34.67]]);
  });

  it("frames the live trips when the agency has no located stops", () => {
    const map = makeMockMap();
    const fit = vi.spyOn(map, "fitBounds");
    mount(map, { bounds: null, live: LIVE });
    expect(framed(fit)).toEqual([[140.7, 40.8], [140.7, 40.8]]);
  });

  it("leaves the camera to a selected route, which frames its own shape", () => {
    const map = makeMockMap();
    const fit = vi.spyOn(map, "fitBounds");
    mount(map, { bounds: HIRODEN, live: LIVE, route: "12" });
    expect(fit).not.toHaveBeenCalled();
  });
});
