import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import type { OverviewDayType, OverviewServiceSplitEntry } from "../api/types";
import { formatMinutes, roundTenth } from "../utils/format";
import type { LabelT } from "../utils/filterValueLabels";
import { DAY_TYPE_KEY } from "./dayTypeKey";

/** A bucket whose mean is compared: it has data, and enough of it. */
function comparable(entry: OverviewServiceSplitEntry): entry is OverviewServiceSplitEntry & { avg_min: number } {
  return entry.avg_min != null && !entry.insufficient;
}

function dayTypeLabel(type: OverviewDayType, t: LabelT): string {
  return t(DAY_TYPE_KEY[type]);
}

/** Two tied day types read as one subject ("Weekdays and Saturdays"). Three
 *  can never tie for one end without the ends meeting. */
function joinLabels(types: OverviewDayType[], t: LabelT): string {
  const labels = types.map((type) => dayTypeLabel(type, t));
  return labels.length === 2 ? t("overview.service_split.pair", { a: labels[0], b: labels[1] }) : labels[0];
}

/** The slowest day type against the fastest, judged on the one-decimal means
 *  the sentence prints, so it never states a gap it rounds to nothing. Null
 *  when fewer than two day types have enough data to compare. */
function serviceSplitStory(entries: OverviewServiceSplitEntry[], t: LabelT): string | null {
  const shown = entries.filter(comparable).map((e) => ({ type: e.day_type, v: roundTenth(e.avg_min) }));
  if (shown.length < 2) return null;
  const hi = Math.max(...shown.map((s) => s.v));
  const lo = Math.min(...shown.map((s) => s.v));
  if (hi === lo) return t("overview.service_split.story_same");
  return t("overview.service_split.story_slowest", {
    slowest: joinLabels(shown.filter((s) => s.v === hi).map((s) => s.type), t),
    fastest: joinLabels(shown.filter((s) => s.v === lo).map((s) => s.type), t),
    diff: formatMinutes(hi - lo),
  });
}

/** One day type's bar and figure, or why it has neither. Every bar is scaled
 *  to `max`, the largest mean on the card, so lengths compare across rows; a
 *  mean below 0 (departures early on average) draws no bar and keeps its
 *  figure. */
function SplitRow({ entry, max, t }: { entry: OverviewServiceSplitEntry; max: number; t: LabelT }) {
  const label = dayTypeLabel(entry.day_type, t);
  const mean = comparable(entry) ? entry.avg_min : null;
  const value =
    mean != null
      ? formatMinutes(mean)
      : entry.avg_min == null
        ? t("overview.service_split.no_data")
        : t("overview.service_split.insufficient");
  const width = mean != null && max > 0 ? Math.max(0, mean / max) * 100 : 0;
  return (
    <li className="ov-split-row" title={`${label} ${value}`}>
      <span className="ov-split-label">{label}</span>
      <span className="ov-pareto-track" aria-hidden="true">
        <span className="ov-pareto-fill ov-split-fill" style={{ width: `${width}%` }} />
      </span>
      <span className="ov-pareto-pct num">{value}</span>
    </li>
  );
}

/** Pulse's day-type figures: one sentence comparing them, each day type's
 *  mean as a bar on one shared scale with its figure beside it, and a link
 *  to Day types & agencies, where weekday against weekend is compared route
 *  by route. */
export function ServiceSplit({
  service_split,
  compareHref,
}: {
  /** Every bucket the agency is split into, in display order. */
  service_split: OverviewServiceSplitEntry[];
  compareHref: string;
}) {
  const { t } = useTranslation();
  const max = Math.max(0, ...service_split.filter(comparable).map((e) => e.avg_min));
  return (
    <div className="ov-card">
      <p className="ov-card-eyebrow">{t("overview.section_service_split")}</p>
      <p className="ov-card-summary">{serviceSplitStory(service_split, t) ?? t("overview.service_split.story_none")}</p>
      <ul className="ov-split-list">
        {service_split.map((entry) => (
          <SplitRow key={entry.day_type} entry={entry} max={max} t={t} />
        ))}
      </ul>
      <Link className="ov-card-link" to={compareHref}>
        {t("overview.service_split.see_compare")}
      </Link>
    </div>
  );
}
