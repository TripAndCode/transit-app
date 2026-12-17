import type { TFunction } from "i18next";
import type { OnTimeWindow } from "../../api/onTimeDefault";
import type { Agency } from "../../api/types";
import { newestDataDate, prefectureOf } from "../../components/agencyDirectory";
import { formatDuration } from "../../utils/format";

type PrefectureKey = NonNullable<ReturnType<typeof prefectureOf>>;

export type AgencyFacts = {
  registered: number;
  /** Each prefecture once, in the order the list first reaches it. */
  prefectures: PrefectureKey[];
  /** The latest day any agency has data for. */
  newest: string | null;
  /** Agencies whose data reaches that day. */
  observedThrough: number;
  /** Agencies with data that ends before it. */
  earlier: number;
  /** Agencies the list gives no data day at all. */
  undated: number;
};

/** What the agency list itself says about coverage: nothing here is sampled
 *  or estimated, so the welcome page can state it as fact. */
export function agencyFacts(agencies: Agency[]): AgencyFacts {
  const newest = newestDataDate(agencies);
  const prefectures: PrefectureKey[] = [];
  let observedThrough = 0;
  let undated = 0;
  for (const agency of agencies) {
    const prefecture = prefectureOf(agency);
    if (prefecture != null && !prefectures.includes(prefecture)) prefectures.push(prefecture);
    if (agency.latest_data_date == null) undated += 1;
    else if (agency.latest_data_date === newest) observedThrough += 1;
  }
  return {
    registered: agencies.length,
    prefectures,
    newest,
    observedThrough,
    earlier: agencies.length - observedThrough - undated,
    undated,
  };
}

/** An on-time window as a short value: both tolerances, or the late one alone
 *  when every early departure counts as on time. */
export function onTimeWindowText({ early_sec, late_sec }: OnTimeWindow, t: TFunction): string {
  const late = formatDuration(late_sec);
  return early_sec == null
    ? t("landing.facts.on_time_value_late", { late })
    : t("landing.facts.on_time_value", { late, early: formatDuration(early_sec) });
}
