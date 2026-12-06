import { describe, it, expect } from "vitest";
import { design } from "./design";
import ja from "./locales/ja.json";

// 系統 is the unit counted per route code. 路線 names the screen and its pages,
// the corridor (路線軸), the map (路線図) and administrative or quoted names, so
// a count or a per-route phrase built on 路線 would read as a second unit.
const COUNTED_AS_ROUTE = /(\d|\}\}|上位|全)路線|路線(別|ごと|数|中)/;

function strings(node: unknown, path: string): [string, string][] {
  if (typeof node === "string") return [[path, node]];
  if (node === null || typeof node !== "object") return [];
  return Object.entries(node).flatMap(([key, value]) =>
    strings(value, path ? `${path}.${key}` : key),
  );
}

const CANDIDATES = [
  ...strings(ja, ""),
  ...strings(design.ja, "design.ja"),
].filter(([, text]) => text.includes("路線"));

describe("ja route-unit wording", () => {
  it("still has 路線 strings to check", () => {
    expect(CANDIDATES.length).toBeGreaterThan(0);
  });

  it("flags a count or per-route phrase built on 路線", () => {
    for (const text of [
      "上位5路線",
      "{{count}}路線",
      "路線別の遅延",
      "路線ごとの変化",
      "全路線",
    ]) {
      expect(text).toMatch(COUNTED_AS_ROUTE);
    }
    for (const text of [
      "路線の画面",
      "各路線のページ",
      "路線軸",
      "路線図",
      "補助・委託路線",
    ]) {
      expect(text).not.toMatch(COUNTED_AS_ROUTE);
    }
  });

  it.each(CANDIDATES)("%s counts routes as 系統", (_key, text) => {
    expect(text).not.toMatch(COUNTED_AS_ROUTE);
  });
});
