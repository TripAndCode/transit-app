import { useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useTodayRouteSummary } from "../api/hooks";
import { toJstISO } from "../api/scope";
import { useNow } from "../hooks/useNow";
import { usePopoverDismiss } from "../hooks/usePopoverDismiss";
import { EM_DASH, FILTER_SEPARATOR, formatDate, formatJstTime, formatNumber, formatReportDateTime } from "../utils/format";
import { relativeTime } from "../utils/relativeTime";

const STALE_AFTER_MS = 24 * 60 * 60 * 1000;
/** The newest reading is fetched again on this clock, so a feed that keeps
 *  arriving is not aged from the page's load. The endpoint scans the whole
 *  service day, so the shell polls it far less often than the Map tab does. */
const READING_REFETCH_MS = 5 * 60_000;
/** The reading's age and day are re-read on this clock, so a page left open
 *  changes within a minute of the threshold or JST midnight passing. */
const AGE_RECHECK_MS = 60_000;

/** The one place that says how recent the agency's data is: the last service
 *  day the reports and charts cover, and the newest live reading. The chip
 *  opens a panel that says the same in full, with the feed's recent volume.
 *  A reading a day old or more marks the chip and heads the panel with a line
 *  saying so. With `live` false the chip names the analyzed day alone, for a
 *  screen that states the live reading itself, so the page says it once. */
export function DataFreshness({
  agencyId,
  through,
  live: withLive = true,
}: {
  agencyId: number;
  through: string | null;
  live?: boolean;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const wrapper = useRef<HTMLDivElement>(null);
  const chip = useRef<HTMLButtonElement>(null);
  const { data } = useTodayRouteSummary(agencyId, { autoRefresh: true, everyMs: READING_REFETCH_MS });
  const lastReading = data?.latest_captured_at ?? null;
  const now = useNow(AGE_RECHECK_MS);

  usePopoverDismiss(open, wrapper, (reason) => {
    setOpen(false);
    if (reason === "escape") chip.current?.focus();
  });

  if (through == null && (lastReading == null || !withLive)) return null;

  const age = lastReading ? relativeTime(lastReading, now.getTime()) : null;
  const stale = lastReading != null && now.getTime() - new Date(lastReading).getTime() >= STALE_AFTER_MS;
  const analyzed = through && t("topbar.analyzed_through", { date: formatDate(through, { year: false, weekday: true }) });
  const live =
    lastReading &&
    (toJstISO(new Date(lastReading)) === toJstISO(now)
      ? t("topbar.live_at", { time: formatJstTime(lastReading) })
      : t("topbar.last_reading", { when: age }));

  return (
    <div ref={wrapper} className="data-freshness">
      <button
        ref={chip}
        type="button"
        className="data-freshness__chip"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => setOpen(!open)}
      >
        {withLive && stale && <span className="data-freshness__dot" aria-hidden="true" />}
        {[analyzed, withLive && live].filter(Boolean).join(FILTER_SEPARATOR)}
      </button>
      {open && (
        <div id={panelId} role="region" aria-label={t("topbar.freshness.title")} className="data-freshness__panel">
          {stale && <p className="data-freshness__stale">{t("topbar.freshness.stale", { when: age })}</p>}
          <dl>
            <dt>{t("topbar.freshness.reports")}</dt>
            <dd>{through ? t("topbar.freshness.reports_through", { date: formatDate(through, { weekday: true }) }) : EM_DASH}</dd>
            <dt>{t("topbar.freshness.live")}</dt>
            <dd>{lastReading ? formatReportDateTime(lastReading) : data ? t("topbar.freshness.live_none") : EM_DASH}</dd>
            <dt>{t("topbar.freshness.readings")}</dt>
            <dd>{data ? formatNumber(data.raw_samples) : EM_DASH}</dd>
            <dt>{t("topbar.freshness.set_aside")}</dt>
            <dd>{data ? formatNumber(data.clamp_count) : EM_DASH}</dd>
          </dl>
          {/* Every set-aside count is told here; the shell banner repeats it
              only past FEED_HEALTH_BANNER_MIN_SHARE (api/feedHealth.ts). */}
          {data != null && data.clamp_count > 0 && <p>{t("topbar.freshness.set_aside_note")}</p>}
          <p>{t("topbar.freshness.note")}</p>
        </div>
      )}
    </div>
  );
}
