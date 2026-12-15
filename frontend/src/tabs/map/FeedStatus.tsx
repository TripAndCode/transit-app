import { useId } from "react";
import { useTranslation } from "react-i18next";
import { RefreshCw } from "lucide-react";
import type { ServiceHoursResponse } from "../../api/types";
import { CLOCK_SKEW_ALLOWANCE_MS } from "../../utils/clockSkew";
import { formatJstTime, formatReportTime } from "../../utils/format";
import { relativeTime } from "../../utils/relativeTime";
import type { EmptyMapReason } from "./emptyMapReason";
import { quietFor } from "./format";
import { MAX_REPORT_AGE_MS } from "./liveRowsFilter";
import "./feedStatus.css";

type Freshness = "normal" | "delayed" | "stale" | "unknown";
type T = ReturnType<typeof useTranslation>["t"];
type Hours = ServiceHoursResponse["hours"];

function freshnessFor(timestamp: string | null, now: number): Freshness {
  if (!timestamp) return "unknown";
  const age = now - new Date(timestamp).getTime();
  // Rows this far ahead of the client clock are still drawn as live
  // (filterLiveRows), so the line judges them by the same allowance.
  if (!Number.isFinite(age) || age < CLOCK_SKEW_ALLOWANCE_MS) return "unknown";
  if (age <= 2 * 60_000) return "normal";
  if (age <= MAX_REPORT_AGE_MS) return "delayed";
  return "stale";
}

/** Why nothing is reporting. The timetable's hours, or the night without
 *  them, are named only when they account for the silence, and a stalled feed
 *  says since when it has been quiet. */
function quietCopy(reason: EmptyMapReason, latestReport: string | null, hours: Hours, clock: number, t: T): { title: string; hint?: string } {
  if (reason === "none") return { title: t("operations.empty.none_title") };
  if (reason === "ended" && hours) {
    return {
      title: t("operations.empty.ended_title", { time: formatJstTime(hours.last_arrival_at) }),
      hint: t("operations.empty.ended_hint"),
    };
  }
  if (reason === "before_first" && hours) {
    return {
      title: t("operations.empty.before_first_title", { time: formatJstTime(hours.first_departure_at) }),
      hint: t("operations.empty.before_first_hint"),
    };
  }
  if (reason === "overnight") return { title: t("operations.empty.title"), hint: t("operations.empty.overnight_hint") };
  if (reason === "stale" && latestReport) {
    return {
      title: t("operations.empty.stale_title", {
        time: formatReportTime(latestReport),
        duration: quietFor(clock - Date.parse(latestReport), t),
      }),
      hint: t("operations.empty.stale_hint"),
    };
  }
  return { title: t("operations.empty.title") };
}

function ReceiptLine({ latestReport, clock, t }: { latestReport: string | null; clock: number; t: T }) {
  const freshness = freshnessFor(latestReport, clock);
  return (
    <p className={`feed-status__line feed-status__line--${freshness}`}>
      <span aria-hidden="true" />
      {!latestReport
        ? t("operations.no_update")
        : freshness === "stale"
          ? t("operations.feed_quiet", { duration: quietFor(clock - Date.parse(latestReport), t), time: formatReportTime(latestReport) })
          : t("operations.last_updated", { when: relativeTime(latestReport, clock) })}
    </p>
  );
}

/** The live screen's one statement of the feed: when it last reported, the
 *  day's timetable and the refresh. While nothing is reporting it heads the
 *  side panel and says why, once; the shell chip and the map stay silent. */
export function FeedStatus({
  latestReport,
  clock,
  quiet,
  hours,
  refreshing,
  refreshDisabled,
  refreshMessage,
  onRefresh,
  onShowLastReported,
}: {
  latestReport: string | null;
  clock: number;
  /** Why nothing is reporting, or null while trips are. */
  quiet: EmptyMapReason | null;
  hours: Hours;
  refreshing: boolean;
  refreshDisabled: boolean;
  refreshMessage: string | null;
  onRefresh: () => void;
  onShowLastReported?: () => void;
}) {
  const { t } = useTranslation();
  const headingId = useId();
  const quietTitle = quiet == null ? null : quietCopy(quiet, latestReport, hours, clock, t);
  // A heading that already dates the silence, or names the hour that explains
  // it, is not repeated by the receipt or the timetable line beneath it.
  const headingDatesFeed = quiet === "none" || (quiet === "stale" && latestReport != null);
  const headingNamesHours = (quiet === "ended" || quiet === "before_first") && hours != null;
  const hoursLine = hours && !headingNamesHours ? (
    <p className="feed-status__hours">
      {t("operations.status.hours", { first: formatJstTime(hours.first_departure_at), last: formatJstTime(hours.last_arrival_at) })}
    </p>
  ) : null;
  const refresh = (
    <button
      type="button"
      className={`btn ${quietTitle ? "btn--primary" : "btn--secondary"} btn--sm feed-status__refresh`}
      onClick={onRefresh}
      disabled={refreshDisabled}
      aria-busy={refreshing}
    >
      <RefreshCw size={14} aria-hidden="true" />
      {t("operations.refresh_now")}
    </button>
  );
  // One wrapper and one live region in both states: a refresh that brings the
  // first trips, or finds the feed gone quiet, must not remount the region
  // that announces it.
  return (
    <section
      className={quietTitle ? "feed-status feed-status--quiet" : "feed-status"}
      aria-labelledby={quietTitle ? headingId : undefined}
    >
      {quietTitle ? (
        <>
          <h2 id={headingId} className="feed-status__title">{quietTitle.title}</h2>
          {quietTitle.hint && <p className="feed-status__hint">{quietTitle.hint}</p>}
          {!headingDatesFeed && <ReceiptLine latestReport={latestReport} clock={clock} t={t} />}
          {hoursLine}
          <p className="feed-status__basis">{t("operations.status.arrives_hint")}</p>
          <div className="feed-status__actions">
            {refresh}
            {onShowLastReported && (
              <button type="button" className="btn btn--ghost btn--sm" onClick={onShowLastReported}>
                {t("operations.empty.show_last_reported")}
              </button>
            )}
          </div>
        </>
      ) : (
        <>
          <div className="feed-status__row">
            <ReceiptLine latestReport={latestReport} clock={clock} t={t} />
            {refresh}
          </div>
          {hoursLine}
        </>
      )}
      <span className="feed-status__result" aria-live="polite">{refreshMessage}</span>
    </section>
  );
}
