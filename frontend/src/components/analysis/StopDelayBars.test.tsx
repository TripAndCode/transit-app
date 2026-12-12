import { describe, expect, it, vi } from "vitest";
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../test/renderWithProviders";
import type { RouteShapeStop } from "../../api/types";
import { StopDelayBars, StopSamplesNote } from "./RouteStopDelay";

function stop(seq: number, avg_min: number | null, samples: number): RouteShapeStop {
  return { stop_sequence: seq, stop_name: `Stop ${seq}`, stop_id: `S${seq}`, lon: 0, lat: 0, avg_min, samples };
}

const thirtySix = Array.from({ length: 36 }, (_, i) => stop(i + 1, i === 35 ? null : (i % 7) * 0.8, 8 + (i % 7)));

function renderBars(props: Partial<Parameters<typeof StopDelayBars>[0]> = {}) {
  const onSelect = vi.fn();
  renderWithProviders(
    <StopDelayBars stops={thirtySix} previous={[]} compare={false} selected={3} onSelect={onSelect} from="2026-11-01" to="2026-11-30" {...props} />,
  );
  return onSelect;
}

function rowOf(name: string) {
  return screen.getByRole("button", { name }).closest("tr")!;
}

describe("StopDelayBars", () => {
  it("names every stop, in route order, one row each", () => {
    renderBars();
    const body = screen.getAllByRole("rowgroup")[1];
    expect(within(body).getAllByRole("row")).toHaveLength(36);
    for (const s of thirtySix) expect(screen.getByRole("button", { name: s.stop_name })).toBeInTheDocument();
    expect(within(rowOf("Stop 36")).getAllByRole("cell")[0]).toHaveTextContent("36");
  });

  it("marks the selected stop and picks another on click", async () => {
    const onSelect = renderBars();
    expect(screen.getByRole("button", { name: "Stop 3" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Stop 4" })).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(screen.getByRole("button", { name: "Stop 9" }));
    expect(onSelect).toHaveBeenCalledWith(9);
  });

  it("says why a stop has no bar, and counts its observations", () => {
    renderBars({ stops: [stop(1, 2, 10), stop(2, null, 0), stop(3, null, 0)] });
    expect(rowOf("Stop 2")).toHaveTextContent("No observation");
    expect(rowOf("Stop 2")).toHaveTextContent("—");
    expect(within(rowOf("Stop 2")).getAllByRole("cell").at(-1)).toHaveTextContent("0");
    expect(rowOf("Stop 3")).toHaveTextContent("Last stop (no departures)");
  });

  it("draws each bar on one shared scale with ticks every five minutes", () => {
    const { container } = renderWithProviders(
      <StopDelayBars stops={[stop(1, 5, 10), stop(2, 2.5, 10)]} previous={[]} compare={false} selected={1} onSelect={() => undefined} from="2026-11-01" to="2026-11-30" />,
    );
    expect(screen.getByRole("columnheader", { name: /0 min.*5 min.*10 min/ })).toBeInTheDocument();
    const fills = container.querySelectorAll<HTMLElement>(".stop-bars__fill");
    expect(fills[0].style.width).toBe("50%");
    expect(fills[1].style.width).toBe("25%");
    expect(container.querySelector<HTMLElement>(".stop-bars__ref")!.style.left).toBe("50%");
  });

  it("gives an early-running stop no bar but keeps its signed mean", () => {
    const { container } = renderWithProviders(
      <StopDelayBars stops={[stop(1, -0.4, 10), stop(2, 3, 10)]} previous={[]} compare={false} selected={1} onSelect={() => undefined} from="2026-11-01" to="2026-11-30" />,
    );
    expect(container.querySelector<HTMLElement>(".stop-bars__fill")!.style.width).toBe("0%");
    expect(rowOf("Stop 1")).toHaveTextContent("-0.4");
  });

  it("adds the previous period as a column of numbers when comparing", () => {
    renderBars({ stops: [stop(1, 2, 10), stop(2, 3, 10)], previous: [stop(1, 1.5, 10)], compare: true });
    expect(screen.getByRole("columnheader", { name: "Previous 30 days" })).toBeInTheDocument();
    expect(rowOf("Stop 1")).toHaveTextContent("1.5");
    expect(within(rowOf("Stop 2")).getAllByRole("cell").at(-2)).toHaveTextContent("—");
  });

  it("leaves the previous period out when not comparing", () => {
    renderBars();
    expect(screen.queryByRole("columnheader", { name: /Previous/ })).toBeNull();
  });
});

describe("StopSamplesNote", () => {
  function note(samples: number[]) {
    renderWithProviders(<StopSamplesNote stops={samples.map((n, i) => stop(i + 1, n ? 1 : null, n))} />);
  }

  it("says every stop rests on too few observations", () => {
    note([0, 8, 14, 9]);
    expect(screen.getByText("Each stop rests on 8–14 observations, too few to read one stop alone; read the run of stops as a whole.")).toBeInTheDocument();
  });

  it("names the floor when only some stops fall under it", () => {
    note([50, 300]);
    expect(screen.getByText("Each stop rests on 50–300 observations. Read a stop with fewer than 100 within the run of stops as a whole.")).toBeInTheDocument();
  });

  it("states the range plainly when every stop clears the floor", () => {
    note([120, 300]);
    expect(screen.getByText("Each stop rests on 120–300 observations.")).toBeInTheDocument();
  });

  it("gives one number when every observed stop has the same count", () => {
    note([0, 12]);
    expect(screen.getByText(/^Each stop rests on 12 observations, too few/)).toBeInTheDocument();
  });

  it("says nothing when no stop was observed", () => {
    const { container } = renderWithProviders(<StopSamplesNote stops={[stop(1, null, 0)]} />);
    expect(container).toBeEmptyDOMElement();
  });
});
