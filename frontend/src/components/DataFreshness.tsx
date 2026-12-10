import { useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useTodayRouteSummary } from "../api/hooks";
import { toJstISO } from "../api/scope";
import { useNow } from "../hooks/useNow";
import { usePopoverDismiss } from "../hooks/usePopoverDismiss";
import { EM_DASH, FILTER_SEPARATOR, formatDate, formatNumber, formatReportDateTime, formatReportTime } from "../utils/format";
import { relativeTime } from "../utils/relativeTime";

const STALE_AFTER_MS = 24 * 60 * 60 * 1000;
/** The summary query does not poll in the shell, so the reading's age is
 *  re-read on this clock: a page left open is marked within a minute of the
 *  threshold passing. */
const AGE_RECHECK_MS = 60_000;

/** The one place that says how recent the agency's data is: the last service
 *  day the reports and charts cover, and the newest live reading. The chip
 *  opens a panel that says the same in full, with the feed's recent volume.
 *  A reading a day old or more marks the chip and heads the panel with a line
 *  saying so. */
export function DataFreshness({ agencyId, through }: { agencyId: number; through: string | null }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const wrapper = useRef<HTMLDivElement>(null);
  const chip = useRef<HTMLButtonElement>(null);
  const { data } = useTodayRouteSummary(agencyId, { autoRefresh: false });
  const lastReading = data?.latest_captured_at ?? null;
  const now = useNow(AGE_RECHECK_MS);

  usePopoverDismiss(open, wrapper, (reason) => {
    setOpen(false);
    if (reason === "escape") chip.current?.focus();
  });

  if (through == null && lastReading == null) return null;

  const age = lastReading ? relativeTime(lastReading, now.getTime()) : null;
  const stale = lastReading != null && now.getTime() - new Date(lastReading).getTime() >= STALE_AFTER_MS;
  const analyzed = through && t("topbar.analyzed_through", { date: formatDate(through, { year: false, weekday: true }) });
  const live =
    lastReading &&
    (toJstISO(new Date(lastReading)) === toJstISO(now)
      ? t("topbar.live_at", { time: formatReportTime(lastReading) })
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
        {stale && <span className="data-freshness__dot" aria-hidden="true" />}
        {[analyzed, live].filter(Boolean).join(FILTER_SEPARATOR)}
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
