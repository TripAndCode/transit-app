import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import i18n from "../../i18n";
import { DelayScaleLegend } from "./DelayScaleLegend";
import { delayScaleSteps } from "./delayScale";
import { NO_DATA_FILL } from "./NoDataHatch";
import { DELAY_RAMP_STEPS } from "../../styles/tokens";

describe("delayScaleSteps", () => {
  it("labels every step of the shared ramp with the minutes it colours", () => {
    expect(delayScaleSteps(i18n.getFixedT("en")).map((s) => s.label)).toEqual([
      "under 1.5 min",
      "1.5–2.5 min",
      "2.5–3.5 min",
      "3.5–5 min",
      "5 min or more",
    ]);
    expect(delayScaleSteps(i18n.getFixedT("ja")).map((s) => s.label)).toEqual([
      "1.5分未満", // i18n-ignore: asserting the ja copy
      "1.5〜2.5分", // i18n-ignore: asserting the ja copy
      "2.5〜3.5分", // i18n-ignore: asserting the ja copy
      "3.5〜5分", // i18n-ignore: asserting the ja copy
      "5分以上", // i18n-ignore: asserting the ja copy
    ]);
    expect(delayScaleSteps(i18n.getFixedT("en")).map((s) => s.color)).toEqual(DELAY_RAMP_STEPS.map((s) => s.color));
  });
});

describe("DelayScaleLegend", () => {
  it("adds the no-data hatch only when the view draws one", () => {
    const { rerender } = render(<DelayScaleLegend />);
    expect(screen.queryByText("No data")).toBeNull();
    expect(screen.queryByTestId("delay-scale-no-data")).toBeNull();
    rerender(<DelayScaleLegend noData />);
    expect(screen.getByText("No data")).toBeInTheDocument();
    expect(screen.getByTestId("delay-scale-no-data").style.background).toBe(NO_DATA_FILL);
  });

  it("draws the hatch as thin 45-degree lines in the subtle border colour on the surface", () => {
    expect(NO_DATA_FILL).toMatch(/^repeating-linear-gradient\(45deg, var\(--border-subtle\) 0 1px, var\(--bg-surface\) 1px 4px\)$/);
  });

  it("names the minutes a view measures, keeping every step and label", () => {
    render(<DelayScaleLegend title="Over the timetable" />);
    const legend = screen.getByTestId("delay-scale-legend");
    expect(legend).toHaveTextContent("Over the timetable");
    expect(legend).not.toHaveTextContent("Mean delay");
    expect(legend).toHaveTextContent("under 1.5 min");
    expect(legend).toHaveTextContent("5 min or more");
  });
});
