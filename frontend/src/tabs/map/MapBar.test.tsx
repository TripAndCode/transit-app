import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MapBar } from "./MapBar";

const t = ((key: string, opts?: Record<string, unknown>) => {
  if (key === "operations.map.disclosure") return `${opts?.located} of ${opts?.total} trips · last reported stop`;
  if (key === "operations.map.on_time_window") return `On time: ${opts?.late}, ${opts?.early}`;
  if (key === "scope.tolerance_min") return `within ${opts?.n} min`;
  if (key === "scope.early_min") return `early by up to ${opts?.n} min`;
  if (key === "scope.early_any") return "any early departure on time";
  return key;
}) as unknown as Parameters<typeof MapBar>[0]["t"];

const STANDARD = { early_sec: 60, late_sec: 300 };

function renderBar(props: Partial<Parameters<typeof MapBar>[0]> = {}) {
  return render(
    <MapBar located={12} total={14} noTrips={false} onTimeWindow={STANDARD} t={t} {...props}>
      <button type="button">Play the day</button>
    </MapBar>,
  );
}

describe("MapBar", () => {
  it("reads the markers by the delay scale they are painted with, beside the trail and cluster marks", () => {
    renderBar();
    const legend = screen.getByTestId("delay-scale-legend");
    expect(legend).toHaveTextContent("operations.map.legend_title");
    expect(legend).toHaveTextContent("operations.map.legend_trail");
    expect(legend).toHaveTextContent("operations.map.legend_cluster");
  });

  it("names the on-time window apart from the delay scale, whose steps are not its edges", () => {
    renderBar();
    const onTimeLine = screen.getByText("On time: within 5 min, early by up to 1 min");
    expect(within(screen.getByTestId("delay-scale-legend")).queryByText(onTimeLine.textContent!)).toBeNull();
  });

  it("names a window that takes every early departure", () => {
    renderBar({ onTimeWindow: { early_sec: null, late_sec: 60 } });
    expect(screen.getByText("On time: within 1 min, any early departure on time")).toBeTruthy();
  });

  it("says what the markers are while trips are reporting", () => {
    renderBar();
    expect(screen.getByText(/12 of 14 trips/)).toBeTruthy();
  });

  it("puts one sentence about the map in place of the legend while it has no trip to draw", () => {
    renderBar({ located: 0, total: 0, noTrips: true });
    expect(screen.queryByTestId("delay-scale-legend")).toBeNull();
    expect(screen.queryByText(/0 of 0 trips/)).toBeNull();
    expect(screen.getByText("operations.map.no_trips_line")).toBeTruthy();
    expect(screen.queryByText(/On time:/)).toBeNull();
  });

  it("keeps its actions whatever the map shows", () => {
    renderBar({ located: 0, total: 0, noTrips: true });
    expect(screen.getByRole("button", { name: "Play the day" })).toBeTruthy();
  });

  it("is one labelled group below the map, not a box over it", () => {
    renderBar();
    expect(screen.getByRole("group", { name: "operations.map.legend_label" })).toBeTruthy();
  });
});
