import { useTranslation } from "react-i18next";
import type { RouteShapeStop } from "../../api/types";
import { PlaceLink } from "../PlaceLink";
import type { PlaceContext } from "../../pages/places/placesApi";
import { SHARED_TABLE, td, th } from "../tableStyles";
import { fixedTenth, formatDateRange, formatNumber } from "../../utils/format";
import { FEW_DATA_MIN_SAMPLES, isFewData } from "../fewData";
import { barShare, matchedPrevious, stopBarScale, stopSamplesRange } from "./stopSeries";
import { missingStopKey, previousWindow, windowDays, type SegmentRise } from "./routeDossier";
import "../../styles/focusedAnalysis.css";

// A route's delay by stop, as its page draws it from one route-shape
// response: fetched live, or stored by a snapshot. Each part takes the stops
// and the reader's choices as props and fetches nothing.

/** Where delay grows most along the route, and the next largest. */
export function RiseHeadline({ rise, nextRise }: { rise: SegmentRise | undefined; nextRise: SegmentRise | undefined }) {
  const { t } = useTranslation("design");
  if (!rise) return null;
  return <div className="route-rise">
    <p className="route-rise__headline">{t("riseHeadline", { from: rise.from.stop_name, to: rise.to.stop_name, min: fixedTenth(rise.increaseMin) })}</p>
    {nextRise && <p className="focus-muted">{t("riseNext", { from: nextRise.from.stop_name, to: nextRise.to.stop_name, min: fixedTenth(nextRise.increaseMin) })}</p>}
  </div>;
}

/** How many observations each stop rests on, said under the heading so a
 *  single stop's figure is read against it. Stops never observed are left
 *  out of the range; they say so in their own row. */
export function StopSamplesNote({ stops }: { stops: RouteShapeStop[] }) {
  const { t } = useTranslation("design");
  const range = stopSamplesRange(stops);
  if (!range) return null;
  const text = range.min === range.max
    ? formatNumber(range.min)
    : t("stopsRange", { min: formatNumber(range.min), max: formatNumber(range.max) });
  const key = isFewData(range.max, FEW_DATA_MIN_SAMPLES) ? "stopsNoteThin"
    : isFewData(range.min, FEW_DATA_MIN_SAMPLES) ? "stopsNoteSomeThin"
      : "stopsNote";
  return <p className="focus-muted stop-bars__note">{t(key, { range: text, floor: FEW_DATA_MIN_SAMPLES })}</p>;
}

const REFERENCE_MIN = 5;

/** Every stop's mean delay over `from`..`to` as a named bar on one shared
 *  scale, in route order, with the equal-length window before it as a
 *  column of numbers when `compare` is on. */
export function StopDelayBars({
  stops,
  previous,
  compare,
  selected,
  onSelect,
  from,
  to,
}: {
  stops: RouteShapeStop[];
  previous: RouteShapeStop[];
  compare: boolean;
  selected: number;
  onSelect: (sequence: number) => void;
  from: string;
  to: string;
}) {
  const { t } = useTranslation("design");
  const { max, ticks } = stopBarScale(stops);
  const at = (min: number) => `${(min / max) * 100}%`;
  const previousLabel = t("previous", { days: windowDays(from, to) });
  const prior = previousWindow(from, to);
  const figure = td({ align: "right" });
  return <>
    <div className="focus-table-wrap"><table className="stop-bars" style={SHARED_TABLE}>
      <thead><tr>
        <th style={th({ width: "3em", align: "right" })}>{t("order")}</th>
        <th style={th({ width: "28%" })}>{t("stop")}</th>
        <th style={{ ...th(), textTransform: "none", letterSpacing: 0 }}><div className="stop-bars__ticks">{ticks.map((tick) => <span key={tick} style={{ left: at(tick) }}>{t("barMinutes", { min: tick })}</span>)}</div></th>
        <th style={th({ width: "6.5em", align: "right" })}>{t("meanColumn")}</th>
        {compare && <th style={th({ width: "7em", align: "right" })}>{previousLabel}</th>}
        <th style={th({ width: "6em", align: "right" })}>{t("samples")}</th>
      </tr></thead>
      <tbody>
        {stops.map((s, i) => {
          const pressed = s.stop_sequence === selected;
          const prev = compare ? matchedPrevious(s, previous) : null;
          return <tr key={s.stop_sequence} className={pressed ? "stop-bars__row stop-bars__row--selected" : "stop-bars__row"}>
            <td style={{ ...figure, color: "var(--text-secondary)" }}>{formatNumber(i + 1)}</td>
            <td style={td()}><button type="button" className="stop-bars__stop" aria-pressed={pressed} onClick={() => onSelect(s.stop_sequence)}>{s.stop_name}</button></td>
            <td style={td()}>{s.avg_min == null
              ? <span className="focus-muted">{t(missingStopKey(s, stops))}</span>
              : <div className="stop-bars__track" aria-hidden="true">
                <div className="stop-bars__fill" style={{ width: `${barShare(s.avg_min, max) * 100}%` }} />
                <div className="stop-bars__ref" style={{ left: at(REFERENCE_MIN) }} />
              </div>}</td>
            <td style={figure}>{s.avg_min == null ? "—" : fixedTenth(s.avg_min)}</td>
            {compare && <td style={figure}>{prev == null ? "—" : fixedTenth(prev)}</td>}
            <td style={figure}>{formatNumber(s.samples)}</td>
          </tr>;
        })}
      </tbody>
    </table></div>
    <p className="focus-muted">{t("selected")} {formatDateRange(from, to)}{compare && ` · ${previousLabel} ${formatDateRange(prior.from, prior.to)}`}</p>
  </>;
}

/** The chosen stop's own mean delay and observations, and a picker for it. */
export function SelectedStopAside({
  agencyId,
  placeContext,
  stops,
  selected,
  onSelect,
}: {
  agencyId: number | null;
  placeContext?: PlaceContext;
  stops: RouteShapeStop[];
  selected: RouteShapeStop | undefined;
  onSelect: (sequence: number) => void;
}) {
  const { t } = useTranslation("design");
  return <aside className="focus-aside"><label>{t("selectedStop")}<select style={{ width: "100%", margin: "12px 0" }} value={selected?.stop_sequence ?? ""} onChange={(e) => onSelect(Number(e.target.value))}>
    {stops.map((s) => <option key={s.stop_sequence} value={s.stop_sequence}>{s.stop_name}</option>)}
  </select></label><p><strong className="num">{selected?.avg_min == null ? "—" : fixedTenth(selected.avg_min)}</strong> {t("minutes")}</p><p>{t("samples")} {formatNumber(selected?.samples ?? 0)}</p>{agencyId != null && selected?.stop_id && <PlaceLink agencyId={agencyId} stopId={selected.stop_id} context={placeContext} />}</aside>;
}
