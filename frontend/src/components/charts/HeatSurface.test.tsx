import type { ReactNode } from "react";
import { screen, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, it, expect, vi } from "vitest";
import { renderWithProviders } from "../../test/renderWithProviders";
import { HeatSurface } from "./HeatSurface";
import { NO_DATA_FILL } from "./NoDataHatch";
import { TrendFocusProvider } from "./TrendFocusContext";
import { useTrendFocus } from "./trendFocus";
import type { ForecastOverviewGridCell } from "../../api/types";
import i18n from "../../i18n";

// The component's own function body counts its renders (see crossfilter.test.tsx
// for why a <Profiler> cannot stand in for this).
const { renders, countRenders } = vi.hoisted(() => {
  const renders = { surface: 0 };
  function countRenders<P>(render: (props: P) => ReactNode) {
    return (props: P) => {
      renders.surface += 1;
      return render(props);
    };
  }
  return { renders, countRenders };
});
vi.mock("./HeatSurface", async (importOriginal) => {
  const mod = await importOriginal<typeof import("./HeatSurface")>();
  return { ...mod, HeatSurface: countRenders(mod.HeatSurface) };
});

const hourly = [{ date: "2026-10-05", hour: 8, avg_min: 4, samples: 10 }, { date: "2026-10-11", hour: 20, avg_min: 1, samples: 10 }];
const grid: ForecastOverviewGridCell[] = [
  { dow: 1, band: "morning", expected_avg_min: 2, samples: 10, low_confidence: false, source: "baseline" },
];
const surface = () => <HeatSurface hourly={hourly} grid={grid} worst={null} rangeDays={14} />;
const mount = () => renderWithProviders(surface());
const cellAt = (dow: number, hour: number) => document.querySelector<HTMLElement>(`.heat-surface [data-dow="${dow}"][data-hour="${hour}"]`)!;

/** Publishes and clears another linked chart's focus, as DailyChart would on hover. */
function OtherChart() {
  const { setFocus } = useTrendFocus();
  return (
    <>
      <button type="button" onClick={() => setFocus({ source: "daily", date: "2026-10-06", dow: 2 })}>other</button>
      <button type="button" onClick={() => setFocus(null)}>clear</button>
    </>
  );
}

function providerSelectors(): string[] {
  const css = document.querySelector(".trend-focus > style")!.textContent ?? "";
  return css.split("}").map((r) => r.split("{")[0].trim()).filter(Boolean);
}

afterEach(() => vi.restoreAllMocks());

