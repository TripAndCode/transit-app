import type { TFunction } from "i18next";
import type {
  OverviewConcentration,
  OverviewHeadline,
  OverviewHeadlineReference,
  OverviewServiceSplitDay,
} from "../../api/types";
import { CONCENTRATION_TOP_N } from "./concentrationTopN";
import { fixedTenth, roundTo } from "../../utils/format";

/** A change under this many minutes is about the same: the figures print to
 *  0.1 min, so a smaller change is one a reader cannot see in them. */
export const FLAT_MAX_DELTA_MIN = 0.1;
/** A change under this share (percent) of the window before is about the
 *  same, whatever its minutes: an agency averaging nine minutes moves by more
 *  than 0.1 min from one period to the next without anything having changed. */
export const FLAT_MAX_DELTA_PCT = 5;
/** A change in an on-time rate under this many percentage points is about the
 *  same, whatever the rate: a rate is already a share, so a share of it would
 *  let an 80% route move four points before anything reads as changed. */
export const FLAT_MAX_DELTA_PP = 1.0;

type StoryBranch = "behind" | "ahead" | "flat";

/** Inclusive length, in days, of a window from `from` to `to` (ISO dates). */
export function windowDays(from: string, to: string): number {
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000) + 1;
}

/** "About the same" is claimed only for a change under either bound. With no
 *  share to judge by (a window before at 0 min), minutes alone decide. */
function branchFor(deltaMin: number, deltaPct: number | null): StoryBranch {
  const flat = Math.abs(deltaMin) < FLAT_MAX_DELTA_MIN || (deltaPct != null && Math.abs(deltaPct) < FLAT_MAX_DELTA_PCT);
  if (flat) return "flat";
  return deltaMin > 0 ? "behind" : "ahead";
}

/** How the headline compares with its trailing reference. */
export type ReferenceJudgement = "better" | "flat" | "worse";

/**
 * The headline's judgement against its trailing reference, by the verdict's
 * own tolerance (`FLAT_MAX_DELTA_MIN`, `FLAT_MAX_DELTA_PCT`): a longer average
 * delay is worse. Null without both figures, and when either average is below
 * 0 min: departures then run early on average, and a lower figure is no
 * longer a better one.
 */
export function referenceJudgement(
  avgMin: number | null,
  reference: Pick<OverviewHeadlineReference, "avg_min" | "delta_min" | "delta_pct">,
): ReferenceJudgement | null {
  if (avgMin == null || reference.avg_min == null || reference.delta_min == null) return null;
  if (avgMin < 0 || reference.avg_min < 0) return null;
  const branch = branchFor(reference.delta_min, reference.delta_pct);
  return branch === "flat" ? "flat" : branch === "behind" ? "worse" : "better";
}

/** `value`'s change from `against` as the API states a headline's: the change
 *  rounded to `digits` decimals, and its share of `against` to 0.1%, none
 *  against 0. */
function changeFrom(value: number, against: number, digits: number): { delta: number; deltaPct: number | null } {
  const delta = roundTo(value - against, digits);
  return { delta, deltaPct: against !== 0 ? roundTo((delta / against) * 100, 1) : null };
}

/** A route's average delay against its own trailing reference, judged as
 *  `referenceJudgement` judges the headline's. */
export function avgDelayReferenceJudgement(avgMin: number | null, referenceAvgMin: number | null): ReferenceJudgement | null {
  if (avgMin == null || referenceAvgMin == null) return null;
  const { delta, deltaPct } = changeFrom(avgMin, referenceAvgMin, 2);
  return referenceJudgement(avgMin, { avg_min: referenceAvgMin, delta_min: delta, delta_pct: deltaPct });
}

/**
 * An on-time rate against its own trailing reference: a change, rounded to
 * the 0.1 point the rates print to, under `FLAT_MAX_DELTA_PP` points is about
 * the same, and a higher rate is better. Null without both figures.
 */
export function onTimeReferenceJudgement(pct: number | null, referencePct: number | null): ReferenceJudgement | null {
  if (pct == null || referencePct == null) return null;
  const delta = roundTo(pct - referencePct, 1);
  if (Math.abs(delta) < FLAT_MAX_DELTA_PP) return "flat";
  return delta > 0 ? "better" : "worse";
}

/** A share over five minutes late against its own trailing reference, by the
 *  on-time rate's tolerance: a change under `FLAT_MAX_DELTA_PP` points, rounded
 *  to the 0.1 point the shares print to, is about the same, and a lower share is
 *  better. Null without both figures. */
