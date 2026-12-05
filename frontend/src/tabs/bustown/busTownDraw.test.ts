import { describe, it, expect, vi, afterEach } from "vitest";
import { drawBusTownFrame, type BusTownPalette } from "./busTownDraw";
import type { BusTownBus, Projection } from "./busTownModel";

const IDENTITY_PROJECTION: Projection = (lat, lon) => ({ x: lon, y: lat });

/** Distinct from every fallback `resolveBusTownPalette` could reach, so a
 *  regression that falls back to a constant instead of using these values
 *  still fails the fill-colour assertions below. */
const PALETTE: BusTownPalette = {
  background: "#ffffff",
  line: "#D6DDE6",
  stopDot: "#5E6982",
  stopRing: "#F6F7FB",
  ramp: ["#000001", "#000002", "#000003", "#000004", "#000005"],
};

function bus(tripId: string, delayMin: number): BusTownBus {
  return { tripId, routeCode: null, lat: 35.0, lon: 139.0, delayMin };
}

function makeFakeCtx() {
  const fillStylesAtArc: string[] = [];
  const ctx = {
    clearRect: vi.fn(),
    fillRect: vi.fn(),
    beginPath: vi.fn(),
    moveTo: vi.fn(),
    lineTo: vi.fn(),
    stroke: vi.fn(),
    arc: vi.fn(() => fillStylesAtArc.push(ctx.fillStyle)),
    fill: vi.fn(),
    fillStyle: "",
    strokeStyle: "",
    lineWidth: 0,
    globalAlpha: 1,
  } as unknown as CanvasRenderingContext2D & { fillStyle: string };
  return { ctx, fillStylesAtArc };
}

describe("drawBusTownFrame bus colour", () => {
  afterEach(() => vi.restoreAllMocks());

  it("paints each bus in its delay's ramp step from the resolved palette, without calling getComputedStyle", () => {
    const getComputedStyleSpy = vi.spyOn(window, "getComputedStyle");
    const { ctx, fillStylesAtArc } = makeFakeCtx();
    const buses = [bus("early", -2), bus("a", 1.4), bus("b", 1.5), bus("c", 3), bus("d", 4.9), bus("e", 5), bus("f", 12)];

    drawBusTownFrame(ctx, 100, 100, IDENTITY_PROJECTION, [], [], buses, PALETTE);

    expect(getComputedStyleSpy).not.toHaveBeenCalled();
    expect(fillStylesAtArc).toEqual(["#000001", "#000001", "#000002", "#000003", "#000004", "#000005", "#000005"]);
  });
});
