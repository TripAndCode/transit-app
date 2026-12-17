import { describe, expect, it } from "vitest";
import type { Agency } from "../../api/types";
import i18n from "../../i18n";
import { agencyFacts, onTimeWindowText } from "./welcomeFacts";

void i18n.changeLanguage("en");

const HIROSHIMA_FEED = "https://ajt-mobusta-gtfs.mcapps.jp/realtime/9/trip_updates.bin";
const AOMORI_FEED = "https://aomoricitybus.com/TripUpdate.pb";
const UNKNOWN_FEED = "https://example.org/feed.pb";

function agency(agency_id: number, feed_url: string, latest_data_date: string | null): Agency {
  return { agency_id, agency_name: `A${agency_id}`, feed_url, static_url: null, latest_data_date, capability_tier: "full" };
}

describe("agencyFacts", () => {
  it("counts the registered agencies, the current, the stopped and the undated", () => {
    const facts = agencyFacts([
      agency(1, AOMORI_FEED, "2026-12-07"),
      agency(2, HIROSHIMA_FEED, "2026-12-07"),
      agency(3, HIROSHIMA_FEED, "2026-12-01"),
      agency(4, HIROSHIMA_FEED, null),
      agency(5, HIROSHIMA_FEED, null),
    ]);
    expect(facts).toEqual({
      registered: 5,
      prefectures: ["prefectures.aomori", "prefectures.hiroshima"],
      unmapped: 0,
      newest: "2026-12-07",
      current: 2,
      stopped: 1,
      undated: 2,
    });
  });

  it("counts an agency a day or two behind the newest day as current, as the agency picker does", () => {
    const facts = agencyFacts([
      agency(1, AOMORI_FEED, "2026-12-07"),
      agency(2, AOMORI_FEED, "2026-12-06"),
      agency(3, AOMORI_FEED, "2026-12-05"),
      agency(4, AOMORI_FEED, "2026-12-04"),
    ]);
    expect(facts).toMatchObject({ current: 3, stopped: 1 });
  });

  it("names each prefecture once, in the order the list first reaches it, and leaves out feeds no known source publishes", () => {
    const facts = agencyFacts([
      agency(1, HIROSHIMA_FEED, null),
      agency(2, UNKNOWN_FEED, null),
      agency(3, AOMORI_FEED, null),
      agency(4, HIROSHIMA_FEED, null),
    ]);
    expect(facts.prefectures).toEqual(["prefectures.hiroshima", "prefectures.aomori"]);
    expect(facts.unmapped).toBe(1);
  });

  it("has no newest day and nothing observed when no agency has data", () => {
    const facts = agencyFacts([agency(1, AOMORI_FEED, null)]);
    expect(facts).toMatchObject({ newest: null, current: 0, stopped: 0, undated: 1 });
  });

  it("counts nothing for an empty list", () => {
    expect(agencyFacts([])).toEqual({
      registered: 0,
      prefectures: [],
      unmapped: 0,
      newest: null,
      current: 0,
      stopped: 0,
      undated: 0,
    });
  });
});

describe("onTimeWindowText", () => {
  it("names both sides of a window with an early edge", () => {
    expect(onTimeWindowText({ early_sec: 60, late_sec: 300 }, i18n.t)).toBe("Up to 5 min late, up to 1 min early");
  });

  it("names the late side alone when every early departure counts as on time", () => {
    expect(onTimeWindowText({ early_sec: null, late_sec: 60 }, i18n.t)).toBe("Up to 1 min late, any early departure");
  });
});
