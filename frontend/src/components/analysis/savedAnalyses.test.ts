import { describe, it, expect, beforeEach, vi } from "vitest";
import { readAnalyses, deleteAnalysis } from "./savedAnalyses";
import { blockStorage } from "../../test/blockStorage";

const STORAGE_ID = "transit.savedAnalyses.v1";
const row = { id: "a1", agencyId: 1, title: "Coast mornings", query: "from=2026-01-01&to=2026-01-31&compare=1", savedAt: "2026-01-31T00:00:00.000Z" };
const seed = (rows: unknown) => localStorage.setItem(STORAGE_ID, JSON.stringify(rows));

describe("savedAnalyses (localStorage)", () => {
  beforeEach(() => localStorage.clear());

  it("reads the analyses this browser already holds", () => {
    seed([row]);
    expect(readAnalyses()).toEqual([row]);
  });

  it("skips malformed rows and a non-array value", () => {
    seed([row, { id: 2, agencyId: 1, title: "bad id", query: "", savedAt: "" }, { id: "b", agencyId: 1.5, title: "x", query: "", savedAt: "" }]);
    expect(readAnalyses()).toEqual([row]);
    seed({ not: "an array" });
    expect(readAnalyses()).toEqual([]);
  });

  it("deletes a saved analysis", () => {
    seed([row, { ...row, id: "a2", title: "Other" }]);
    expect(deleteAnalysis("a1")).toBe(true);
    expect(readAnalyses().map((r) => r.id)).toEqual(["a2"]);
  });

  it("returns false instead of throwing when localStorage.setItem fails on delete", () => {
    seed([row]);
    const spy = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("localStorage unavailable");
    });
    expect(() => deleteAnalysis("a1")).not.toThrow();
    expect(deleteAnalysis("a1")).toBe(false);
    spy.mockRestore();
  });

  it("reads none and reports a refused delete where site data is blocked", () => {
    blockStorage("localStorage");
    expect(readAnalyses()).toEqual([]);
    expect(deleteAnalysis("a1")).toBe(false);
  });
});
