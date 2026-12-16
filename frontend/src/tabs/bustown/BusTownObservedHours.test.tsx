import { describe, it, expect, afterEach } from "vitest";
import { screen } from "@testing-library/react";
import i18n from "../../i18n";
import { renderWithProviders } from "../../test/renderWithProviders";
import type { ReplayHour } from "../../api/types";
import { BusTownObservedHours } from "./BusTownObservedHours";

const HOURS: ReplayHour[] = [
  { hour: 5, departures: 120 },
  { hour: 7, departures: 2118 },
  { hour: 8, departures: 900 },
];

function renderHours(hours: ReplayHour[] = HOURS, agencyName?: string) {
  return renderWithProviders(<BusTownObservedHours hours={hours} dayLabel="Dec 7 (Mon)" agencyName={agencyName} />);
}

describe("BusTownObservedHours", () => {
  afterEach(async () => {
    await i18n.changeLanguage("en");
  });

  it("names the day and the busiest hour with its observations", () => {
    renderHours();
    expect(screen.getByRole("heading", { name: "Observations per hour on Dec 7 (Mon)" })).toBeInTheDocument();
    expect(screen.getByText("Most observations fall in the 7:00 hour (2,118).")).toBeInTheDocument();
  });

  it("draws one bar per hour from the first observed hour to the last, gaps included", () => {
    const { container } = renderHours();
    expect(screen.getByRole("img", { name: "Bar chart of observations per hour, 5:00 to 8:00" })).toBeInTheDocument();
    const bars = [...container.querySelectorAll<HTMLElement>(".bus-town-observed-bar")];
    expect(bars.map((b) => b.title)).toEqual([
      "5:00 hour: 120",
      "6:00 hour: 0",
      "7:00 hour: 2,118",
      "8:00 hour: 900",
    ]);
  });

  it("labels the gridlines and the peak, and ticks both ends of the day", () => {
    const { container } = renderHours();
    const grid = [...container.querySelectorAll(".bus-town-observed-grid i")].map((el) => el.textContent);
    expect(grid).toEqual(["0", "1,000", "2,000"]);
    expect(container.querySelector(".bus-town-observed-peak")?.textContent).toBe("2,118");
    const ticks = [...container.querySelectorAll(".bus-town-observed-ticks span")].map((el) => el.textContent);
    expect(ticks).toEqual(["5:00", "8:00"]);
  });

  it("labels only whole observations on a day too thin for fractional steps", () => {
    const { container } = renderHours([{ hour: 7, departures: 1 }]);
    const grid = [...container.querySelectorAll(".bus-town-observed-grid i")].map((el) => el.textContent);
    expect(grid).toEqual(["0", "1"]);
  });

  it("says what was counted, over which day and how much, with the agency", () => {
    renderHours(HOURS, "Aomori City Bus");
    expect(
      screen.getByText(
        "Aomori City Bus, the Dec 7 (Mon) service day. Observations from the hourly aggregate table, 3,138 in all. "
          + "Each observation is one trip's last predicted delay at one stop, so this counts stop visits, not buses.",
      ),
    ).toBeInTheDocument();
  });

  it("leaves the agency out of the scope sentence while its name is unknown", () => {
    renderHours();
    expect(
      screen.getByText(
        "The Dec 7 (Mon) service day. Observations from the hourly aggregate table, 3,138 in all. "
          + "Each observation is one trip's last predicted delay at one stop, so this counts stop visits, not buses.",
      ),
    ).toBeInTheDocument();
  });

  it("reads in Japanese with the hour as 時台", async () => {
    await i18n.changeLanguage("ja");
    renderHours(HOURS, "青森市バス");
    expect(screen.getByText("観測がいちばん多いのは7時台（2,118件）です。")).toBeInTheDocument();
    expect(
      screen.getByText(
        "青森市バス、Dec 7 (Mon)の運行日。時間別の集計表にある観測数で、合計3,138件です。"
          + "観測1件は、1便が1つの停留所で最後に予測された遅れです。便の数ではなく、停留所を通った回数です。",
      ),
    ).toBeInTheDocument();
  });

  it("renders nothing when no hour has an observation", () => {
    const { container } = renderHours([{ hour: 7, departures: 0 }]);
    expect(container).toBeEmptyDOMElement();
  });
});
