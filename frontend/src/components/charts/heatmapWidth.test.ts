import { describe, expect, it } from "vitest";
import { heatmapCellWidth, MAX_CELL_W, MIN_CELL_W } from "./heatmapWidth";

describe("heatmapCellWidth", () => {
  it("fills the available width when the dates need all of it", () => {
    expect(heatmapCellWidth(20, 500)).toBe(25);
  });

  it("caps a short period's cells so they do not become giant blocks", () => {
    expect(heatmapCellWidth(3, 800)).toBe(MAX_CELL_W);
  });

  it("keeps the minimum for a long period, which then scrolls", () => {
    expect(heatmapCellWidth(90, 600)).toBe(MIN_CELL_W);
  });

  it("falls back to a 360px plot before the container is measured", () => {
    expect(heatmapCellWidth(20, null)).toBe(18);
    expect(heatmapCellWidth(60, null)).toBe(MIN_CELL_W);
  });
});