export function late5ReferenceJudgement(pct: number | null, referencePct: number | null): ReferenceJudgement | null {
  if (pct == null || referencePct == null) return null;
  const delta = roundTo(pct - referencePct, 1);
  if (Math.abs(delta) < FLAT_MAX_DELTA_PP) return "flat";
  return delta < 0 ? "better" : "worse";
}

type ComparedHeadline = Pick<OverviewHeadline, "avg_min" | "reference">;

/**
 * The period-overview hero's verdict: a short status chip and one sentence
 * stating the headline's average, the trailing reference's, and the change
 * between them. The branch is `referenceJudgement`'s, so the chip beside the
 * hero figure and this sentence share one rule and one baseline. Pure
 * template selection plus i18n interpolation -- no LLM, no randomness, same
 * inputs always produce the same keys and values.
 *
 * Null when the reference states no judgement: it is withheld (the hero's
 * reference line says why), or either average is below 0 min, where a
 * lower figure is no longer a better one.
 */
export function storyVerdict(headline: ComparedHeadline, t: TFunction): { state: string; sentence: string } | null {
  const ref = headline.reference;
  if (!ref || ref.reason != null) return null;
  const judgement = referenceJudgement(headline.avg_min, ref);
  if (judgement == null || headline.avg_min == null || ref.avg_min == null || ref.delta_min == null) return null;
  const branch: StoryBranch = judgement === "flat" ? "flat" : judgement === "worse" ? "behind" : "ahead";
  const count = ref.days;
  const delta = fixedTenth(Math.abs(ref.delta_min));
  const current = fixedTenth(headline.avg_min);
  const previous = fixedTenth(ref.avg_min);
  if (branch === "flat") {
    return {
      state: t("overview.story.state_flat", { count }),
      sentence: t("overview.story.flat", { count, current, previous }),
    };
  }
  const change =
    ref.delta_pct != null
      ? t("overview.story.change_pct", { delta, pct: Math.round(Math.abs(ref.delta_pct)) })
      : t("overview.story.change", { delta });
  return {
    state: t(`overview.story.state_${branch}`, { count, delta }),
    sentence: t(`overview.story.${branch}`, { count, current, previous, change }),
  };
}

/** The latest day is called out only when it is among this many slowest... */
const LATEST_DAY_MAX_RANK = 3;
/** ...of at least this many days observed: over fewer, a rank says little. */
const LATEST_DAY_MIN_DAYS = 7;
/** A latest day observed less than this share of a usual day of its own day
 *  type was collected only in part, so its average covers some of its hours
 *  and is not ranked against whole days. */
const LATEST_DAY_MIN_SHARE = 0.5;
/** The other days of its type a latest day needs for "a usual day" to mean
 *  anything. */
const LATEST_DAY_MIN_PEERS = 3;

function median(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

/** Where the latest day (`latestDate`, the headline window's last day) stands
 *  among the days observed in the period, slowest first, when it is one of
 *  the slowest few; null otherwise. Ties share a rank. Only days with data
 *  count, so `days` can be fewer than the period's length. */
export function latestDayStanding(
  daily: OverviewServiceSplitDay[],
  latestDate: string,
): { date: string; avgMin: number; rank: number; days: number } | null {
  const latest = daily.find((d) => d.date === latestDate);
  if (!latest || daily.length < LATEST_DAY_MIN_DAYS) return null;
  const peers = daily.filter((d) => d.day_type === latest.day_type && d.date !== latest.date).map((d) => d.samples);
  if (peers.length < LATEST_DAY_MIN_PEERS || latest.samples < median(peers) * LATEST_DAY_MIN_SHARE) return null;
  const rank = 1 + daily.filter((d) => d.avg_min > latest.avg_min).length;
  return rank <= LATEST_DAY_MAX_RANK ? { date: latest.date, avgMin: latest.avg_min, rank, days: daily.length } : null;
}

/** The share of delay (whole percent) carried by the routes the concentration
 *  card lists, and how many routes that is; null when there are none. */
export function topRoutesShare(concentration: OverviewConcentration | null): { share: number; count: number } | null {
  const topRoutes = concentration?.top_routes.slice(0, CONCENTRATION_TOP_N) ?? [];
  if (topRoutes.length === 0) return null;
  return {
    share: Math.round(topRoutes.reduce((sum, r) => sum + r.share_pct, 0)),
    count: topRoutes.length,
  };
}
