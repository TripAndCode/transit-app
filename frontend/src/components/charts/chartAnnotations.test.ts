import { describe, it, expect, afterEach } from "vitest";
import i18n from "../../i18n";
import type { Annotation } from "../../api/types";
import {
  explainingAnnotations,
  explanationNames,
  overlapDays,
  readHiddenKinds,
  resetHiddenKindsForTests,
  setKindHidden,
} from "./chartAnnotations";

function mark(overrides: Partial<Annotation> & Pick<Annotation, "kind" | "start_date">): Annotation {
  return {
    end_date: overrides.start_date,
    scope: "agency",
    scope_id: null,
    title: null,
    body: null,
    value: null,
    id: null,
    cause: null,
    effect: null,
    ...overrides,
  };
}

const t = i18n.getFixedT("en");

describe("overlapDays", () => {
  it("counts the shared days, both ends inclusive, and 0 for a miss", () => {
    const a = mark({ kind: "note", start_date: "2026-08-05", end_date: "2026-08-07" });
    expect(overlapDays(a, "2026-08-06", "2026-08-06")).toBe(1);
    expect(overlapDays(a, "2026-08-01", "2026-08-31")).toBe(3);
    expect(overlapDays(a, "2026-08-08", "2026-08-14")).toBe(0);
  });
});

describe("explainingAnnotations", () => {
  it("leaves out what does not overlap the window", () => {
    const before = mark({ kind: "note", start_date: "2026-08-01", end_date: "2026-08-05", title: "前" });
    const after = mark({ kind: "holiday", start_date: "2026-08-11", title: "山の日" });
    expect(explainingAnnotations([before, after], "2026-08-06", "2026-08-06")).toEqual([]);
  });

  it("ranks a route's note over the agency's, then by overlap, then the narrower span", () => {
    const agencyWide = mark({ kind: "note", start_date: "2026-08-01", end_date: "2026-08-31", title: "夏ダイヤ" });
    const agencyDay = mark({ kind: "note", start_date: "2026-08-06", title: "式典" });
    const route = mark({ kind: "note", start_date: "2026-08-06", title: "迂回", scope: "route", scope_id: "R1" });
    const rain = mark({ kind: "weather_extreme", start_date: "2026-08-06", value: 32.5 });
    expect(explainingAnnotations([agencyWide, rain, agencyDay, route], "2026-08-06", "2026-08-06").map((a) => a.title ?? a.kind)).toEqual([
      "迂回",
      "式典",
      "weather_extreme",
      "夏ダイヤ",
    ]);
    const weekOverlap = mark({ kind: "note", start_date: "2026-08-03", end_date: "2026-08-09", title: "工事" });
    expect(explainingAnnotations([agencyDay, weekOverlap], "2026-08-03", "2026-08-09").map((a) => a.title)).toEqual(["工事", "式典"]);
  });
});

describe("explanationNames", () => {
  it("names at most two, in rank order, and null when nothing overlaps", () => {
    const annotations = [
      mark({ kind: "note", start_date: "2026-08-06", title: "平和記念式典 交通規制" }),
      mark({ kind: "weather_extreme", start_date: "2026-08-06", value: 32.5 }),
      mark({ kind: "live_sampled_day", start_date: "2026-08-06" }),
    ];
    expect(explanationNames(annotations, "2026-08-06", "2026-08-06", t)).toBe("平和記念式典 交通規制, heavy rain (32.5 mm)");
    expect(explanationNames(annotations, "2026-08-07", "2026-08-07", t)).toBeNull();
  });
});

describe("annotation names", () => {
  it("floors a partly collected day's share, so one just under half never reads as half", () => {
    const gap = mark({ kind: "feed_outage", start_date: "2026-08-06", value: 49.6 });
    expect(explanationNames([gap], "2026-08-06", "2026-08-06", t)).toBe("partly collected (49% of a usual day)");
  });
});