describe("HeatSurface", () => {
  it("renders a 7 × 24 grid in weekday rows with the generated dim rules", () => {
    mount();
    expect(screen.getAllByRole("gridcell")).toHaveLength(168);
    expect(screen.getAllByRole("row")).toHaveLength(7);
    expect(document.querySelector(".heat-surface-card style")!.textContent).toContain('.heat-surface[data-focus-hour="0"][data-focus-dow="1"]');
  });
  it("keeps exactly one cell in the tab order, so the grid is one tab stop", () => {
    mount();
    const tabbable = screen.getAllByRole("gridcell").filter((c) => c.getAttribute("tabindex") === "0");
    expect(tabbable).toEqual([cellAt(1, 0)]);
    expect(screen.getAllByRole("gridcell").every((c) => c.hasAttribute("tabindex"))).toBe(true);
  });
  it("paints the observed profile by default and rings a moderate cell", () => {
    mount();
    expect(cellAt(1, 8).style.getPropertyValue("--c")).toBe("var(--d3)");
    expect(cellAt(1, 8).style.getPropertyValue("--heat-ring")).toBe("1px");
    expect(cellAt(1, 9).style.getPropertyValue("--c")).toBe(NO_DATA_FILL);
    expect(cellAt(1, 9).style.getPropertyValue("--heat-ring")).toBe("0px");
    expect(screen.getByRole("button", { name: "By hour" }).getAttribute("aria-pressed")).toBe("true");
  });
  it("switching the profile recolours cells in place -- same nodes, new --c", async () => {
    mount();
    const before = cellAt(1, 8);
    await userEvent.click(screen.getByRole("button", { name: "By band" }));
    const after = cellAt(1, 8);
    expect(after).toBe(before);
    expect(after.style.getPropertyValue("--c")).toBe("var(--d1)");
    expect(after.style.getPropertyValue("--heat-ring")).toBe("0px");
    expect(cellAt(7, 20).style.getPropertyValue("--c")).toBe(NO_DATA_FILL);
    expect(screen.getByRole("button", { name: "By band" }).getAttribute("aria-pressed")).toBe("true");
  });
  it("hover writes the focus attributes on the grid and the readout text without re-rendering", () => {
    mount();
    const gridEl = screen.getByRole("grid");
    const before = renders.surface;
    fireEvent.mouseOver(cellAt(1, 8));
    expect(gridEl.getAttribute("data-focus-dow")).toBe("1");
    expect(gridEl.getAttribute("data-focus-hour")).toBe("8");
    expect(screen.getByTestId("heat-surface-readout").textContent).toContain("Mon 8:00");
    expect(screen.getByTestId("heat-surface-readout").textContent).toContain("4.0 min");
    fireEvent.mouseOver(cellAt(1, 9));
    expect(screen.getByTestId("heat-surface-readout").textContent).toContain("no data");
    fireEvent.mouseLeave(gridEl);
    expect(gridEl.hasAttribute("data-focus-dow")).toBe(false);
    expect(gridEl.hasAttribute("data-focus-hour")).toBe(false);
    expect(renders.surface - before).toBe(0);
  });
  it("arrow keys move focus across the grid, the tab stop follows, and focus publishes like hover", async () => {
    mount();
    cellAt(1, 8).focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(document.activeElement).toBe(cellAt(1, 9));
    await userEvent.keyboard("{ArrowDown}");
    expect(document.activeElement).toBe(cellAt(2, 9));
    expect(screen.getByRole("grid").getAttribute("data-focus-dow")).toBe("2");
    expect(screen.getByRole("grid").getAttribute("data-focus-hour")).toBe("9");
    await userEvent.keyboard("{End}");
    expect(document.activeElement).toBe(cellAt(2, 23));
    await userEvent.keyboard("{ArrowRight}{ArrowUp}{ArrowUp}");
    expect(document.activeElement).toBe(cellAt(1, 23));
    await userEvent.keyboard("{Home}");
    expect(document.activeElement).toBe(cellAt(1, 0));
    expect(screen.getAllByRole("gridcell").filter((c) => c.getAttribute("tabindex") === "0")).toEqual([cellAt(1, 0)]);
    await userEvent.keyboard("{ArrowLeft}{ArrowDown}{ArrowDown}{ArrowDown}{ArrowDown}{ArrowDown}{ArrowDown}{ArrowDown}");
    expect(document.activeElement).toBe(cellAt(7, 0));
    expect(screen.getAllByRole("gridcell").filter((c) => c.getAttribute("tabindex") === "0")).toEqual([cellAt(7, 0)]);
  });
  it("a profile switch re-renders the cells but leaves the moved tab stop where focus put it", async () => {
    mount();
    cellAt(4, 12).focus();
    await userEvent.click(screen.getByRole("button", { name: "By band" }));
    expect(screen.getAllByRole("gridcell").filter((c) => c.getAttribute("tabindex") === "0")).toEqual([cellAt(4, 12)]);
  });
  it("says so when neither profile holds data", () => {
    renderWithProviders(<HeatSurface hourly={[]} grid={[]} worst={null} rangeDays={14} />);
    expect(screen.queryByRole("grid")).toBeNull();
    expect(screen.getByText("No data for this period.")).toBeTruthy();
  });
  it("draws a weekday-hour pooled from few observations faint", () => {
    renderWithProviders(
      <HeatSurface hourly={[...hourly, { date: "2026-10-06", hour: 8, avg_min: 1, samples: 40 }]} grid={grid} worst={null} rangeDays={14} />,
    );
    expect(cellAt(1, 8).style.getPropertyValue("--mark-opacity")).toBe("0.75");
    expect(cellAt(2, 8).style.getPropertyValue("--mark-opacity")).toBe("");
  });
  it("leaves a modified arrow key to the browser, which uses it for history", () => {
    mount();
    cellAt(1, 8).focus();
    expect(fireEvent.keyDown(cellAt(1, 8), { key: "ArrowLeft", altKey: true })).toBe(true);
    expect(fireEvent.keyDown(cellAt(1, 8), { key: "ArrowLeft", metaKey: true })).toBe(true);
    expect(document.activeElement).toBe(cellAt(1, 8));
  });
  it("hands focus that lands on the grid itself to the cell holding the tab stop", () => {
    mount();
    cellAt(3, 5).focus();
    screen.getByRole("grid").focus();
    expect(document.activeElement).toBe(cellAt(3, 5));
  });
  it("names the single latest hour first, then the band it pools into with that band's hours", () => {
    const busy = [
      { date: "2026-10-09", hour: 18, avg_min: 8.5, samples: 400 },
      { date: "2026-10-09", hour: 17, avg_min: 5.0, samples: 400 },
      { date: "2026-10-05", hour: 8, avg_min: 3.0, samples: 400 },
    ];
    renderWithProviders(
      <HeatSurface hourly={busy} grid={grid} worst={{ dow: 5, band: "evening", expected_avg_min: 6.2, samples: 1200, source: "baseline" }} rangeDays={30} />,
    );
    const headline = screen.getByTestId("heat-surface-worst");
    expect(headline).toHaveTextContent("Over the past 30 days, the latest hour was Fri 18:00 (avg 8.5 min late).");
    expect(headline).toHaveTextContent("By time band, Fri Evening 17–20h ran latest (avg 6.2 min late).");
  });
  it("names the band alone when no single hour has enough observations to name", () => {
    renderWithProviders(<HeatSurface hourly={hourly} grid={grid} worst={{ dow: 1, band: "morning", expected_avg_min: 2, samples: 40, source: "baseline" }} rangeDays={14} />);
    expect(screen.getByTestId("heat-surface-worst")).toHaveTextContent("Over the past 14 days, by time band, Mon Morning 5–9h ran latest (avg 2.0 min late).");
  });
  it("names the hour in Japanese as 金曜18時台 and the band with its hours", async () => {
    const busy = [{ date: "2026-10-09", hour: 18, avg_min: 8.5, samples: 400 }];
    await i18n.changeLanguage("ja");
    try {
      renderWithProviders(
        <HeatSurface hourly={busy} grid={grid} worst={{ dow: 5, band: "evening", expected_avg_min: 6.2, samples: 1200, source: "baseline" }} rangeDays={30} />,
      );
      const headline = screen.getByTestId("heat-surface-worst");
      expect(headline).toHaveTextContent("過去30日間で最も遅れたのは金曜18時台（平均8.5分の遅れ）。"); // i18n-ignore: asserting the ja copy
      expect(headline).toHaveTextContent("時間帯でまとめると金曜の夕 17〜20時（平均6.2分の遅れ）。"); // i18n-ignore: asserting the ja copy
    } finally {
      await i18n.changeLanguage("en");
    }
  });
});

