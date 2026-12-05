import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { delayScaleSteps } from "./delayScale";
import { NO_DATA_FILL } from "./NoDataHatch";
import "./DelayScaleLegend.css";

/** The legend of the shared delay shading: every step, labelled with its
 *  minutes. `noData` adds the hatch a view gives a cell without
 *  observations; `children` adds any other mark the view draws. `title`
 *  names the minutes when they are not a mean delay (an excess over the
 *  timetable, say); the steps and their cuts never change. */
export function DelayScaleLegend({
  noData = false,
  title,
  children,
}: {
  noData?: boolean;
  title?: string;
  children?: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <div className="delay-scale-legend" data-testid="delay-scale-legend">
      <span className="delay-scale-legend__title">{title ?? t("delay_scale.title")}</span>
      {delayScaleSteps(t).map((step) => (
        <span key={step.color} className="delay-scale-legend__item">
          <i aria-hidden="true" style={{ background: step.color }} />
          {step.label}
        </span>
      ))}
      {noData && (
        <span className="delay-scale-legend__item">
          <i aria-hidden="true" data-testid="delay-scale-no-data" style={{ background: NO_DATA_FILL }} />
          {t("delay_scale.no_data")}
        </span>
      )}
      {children}
    </div>
  );
}
