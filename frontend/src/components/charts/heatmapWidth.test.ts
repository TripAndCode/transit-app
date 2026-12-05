import { describe, expect, it } from "vitest";
import { dateLabelIndices, heatmapCellWidth, MAX_CELL_W, MIN_CELL_W } from "./heatmapWidth";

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

describe("dateLabelIndices", () => {
  it("labels every date when the columns leave room for each label", () => {
    expect(dateLabelIndices(5, 48)).toEqual([0, 1, 2, 3, 4]);
  });

  it("skips dates so a week of narrow columns keeps its labels apart", () => {
    expect(dateLabelIndices(7, 32)).toEqual([0, 2, 4, 6]);
  });

  it("gives the last date the label before it when the two would touch", () => {
    expect(dateLabelIndices(8, 32)).toEqual([0, 2, 4, 7]);
  });

  it("keeps a period to at most eight labels even when its columns are wide", () => {
    expect(dateLabelIndices(15, MAX_CELL_W)).toEqual([0, 2, 4, 6, 8, 10, 12, 14]);
    expect(dateLabelIndices(90, MIN_CELL_W)).toEqual([0, 12, 24, 36, 48, 60, 72, 89]);
  });

  it("labels the last date when only one label fits", () => {
    expect(dateLabelIndices(3, 18)).toEqual([2]);
    expect(dateLabelIndices(1, MIN_CELL_W)).toEqual([0]);
  });

  it("labels nothing when there are no dates", () => {
    expect(dateLabelIndices(0, MAX_CELL_W)).toEqual([]);
  });
});