describe("HeatSurface in the linked trend view", () => {
  it("publishes its weekday to the provider without re-rendering itself", () => {
    renderWithProviders(<TrendFocusProvider>{surface()}</TrendFocusProvider>);
    const wrapper = document.querySelector<HTMLElement>(".trend-focus")!;
    const before = renders.surface;
    fireEvent.mouseOver(cellAt(3, 17));
    expect(wrapper.dataset.focusSource).toBe("dow");
    expect(wrapper.dataset.focusDow).toBe("3");
    // The linked charts narrow by weekday; no rule reads an hour from here.
    expect(wrapper.dataset.focusHour).toBeUndefined();
    fireEvent.mouseOver(cellAt(3, 18));
    fireEvent.mouseLeave(screen.getByRole("grid"));
    expect(wrapper.dataset.focusSource).toBeUndefined();
    expect(renders.surface - before).toBe(0);
  });
  it("publishes a cell again after another chart cleared the focus", async () => {
    renderWithProviders(
      <TrendFocusProvider>
        <OtherChart />
        {surface()}
      </TrendFocusProvider>,
    );
    const wrapper = document.querySelector<HTMLElement>(".trend-focus")!;
    fireEvent.mouseOver(cellAt(1, 8));
    await userEvent.click(screen.getByRole("button", { name: "clear" }));
    expect(wrapper.dataset.focusDow).toBeUndefined();
    fireEvent.mouseOver(cellAt(1, 8));
    expect(wrapper.dataset.focusDow).toBe("1");
  });
  it("lets a clicked cell go when the pointer leaves: a click is not keyboard focus", async () => {
    renderWithProviders(<TrendFocusProvider>{surface()}</TrendFocusProvider>);
    const wrapper = document.querySelector<HTMLElement>(".trend-focus")!;
    await userEvent.click(cellAt(2, 9));
    fireEvent.mouseLeave(screen.getByRole("grid"));
    expect(screen.getByRole("grid").hasAttribute("data-focus-dow")).toBe(false);
    expect(wrapper.dataset.focusDow).toBeUndefined();
  });
  it("keeps the hovered cell when keyboard focus leaves the grid", () => {
    renderWithProviders(
      <TrendFocusProvider>
        <OtherChart />
        {surface()}
      </TrendFocusProvider>,
    );
    cellAt(1, 1).focus();
    fireEvent.mouseOver(cellAt(3, 4));
    screen.getByRole("button", { name: "other" }).focus();
    expect(screen.getByRole("grid").getAttribute("data-focus-dow")).toBe("3");
  });
  it("re-reads the hovered cell after a profile switch", async () => {
    mount();
    fireEvent.mouseOver(cellAt(1, 8));
    expect(screen.getByTestId("heat-surface-readout").textContent).toContain("4.0 min");
    screen.getByRole("button", { name: "By band" }).focus();
    await userEvent.keyboard(" ");
    fireEvent.mouseOver(cellAt(1, 8));
    expect(screen.getByTestId("heat-surface-readout").textContent).toContain("2.0 min");
  });
  it("falls back to the keyboard-focused cell when the pointer leaves", () => {
    renderWithProviders(<TrendFocusProvider>{surface()}</TrendFocusProvider>);
    const wrapper = document.querySelector<HTMLElement>(".trend-focus")!;
    cellAt(2, 9).focus();
    fireEvent.mouseOver(cellAt(5, 4));
    fireEvent.mouseLeave(screen.getByRole("grid"));
    expect(screen.getByRole("grid").getAttribute("data-focus-dow")).toBe("2");
    expect(wrapper.dataset.focusDow).toBe("2");
  });
  it("recedes the weekdays another chart's focus disagrees with, and never dims from its own", async () => {
    renderWithProviders(
      <TrendFocusProvider>
        <OtherChart />
        {surface()}
      </TrendFocusProvider>,
    );
    expect(cellAt(1, 8).classList).toContain("focus-dim-opacity");
    await userEvent.click(screen.getByRole("button", { name: "other" }));
    const dimmed = (el: Element) => providerSelectors().some((sel) => el.matches(sel));
    expect(dimmed(cellAt(2, 8))).toBe(false);
    expect(dimmed(cellAt(1, 8))).toBe(true);
    expect(dimmed(cellAt(7, 23))).toBe(true);
    fireEvent.mouseOver(cellAt(1, 8));
    expect(dimmed(cellAt(2, 8))).toBe(false);
    expect(dimmed(cellAt(1, 9))).toBe(false);
  });
});

describe("HeatSurface past midnight", () => {
  it("adds a column after 23 for a departure past midnight on its service day's clock, and keys End to it", () => {
    renderWithProviders(
      <HeatSurface hourly={[...hourly, { date: "2026-10-05", hour: 24, avg_min: 3, samples: 10 }]} grid={grid} worst={null} rangeDays={14} />,
    );
    const surfaceGrid = document.querySelector<HTMLElement>(".heat-surface")!;
    expect(surfaceGrid.style.getPropertyValue("--heat-hours")).toBe("25");
    expect(document.querySelectorAll(".heat-surface__hl")).toHaveLength(25);
    expect(cellAt(1, 24).style.getPropertyValue("--c")).not.toBe(NO_DATA_FILL);
    cellAt(1, 0).focus();
    fireEvent.keyDown(cellAt(1, 0), { key: "End" });
    expect(document.activeElement).toBe(cellAt(1, 24));
  });
});