describe("operator alerts", () => {
  it("rank after a note and before every automatic kind, and are named by their header", () => {
    const alert = mark({ kind: "service_alert", start_date: "2026-08-06", title: "運休（呉）", effect: "NO_SERVICE" });
    const note = mark({ kind: "note", start_date: "2026-08-06", title: "式典" });
    const holiday = mark({ kind: "holiday", start_date: "2026-08-06", title: "祝日" });
    expect(explanationNames([holiday, alert, note], "2026-08-06", "2026-08-06", t)).toBe("式典, 運休（呉）");
    expect(explanationNames([holiday, alert], "2026-08-06", "2026-08-06", t)).toBe("運休（呉）, 祝日");
  });

  it("are named by their description when the header is missing or they state neither cause nor effect", () => {
    const body = "呉駅の工事に伴い、8番のりばから発車します。";
    const generic = mark({ kind: "service_alert", start_date: "2026-08-06", title: "お知らせ（広電）", body, cause: "OTHER_CAUSE", effect: "OTHER_EFFECT" });
    const headless = mark({ kind: "service_alert", start_date: "2026-08-06", body, effect: "DETOUR" });
    const specific = mark({ kind: "service_alert", start_date: "2026-08-06", title: "運休（呉）", body: "現在、運休中です。", effect: "NO_SERVICE" });
    expect(explanationNames([generic], "2026-08-06", "2026-08-06", t)).toBe(body);
    expect(explanationNames([headless], "2026-08-06", "2026-08-06", t)).toBe(body);
    expect(explanationNames([specific], "2026-08-06", "2026-08-06", t)).toBe("運休（呉）");
    const long = mark({ ...generic, body: "あ".repeat(80) });
    expect(explanationNames([long], "2026-08-06", "2026-08-06", t)).toBe(`${"あ".repeat(59)}…`);
  });

  it("cut their description on whole characters, a surrogate pair or a combining mark at the cut included", () => {
    const named = (body: string) =>
      explanationNames(
        [mark({ kind: "service_alert", start_date: "2026-08-06", title: "お知らせ", body, cause: "OTHER_CAUSE", effect: "OTHER_EFFECT" })],
        "2026-08-06",
        "2026-08-06",
        t,
      );
    const lead = "あ".repeat(58);
    expect(named(`${lead}𠮷${"い".repeat(10)}`)).toBe(`${lead}𠮷…`);
    expect(named(`${lead}か\u3099${"い".repeat(10)}`)).toBe(`${lead}か\u3099…`);
  });

  it("cut on code points where Intl.Segmenter is missing, never inside a surrogate pair", () => {
    const segmenter = Intl.Segmenter;
    Object.defineProperty(Intl, "Segmenter", { value: undefined, configurable: true, writable: true });
    try {
      const body = `${"あ".repeat(58)}𠮷${"い".repeat(10)}`;
      const alert = mark({ kind: "service_alert", start_date: "2026-08-06", body, cause: "OTHER_CAUSE", effect: "OTHER_EFFECT" });
      expect(explanationNames([alert], "2026-08-06", "2026-08-06", t)).toBe(`${"あ".repeat(58)}𠮷…`);
    } finally {
      Object.defineProperty(Intl, "Segmenter", { value: segmenter, configurable: true, writable: true });
    }
  });

  it("without a header or description are named by their effect", () => {
    const alert = mark({ kind: "service_alert", start_date: "2026-08-06", effect: "REDUCED_SERVICE" });
    expect(explanationNames([alert], "2026-08-06", "2026-08-06", t)).toBe("reduced service");
  });
});

describe("hidden kinds", () => {
  afterEach(() => {
    localStorage.clear();
    resetHiddenKindsForTests();
  });

  it("ignores a stored kind it does not know", () => {
    localStorage.setItem("transit.annotationKindsHidden", "holiday,bogus");
    expect([...readHiddenKinds()]).toEqual(["holiday"]);
  });

  it("writes the switched-off kinds in display order", () => {
    setKindHidden("live_sampled_day", true);
    setKindHidden("note", true);
    setKindHidden("live_sampled_day", false);
    expect(localStorage.getItem("transit.annotationKindsHidden")).toBe("note");
  });
});
