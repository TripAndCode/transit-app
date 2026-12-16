import type { ReactNode } from "react";
import type { TFunction } from "i18next";
import { Radio } from "lucide-react";
import type { OnTimeWindow } from "../../api/onTimeDefault";
import { DelayScaleLegend } from "../../components/charts/DelayScaleLegend";
import { windowLabels } from "../../components/scope/scopePhrases";
import "./mapBar.css";

/** The row under the operations map: how to read the markers on one side,
 *  what can be done to the map on the other. The markers are painted with
 *  the shared delay scale, so the legend is that scale. The on-time window
 *  stands apart from it: the scale's steps are not the window's edges.
 *
 *  While the map has no trip to draw, one sentence replaces the reading
 *  aids. It says only that the map is empty; why it is empty is the feed
 *  status's to say, in one place. */
export function MapBar({ located, total, noTrips, onTimeWindow, t, children }: {
  located: number;
  total: number;
  noTrips: boolean;
  onTimeWindow: OnTimeWindow;
  t: TFunction;
  children: ReactNode;
}) {
  return (
    <div className="ops-map-bar">
      <div className="ops-map-bar__read" role="group" aria-label={t("operations.map.legend_label")}>
        {noTrips ? (
          <p className="ops-map-bar__empty">{t("operations.map.no_trips_line")}</p>
        ) : (
          <>
            <DelayScaleLegend title={t("operations.map.legend_title")}>
              <span className="delay-scale-legend__item">
                <i aria-hidden="true" className="ops-map-bar__trail" />
                {t("operations.map.legend_trail")}
              </span>
              <span className="delay-scale-legend__item">
                <i aria-hidden="true" className="ops-map-bar__cluster" />
                {t("operations.map.legend_cluster")}
              </span>
            </DelayScaleLegend>
            <span className="ops-map-bar__window">
              {t("operations.map.on_time_window", windowLabels(onTimeWindow, t))}
            </span>
            {total > 0 && (
              <span className="ops-map-bar__note">
                <Radio size={13} aria-hidden="true" />
                {t("operations.map.disclosure", { located, total })}
              </span>
            )}
          </>
        )}
      </div>
      <div className="ops-map-bar__actions">{children}</div>
    </div>
  );
}
