import { describe, it, expect, vi, afterEach } from "vitest";
import { screen, fireEvent, act } from "@testing-library/react";
import { MemoryRouter, useSearchParams } from "react-router-dom";
import i18n from "../../i18n";
import { renderWithProviders } from "../../test/renderWithProviders";
import { DailyChart } from "./DailyChart";
import { DELAY_THRESHOLDS } from "../../styles/tokens";
import { formatMinutes, formatShortDate } from "../../utils/format";
import ja from "../../i18n/locales/ja.json";
import en from "../../i18n/locales/en.json";
import type { Annotation, AnnotationsResponse, TrendDay } from "../../api/types";
import { resetHiddenKindsForTests } from "./chartAnnotations";

function mark(overrides: Partial<Annotation> & Pick<Annotation, "kind" | "start_date">): Annotation {
  return {
    end_date: overrides.start_date,
    scope: "agency",
    scope_id: null,
    title: null,
    body: null,
    value: null,
    id: null,
    cause: null,
    effect: null,
    ...overrides,
  };
}

function marks(...annotations: Annotation[]): AnnotationsResponse {
  return {
    annotations,
    from_date: "2026-05-01",
    to_date: "2026-05-31",
    thresholds: { heavy_rain_mm: 20, feed_gap_share: 0.5 },
    weather_attribution: null,
    failed_kinds: [],
  };
}

function day(overrides: Partial<TrendDay> & { date: string }): TrendDay {
  return {
    avg_min: 2.0,
    samples: 100,
    top_offenders: [],
    ...overrides,
  };
}

/** Renders the current query string so a test can assert what the brush wrote
 *  into the shared range context. */
function RangeProbe() {
  const [params] = useSearchParams();
  return <output data-testid="range">{`${params.get("from") ?? ""}..${params.get("to") ?? ""}`}</output>;
}

function renderChart(ui: React.ReactElement) {
  return renderWithProviders(
    <MemoryRouter>
      {ui}
      <RangeProbe />
    </MemoryRouter>,
  );
}

const WEEK_DAYS = ["2026-05-18", "2026-05-19", "2026-05-20", "2026-05-21", "2026-05-22"];

/** The schedule-change rule's label, which the kind's toggle shares a name with. */
function ruleLabels(container: HTMLElement) {
  return Array.from(container.querySelectorAll("[data-testid='vertical-marker'][data-variant='context'] text")).map((n) => n.textContent);
}

function dayRects(container: HTMLElement) {
  return Array.from(container.querySelectorAll("[data-testid='daily-day']"));
}

describe("DailyChart", () => {
  it("renders the empty state with no days", () => {
    renderChart(<DailyChart days={[]} />);
    expect(screen.getByText(i18n.t("reports.daily.empty"))).toBeInTheDocument();
  });

  it("does not show the smoothed-average legend when no day has a smoothed value", () => {
    renderChart(
      <DailyChart days={[day({ date: "2026-05-18", avg_min_smoothed: null }), day({ date: "2026-05-19" })]} />,
    );
    expect(screen.queryByText(i18n.t("reports.daily.smoothed_label"))).not.toBeInTheDocument();
  });

  it("shows the smoothed-average legend when at least one day has a smoothed value", () => {
    renderChart(
      <DailyChart
        days={[
          day({ date: "2026-05-18", avg_min: 1.0, avg_min_smoothed: 1.0 }),
          day({ date: "2026-05-19", avg_min: 3.0, avg_min_smoothed: 2.0 }),
        ]}
      />,
    );
    expect(screen.getByText(i18n.t("reports.daily.smoothed_label"))).toBeInTheDocument();
  });

  it("marks a schedule-revision boundary date that appears in days", () => {
    const { container } = renderChart(
      <DailyChart
        days={[day({ date: "2026-05-18" }), day({ date: "2026-05-19" }), day({ date: "2026-05-20" })]}
        annotations={marks(mark({ kind: "timetable_version", start_date: "2026-05-19", title: "gtfs_static_20260519" }))}
      />,
    );
    expect(ruleLabels(container)).toEqual([i18n.t("reports.daily.revision_boundary_label")]);
  });

  it("skips a boundary date absent from days without crashing", () => {
    const { container } = renderChart(
      <DailyChart
        days={[day({ date: "2026-05-18" }), day({ date: "2026-05-19" })]}
        annotations={marks(mark({ kind: "timetable_version", start_date: "2099-01-01" }))}
      />,
    );
    expect(ruleLabels(container)).toEqual([]);
  });

  it("draws the line in via ChartEnter's useDrawOn", () => {
    // jsdom implements no SVG geometry interfaces -- every SVG element it
    // creates is a plain SVGElement, so the mock goes on that prototype.
    (SVGElement.prototype as unknown as { getTotalLength: () => number }).getTotalLength = () => 842;
    const { container } = renderChart(
      <DailyChart days={[day({ date: "2026-05-18" }), day({ date: "2026-05-19" })]} />,
    );
    const polylines = container.querySelectorAll("polyline");
    const line = polylines[polylines.length - 1]; // the raw-average line, always last
    expect(line.classList.contains("chart-draw-on")).toBe(true);
    expect(Number(line.style.getPropertyValue("--len"))).toBe(842);
    delete (SVGElement.prototype as unknown as { getTotalLength?: () => number }).getTotalLength;
  });
});

describe("DailyChart tooltip", () => {
  it("formats the tooltip's date and minutes for the locale", () => {
    const { container } = renderChart(<DailyChart days={[day({ date: "2026-05-18", avg_min: 2.5, samples: 1234 })]} />);
    fireEvent.mouseEnter(dayRects(container)[0]);
    expect(screen.getByText(/May 18, 2026/)).toBeInTheDocument();
    expect(screen.getByText(/2\.5 min/)).toBeInTheDocument();
    expect(screen.getByText(/1,234/)).toBeInTheDocument();
    expect(screen.queryByText(/2026-05-18/)).toBeNull();
  });

  it("writes the smoothed average and the worst routes with the shared minutes unit", () => {
    const { container } = renderChart(
      <DailyChart
        days={[
          day({
            date: "2026-05-18",
            avg_min: 2.5,
            avg_min_smoothed: 1.25,
            top_offenders: [{ route_code: "R1", avg_min: 4.75, samples: 10 }],
          }),
        ]}
      />,
    );
    fireEvent.mouseEnter(dayRects(container)[0]);
    expect(screen.getByText("7-day avg 1.3 min")).toBeInTheDocument();
    expect(screen.getByText(/Route R1 \(4\.8 min\)/)).toBeInTheDocument();
  });

  it("names a worst route by the caller's route label rather than its route_id", () => {
    const { container } = renderChart(
      <DailyChart
        days={[day({ date: "2026-05-18", top_offenders: [{ route_code: "1471981638", avg_min: 4.75, samples: 10 }] })]}
        routeName={(code) => (code === "1471981638" ? "70-3 あさひが丘線" : code)}
      />,
    );
    fireEvent.mouseEnter(dayRects(container)[0]);
    expect(screen.getByText(/70-3 あさひが丘線 \(4\.8 min\)/)).toBeInTheDocument();
  });

  it("joins the worst routes with the locale's list separator", async () => {
    await i18n.changeLanguage("ja");
    try {
      const { container } = renderChart(
        <DailyChart
          days={[
            day({
              date: "2026-05-18",
              top_offenders: [
                { route_code: "R1", avg_min: 4.75, samples: 10 },
                { route_code: "R2", avg_min: 3.5, samples: 10 },
              ],
            }),
          ]}
          routeName={(code) => code}
        />,
      );
      fireEvent.mouseEnter(dayRects(container)[0]);
      expect(screen.getByText(/R1.+・R2/)).toBeInTheDocument();
    } finally {
      await i18n.changeLanguage("en");
    }
  });
});

describe("DailyChart bars outside the stylesheet", () => {
  it("keeps the bars' resting opacity as an attribute, for an exported SVG", () => {
    renderChart(<DailyChart days={[day({ date: "2026-05-18", avg_min: 2.5, samples: 40 })]} />);
    expect(screen.getByTestId("daily-bar").getAttribute("opacity")).toBe("0.7");
  });
});

describe("DailyChart axis", () => {
  it("labels its gridlines with round values", () => {
    const { container } = renderChart(
      <DailyChart days={[2.4, 2.79, 1.9].map((avg_min, i) => day({ date: WEEK_DAYS[i], avg_min }))} />,
    );
    const labels = Array.from(container.querySelectorAll("[data-testid='daily-grid-label']")).map((n) => n.textContent);
    expect(labels).toEqual([1, 2, 3].map((min) => formatMinutes(min)));
  });
});

describe("DailyChart annotations", () => {
  it("bands the severe region when the plotted maximum reaches it", () => {
    const { container } = renderChart(
      <DailyChart
        days={[day({ date: "2026-05-18", avg_min: 1 }), day({ date: "2026-05-19", avg_min: DELAY_THRESHOLDS.severe + 3 })]}
      />,
    );
    expect(container.querySelector("[data-testid='threshold-band']")).not.toBeNull();
    expect(screen.getByText(i18n.t("reports.daily.severe_band_label", { min: DELAY_THRESHOLDS.severe }))).toBeInTheDocument();
  });

  it("omits the severe band entirely when no day comes close to it", () => {
    const { container } = renderChart(
      <DailyChart days={[day({ date: "2026-05-18", avg_min: 0.5 }), day({ date: "2026-05-19", avg_min: 1 })]} />,
    );
    expect(container.querySelector("[data-testid='threshold-band']")).toBeNull();
  });

  it("marks the worst day through the same VerticalMarker primitive as a revision boundary", () => {
    const { container } = renderChart(
      <DailyChart
        days={[day({ date: "2026-05-18", avg_min: 1 }), day({ date: "2026-05-19", avg_min: 9 }), day({ date: "2026-05-20", avg_min: 2 })]}
        annotations={marks(mark({ kind: "timetable_version", start_date: "2026-05-20" }))}
      />,
    );
    expect(container.querySelector("[data-variant='highlight']")).not.toBeNull();
    expect(container.querySelector("[data-variant='context']")).not.toBeNull();
    expect(screen.getByText(i18n.t("reports.daily.worst_day_label"))).toBeInTheDocument();
  });
});

describe("DailyChart bucket granularity", () => {
  const buckets = [day({ date: "2026-05-04", avg_min: 1 }), day({ date: "2026-05-11", avg_min: 9 }), day({ date: "2026-05-18", avg_min: 2 })];

  it("names weekly buckets as weeks in the chart name, worst marker and tooltip", async () => {
    await i18n.changeLanguage("en");
    const { container } = renderChart(<DailyChart days={buckets} granularity="week" brushable={false} />);
    expect(screen.getByRole("img", { name: "Weekly average delay chart" })).toBeInTheDocument();
    expect(screen.getByText("Worst week")).toBeInTheDocument();
    expect(screen.queryByText("Worst day")).toBeNull();
    fireEvent.mouseEnter(dayRects(container)[1]);
    expect(screen.getByText(/Week of May 11, 2026/)).toBeInTheDocument();
  });

  it("names monthly buckets as months", async () => {
    await i18n.changeLanguage("en");
    const { container } = renderChart(
      <DailyChart days={[day({ date: "2026-04-01", avg_min: 1 }), day({ date: "2026-05-01", avg_min: 9 })]} granularity="month" brushable={false} />,
    );
    expect(screen.getByRole("img", { name: "Monthly average delay chart" })).toBeInTheDocument();
    expect(screen.getByText("Worst month")).toBeInTheDocument();
    fireEvent.mouseEnter(dayRects(container)[1]);
    expect(screen.getByText(/Month of May 1, 2026/)).toBeInTheDocument();
  });

  it("reads a monthly bucket as the month starting on its date in Japanese", async () => {
    await i18n.changeLanguage("ja");
    try {
      const { container } = renderChart(
        <DailyChart days={[day({ date: "2026-04-01", avg_min: 1 }), day({ date: "2026-05-01", avg_min: 9 })]} granularity="month" brushable={false} />,
      );
      fireEvent.mouseEnter(dayRects(container)[1]);
      expect(screen.getByText(/2026年5月1日始まりの月/)).toBeInTheDocument();
      expect(screen.queryByText(/からの月/)).toBeNull();
    } finally {
      await i18n.changeLanguage("en");
    }
  });

  it("keeps the daily wording by default", async () => {
    await i18n.changeLanguage("en");
    renderChart(<DailyChart days={buckets} />);
    expect(screen.getByRole("img", { name: "Daily average delay chart" })).toBeInTheDocument();
    expect(screen.getByText("Worst day")).toBeInTheDocument();
  });
});

describe("DailyChart brush", () => {
  const days = WEEK_DAYS.map((date) => day({ date }));

  it("writes the dragged span into the range context on release", () => {
    const { container } = renderChart(<DailyChart days={days} />);
    const rects = dayRects(container);
    fireEvent.mouseDown(rects[1]);
    fireEvent.mouseEnter(rects[3]);
    fireEvent.mouseUp(screen.getByRole("slider"));
    expect(screen.getByTestId("range")).toHaveTextContent("2026-05-19..2026-05-21");
  });

  it("normalises a right-to-left drag", () => {
    const { container } = renderChart(<DailyChart days={days} />);
    const rects = dayRects(container);
    fireEvent.mouseDown(rects[4]);
    fireEvent.mouseEnter(rects[2]);
    fireEvent.mouseUp(screen.getByRole("slider"));
    expect(screen.getByTestId("range")).toHaveTextContent("2026-05-20..2026-05-22");
  });

  it("shades the days under an in-progress drag", () => {
    const { container } = renderChart(<DailyChart days={days} />);
    const rects = dayRects(container);
    fireEvent.mouseDown(rects[1]);
    fireEvent.mouseEnter(rects[3]);
    expect(container.querySelector("[data-testid='shaded-days']")).not.toBeNull();
  });

  it("leaves the range alone for a click with no drag", () => {
    const { container } = renderChart(<DailyChart days={days} />);
    const rects = dayRects(container);
    fireEvent.mouseDown(rects[2]);
    fireEvent.mouseUp(screen.getByRole("slider"));
    expect(screen.getByTestId("range")).toHaveTextContent("..");
    expect(container.querySelector("[data-testid='shaded-days']")).toBeNull();
  });

  it("offers a reset chip only once a brush has set the range", () => {
    const { container } = renderChart(<DailyChart days={days} />);
    const resetName = i18n.t("reports.daily.brush_reset");
    expect(screen.queryByRole("button", { name: resetName })).toBeNull();

    const rects = dayRects(container);
    fireEvent.mouseDown(rects[0]);
    fireEvent.mouseEnter(rects[2]);
    fireEvent.mouseUp(screen.getByRole("slider"));
    fireEvent.click(screen.getByRole("button", { name: resetName }));

    expect(screen.getByTestId("range")).toHaveTextContent("..");
    expect(screen.queryByRole("button", { name: resetName })).toBeNull();
  });

  it("extends the selection with Shift+ArrowRight and applies it on Enter", () => {
    renderChart(<DailyChart days={days} />);
    const surface = screen.getByRole("slider");
    fireEvent.keyDown(surface, { key: "ArrowRight" });
    fireEvent.keyDown(surface, { key: "ArrowRight", shiftKey: true });
    fireEvent.keyDown(surface, { key: "ArrowRight", shiftKey: true });
    fireEvent.keyDown(surface, { key: "Enter" });
    expect(screen.getByTestId("range")).toHaveTextContent("2026-05-19..2026-05-21");
  });

  it("exposes no brush at all for a non-brushable embed", () => {
    const { container } = renderChart(<DailyChart days={days} brushable={false} />);
    expect(screen.queryByRole("slider")).toBeNull();
    expect(screen.queryByText(i18n.t("reports.daily.brush_hint"))).toBeNull();
    fireEvent.mouseDown(dayRects(container)[0]);
    fireEvent.mouseEnter(dayRects(container)[2]);
    expect(container.querySelector("[data-testid='shaded-days']")).toBeNull();
  });

  // The same hazard the hover index is clamped for: a filter change can
  // shrink `days` while a selection is still open, and the endpoints are
  // indices into the array that just got shorter.
  it("drops a selection whose days no longer exist rather than indexing past the end", () => {
    const { container, rerender } = renderChart(<DailyChart days={days} />);
    const surface = screen.getByRole("slider");
    fireEvent.keyDown(surface, { key: "ArrowRight", shiftKey: true });
    fireEvent.keyDown(surface, { key: "ArrowRight", shiftKey: true });
    expect(container.querySelector("[data-testid='shaded-days']")).not.toBeNull();

    // Narrowing another filter refetches the same query with fewer days.
    expect(() =>
      rerender(
        <MemoryRouter>
          <DailyChart days={days.slice(0, 1)} />
          <RangeProbe />
        </MemoryRouter>,
      ),
    ).not.toThrow();
    expect(container.querySelector("[data-testid='shaded-days']")).toBeNull();
    expect(screen.getByRole("slider")).toHaveAttribute("aria-valuetext", WEEK_DAYS[0]);
  });

  // Dropping the selection at render time does not clear the state behind
  // it, so a drag abandoned while the data was short must not come back as a
  // range the user never drew once the data widens again.
  it("does not revive a dropped drag when the days come back", () => {
    const { container, rerender } = renderChart(<DailyChart days={days} />);
    fireEvent.mouseDown(dayRects(container)[0]);
    fireEvent.mouseEnter(dayRects(container)[3]);
    expect(container.querySelector("[data-testid='shaded-days']")).not.toBeNull();

    const short = (
      <MemoryRouter>
        <DailyChart days={days.slice(0, 2)} />
        <RangeProbe />
      </MemoryRouter>
    );
    rerender(short);
    expect(container.querySelector("[data-testid='shaded-days']")).toBeNull();

    // Hovering while the selection is dropped must not extend it, and the
    // widened data must not bring the abandoned anchor back.
    fireEvent.mouseEnter(dayRects(container)[1]);
    rerender(
      <MemoryRouter>
        <DailyChart days={days} />
        <RangeProbe />
      </MemoryRouter>,
    );
    expect(container.querySelector("[data-testid='shaded-days']") === null).toBe(true);
    expect(screen.getByTestId("range").textContent).toBe("..");
  });

  // The other way out of a dropped drag: the pointer leaves the chart, which
  // commits. That path must clear the state behind the dropped selection too,
  // or widening the data later resurrects it and commits a range unprompted.
  it("does not revive a dropped drag after the pointer leaves the chart", () => {
    const { container, rerender } = renderChart(<DailyChart days={days} />);
    fireEvent.mouseDown(dayRects(container)[0]);
    fireEvent.mouseEnter(dayRects(container)[3]);

    const widen = (d: typeof days) => (
      <MemoryRouter>
        <DailyChart days={d} />
        <RangeProbe />
      </MemoryRouter>
    );
    rerender(widen(days.slice(0, 2)));
    fireEvent.mouseLeave(screen.getByRole("slider"));
    rerender(widen(days));

    expect(container.querySelector("[data-testid='shaded-days']") === null).toBe(true);
    expect(screen.getByTestId("range").textContent).toBe("..");
  });

  it("drops an in-progress keyboard selection on Escape", () => {
    const { container } = renderChart(<DailyChart days={days} />);
    const surface = screen.getByRole("slider");
    fireEvent.keyDown(surface, { key: "ArrowRight", shiftKey: true });
    expect(container.querySelector("[data-testid='shaded-days']")).not.toBeNull();
    fireEvent.keyDown(surface, { key: "Escape" });
    expect(container.querySelector("[data-testid='shaded-days']")).toBeNull();
  });
});

/** Reports `width` as the chart container's laid-out width, the way a browser
 *  would: synchronously on mount and again through ResizeObserver on every
 *  resize. jsdom lays nothing out, so both are stubbed. */
function mockContainerWidth(width: number) {
  let callback: (entries: { contentRect: { width: number } }[]) => void = () => {};
  class Stub {
    constructor(cb: typeof callback) {
      callback = cb;
    }
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  vi.stubGlobal("ResizeObserver", Stub);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ width } as DOMRect);
  return {
    resize(next: number) {
      act(() => callback([{ contentRect: { width: next } }]));
    },
  };
}

/** Thirty consecutive days ending on `last`, the default trend window's shape. */
function month(last = "2026-10-23", overrides: (i: number) => Partial<TrendDay> = () => ({})): TrendDay[] {
  const end = new Date(`${last}T00:00:00Z`).getTime();
  return Array.from({ length: 30 }, (_, i) =>
    day({ date: new Date(end - (29 - i) * 86400000).toISOString().slice(0, 10), ...overrides(i) }),
  );
}

const num = (el: Element, attr: string) => Number(el.getAttribute(attr));

/** The plot's right edge: where the last day's hover band ends. */
function plotRight(container: HTMLElement) {
  const last = dayRects(container).at(-1)!;
  return num(last, "x") + num(last, "width");
}

describe("DailyChart sizing", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("draws at its container's width instead of a fixed 760px", () => {
    mockContainerWidth(358);
    const { container } = renderChart(<DailyChart days={month()} />);
    expect(screen.getByRole("img").getAttribute("width")).toBe("358");
    for (const dot of container.querySelectorAll("[data-testid='daily-dot']")) {
      expect(num(dot, "cx")).toBeLessThanOrEqual(358);
    }
  });

  it("redraws at the new width when its container resizes", () => {
    const box = mockContainerWidth(572);
    renderChart(<DailyChart days={month()} />);
    box.resize(358);
    expect(screen.getByRole("img").getAttribute("width")).toBe("358");
    box.resize(900);
    expect(screen.getByRole("img").getAttribute("width")).toBe("900");
  });

  it("labels the latest day and spaces the date labels so they never touch at phone width", () => {
    mockContainerWidth(358);
    const days = month();
    const { container } = renderChart(<DailyChart days={days} />);
    const labels = Array.from(container.querySelectorAll("[data-testid='daily-x-label']"));
    expect(labels.at(-1)!.textContent).toBe(formatShortDate(days[days.length - 1].date));
    const xs = labels.map((l) => num(l, "x"));
    for (let i = 1; i < xs.length; i++) expect(xs[i] - xs[i - 1]).toBeGreaterThanOrEqual(48);
    // Each label is centred on its day; half of a "10/23" label is about 20px.
    for (const x of xs) {
      expect(x - 22).toBeGreaterThanOrEqual(0);
      expect(x + 22).toBeLessThanOrEqual(358);
    }
  });

  it("keeps the 5-minute band's label inside the plot", () => {
    mockContainerWidth(358);
    const { container } = renderChart(<DailyChart days={month("2026-10-23", (i) => ({ avg_min: i === 4 ? 7 : 3 }))} />);
    const label = container.querySelector("[data-testid='threshold-band'] text")!;
    expect(label.getAttribute("text-anchor")).toBe("end");
    expect(num(label, "x")).toBeLessThanOrEqual(plotRight(container));
    // Its baseline leaves a 12px line of room below the top of the chart.
    expect(num(label, "y")).toBeGreaterThanOrEqual(12);
  });

  it("turns the worst-day label inward when the worst day is the latest one", () => {
    mockContainerWidth(358);
    const { container } = renderChart(<DailyChart days={month("2026-10-23", (i) => ({ avg_min: i === 29 ? 9 : 2 }))} />);
    const marker = container.querySelector("[data-testid='vertical-marker'][data-variant='highlight']")!;
    const rule = marker.querySelector("line")!;
    const text = marker.querySelector("text")!;
    expect(text.getAttribute("text-anchor")).toBe("end");
    expect(num(text, "x")).toBeLessThan(num(rule, "x1"));
  });

  it("keeps the worst-day label to the right of its rule in the left half of the plot", () => {
    mockContainerWidth(358);
    const { container } = renderChart(<DailyChart days={month("2026-10-23", (i) => ({ avg_min: i === 4 ? 9 : 2 }))} />);
    const marker = container.querySelector("[data-testid='vertical-marker'][data-variant='highlight']")!;
    expect(num(marker.querySelector("text")!, "x")).toBeGreaterThan(num(marker.querySelector("line")!, "x1"));
  });
});

describe("DailyChart legend", () => {
  it("names the observation-count bars even when there is no smoothed line", () => {
    renderChart(<DailyChart days={[day({ date: "2026-05-18" }), day({ date: "2026-05-19" })]} />);
    const legend = screen.getByTestId("daily-legend");
    expect(legend.textContent).toContain(i18n.t("reports.daily.legend_avg"));
    expect(legend.textContent).toContain(i18n.t("reports.daily.legend_samples"));
  });

  it("labels the bars on their own axis, apart from the minutes axis", () => {
    const { container } = renderChart(<DailyChart days={[day({ date: "2026-05-18" }), day({ date: "2026-05-19" })]} />);
    const axis = container.querySelector("[data-testid='daily-samples-axis']")!;
    expect(axis.textContent).toBe(i18n.t("reports.daily.samples_axis"));
    // Minutes read off the left gutter; the bars' label sits past the plot's right edge.
    expect(num(axis, "x")).toBeGreaterThan(plotRight(container));
    expect(num(axis, "x")).toBeGreaterThan(num(container.querySelector("[data-testid='daily-grid-label']")!, "x"));
  });
});

describe("DailyChart wording", () => {
  it.each([
    ["ja", ja.reports.daily],
    ["en", en.reports.daily],
  ])("%s: the smoothed legend leaves the dash to its swatch", (_lang, strings) => {
    // A free-standing dash is a drawn line typed out; "7-day" is a word.
    expect(strings.smoothed_label).not.toMatch(/(^|\s)-(\s|$)/);
  });

  it("names the 5-minute band as a plain amount of lateness", () => {
    expect(ja.reports.daily.severe_band_label).toBe("{{min}}分以上の遅れ");
    expect(en.reports.daily.severe_band_label).toBe("{{min}}+ min late");
  });

  it("names the bars as an approximate count in the legend", () => {
    expect(ja.reports.daily.legend_samples).toBe("観測数（目安）");
    expect(en.reports.daily.legend_samples).toBe("Observations (approx.)");
  });
});

describe("DailyChart annotation layer", () => {
  afterEach(() => {
    localStorage.clear();
    resetHiddenKindsForTests();
  });

  const week = WEEK_DAYS.map((date) => day({ date }));

  it("draws each lane kind on its own row, a multi-day note as one run", () => {
    const { container } = renderChart(
      <DailyChart
        days={week}
        annotations={marks(
          mark({ kind: "note", start_date: "2026-05-19", end_date: "2026-05-21", title: "道路工事", id: 1 }),
          mark({ kind: "holiday", start_date: "2026-05-22", title: "祝日" }),
        )}
      />,
    );
    const lanes = Array.from(container.querySelectorAll("[data-testid='annotation-lane']"));
    expect(lanes.map((l) => l.getAttribute("data-kind"))).toEqual(["note", "holiday"]);
    expect(lanes[0].querySelectorAll("[data-testid='annotation-run']")).toHaveLength(1);
    const run = lanes[0].querySelector("[data-testid='annotation-run']")!;
    const band = Number(dayRects(container)[0].getAttribute("width"));
    expect(Number(run.getAttribute("width"))).toBeCloseTo(band * 3 - 2);
  });

  it("draws nothing for an annotation on a day the chart has no point for", () => {
    const { container } = renderChart(
      <DailyChart days={week} annotations={marks(mark({ kind: "weather_extreme", start_date: "2026-06-30", value: 31 }))} />,
    );
    expect(container.querySelector("[data-testid='annotation-run']")).toBeNull();
  });

  it("hovering a day lists its annotations by kind, name and date, a route's note first", () => {
    const { container } = renderChart(
      <DailyChart
        days={week}
        annotations={marks(
          mark({ kind: "note", start_date: "2026-05-18", end_date: "2026-05-22", title: "平和記念式典 交通規制", id: 1 }),
          mark({ kind: "note", start_date: "2026-05-19", title: "迂回", scope: "route", scope_id: "R1", id: 2 }),
          mark({ kind: "weather_extreme", start_date: "2026-05-19", value: 32.5 }),
        )}
      />,
    );
    fireEvent.mouseEnter(dayRects(container)[1]);
    const items = Array.from(screen.getByTestId("cursor-annotations").querySelectorAll("li")).map((li) => li.textContent);
    expect(items).toEqual([
      "Note: 迂回 (May 19)",
      "Heavy rain: heavy rain (32.5 mm) (May 19)",
      "Note: 平和記念式典 交通規制 (May 18 – May 22)",
    ]);
  });

  it("shows an operator alert in its own lane, its cause and effect in words and its markup as plain text", () => {
    const header = "<script>window.__alerted = true</script><b>迂回</b>";
    const { container } = renderChart(
      <DailyChart
        days={week}
        annotations={marks(
          mark({ kind: "service_alert", start_date: "2026-05-19", title: header, cause: "CONSTRUCTION", effect: "DETOUR", scope: "route", scope_id: "R1" }),
          mark({ kind: "service_alert", start_date: "2026-05-19", cause: "SOMETHING_NEW", effect: null }),
        )}
      />,
    );
    expect(Array.from(container.querySelectorAll("[data-testid='annotation-lane']")).map((l) => l.getAttribute("data-kind"))).toEqual([
      "service_alert",
    ]);
    fireEvent.mouseEnter(dayRects(container)[1]);
    const list = screen.getByTestId("cursor-annotations");
    expect(Array.from(list.querySelectorAll("li")).map((li) => li.textContent)).toEqual([
      `Operator alert: ${header} (construction · detour; May 19)`,
      "Operator alert: effect not stated (cause not stated · effect not stated; May 19)",
    ]);
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("b")).toBeNull();
    expect((window as { __alerted?: boolean }).__alerted).toBeUndefined();
  });

  it("reads two notices under one generic header apart by their descriptions", () => {
    const notice = (body: string) =>
      mark({ kind: "service_alert", start_date: "2026-05-19", title: "お知らせ（広電）", body, cause: "OTHER_CAUSE", effect: "OTHER_EFFECT", scope: "route", scope_id: "R1" });
    const long = "呉駅の工事に伴い、呉駅前バス停8番のりばから発車します。".repeat(5);
    const { container } = renderChart(
      <DailyChart days={week} annotations={marks(notice("広島駅前は南口から発車します。"), notice(long))} />,
    );
    fireEvent.mouseEnter(dayRects(container)[1]);
    const items = Array.from(screen.getByTestId("cursor-annotations").querySelectorAll("li")).map((li) => li.textContent);
    expect(items).toContain("Operator alert: お知らせ（広電）: 広島駅前は南口から発車します。 (other cause · other effect; May 19)");
    const shown = items.find((item) => item?.includes("呉駅"))!;
    expect(shown).toContain(`${long.slice(0, 119)}…`);
    expect(shown).not.toContain(long);
  });

  it("names a generic notice on the worst day by its description", () => {
    const worst = [day({ date: "2026-05-18", avg_min: 1 }), day({ date: "2026-05-19", avg_min: 9 }), day({ date: "2026-05-20", avg_min: 2 })];
    renderChart(
      <DailyChart
        days={worst}
        annotations={marks(
          mark({ kind: "service_alert", start_date: "2026-05-19", title: "お知らせ（広電）", body: "呉駅の工事に伴い、8番のりばから発車します。", cause: "OTHER_CAUSE", effect: "OTHER_EFFECT" }),
        )}
      />,
    );
    expect(screen.getByTestId("worst-day-annotations")).toHaveTextContent("On the worst day, May 19: 呉駅の工事に伴い、8番のりばから発車します。");
  });

  it("names what overlaps the worst day under the chart, and nothing when nothing does", () => {
    const worst = [day({ date: "2026-05-18", avg_min: 1 }), day({ date: "2026-05-19", avg_min: 9 }), day({ date: "2026-05-20", avg_min: 2 })];
    const { unmount } = renderChart(
      <DailyChart
        days={worst}
        annotations={marks(
          mark({ kind: "note", start_date: "2026-05-19", title: "平和記念式典 交通規制", id: 1 }),
          mark({ kind: "holiday", start_date: "2026-05-20", title: "祝日" }),
        )}
      />,
    );
    expect(screen.getByTestId("worst-day-annotations")).toHaveTextContent("On the worst day, May 19: 平和記念式典 交通規制");
    unmount();
    renderChart(<DailyChart days={worst} annotations={marks(mark({ kind: "holiday", start_date: "2026-05-20", title: "祝日" }))} />);
    expect(screen.queryByTestId("worst-day-annotations")).toBeNull();
  });

  it("switches a kind off for this browser, the schedule-change rule included", () => {
    const annotations = marks(
      mark({ kind: "timetable_version", start_date: "2026-05-19", title: "v2" }),
      mark({ kind: "holiday", start_date: "2026-05-20", title: "祝日" }),
    );
    const first = renderChart(<DailyChart days={week} annotations={annotations} />);
    expect(ruleLabels(first.container)).toHaveLength(1);
    fireEvent.click(screen.getByRole("checkbox", { name: "Schedule change" }));
    expect(ruleLabels(first.container)).toEqual([]);
    expect(localStorage.getItem("transit.annotationKindsHidden")).toBe("timetable_version");
    first.unmount();
    resetHiddenKindsForTests();
    const { container } = renderChart(<DailyChart days={week} annotations={annotations} />);
    expect(screen.getByRole("checkbox", { name: "Schedule change" })).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Public holiday" })).toBeChecked();
    expect(container.querySelector("[data-kind='holiday']")).not.toBeNull();
  });

  it("keeps every kind on when the browser refuses storage", () => {
    const spy = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    try {
      const { container } = renderChart(
        <DailyChart days={week} annotations={marks(mark({ kind: "timetable_version", start_date: "2026-05-19" }))} />,
      );
      expect(ruleLabels(container)).toHaveLength(1);
    } finally {
      spy.mockRestore();
    }
  });

  it("files an annotation under the week bucket whose days it falls on", () => {
    const { container } = renderChart(
      <DailyChart
        granularity="week"
        days={[day({ date: "2026-05-04" }), day({ date: "2026-05-11" }), day({ date: "2026-05-18" })]}
        annotations={marks(mark({ kind: "timetable_version", start_date: "2026-05-13" }))}
      />,
    );
    const rule = container.querySelector("[data-variant='context'] line")!;
    const middle = dayRects(container)[1];
    const centre = Number(middle.getAttribute("x")) + Number(middle.getAttribute("width")) / 2;
    expect(Number(rule.getAttribute("x1"))).toBeCloseTo(centre);
  });

  it("hands a clicked day to the note writer without touching the range", () => {
    const onPickDay = vi.fn();
    const { container } = renderChart(<DailyChart days={week} onPickDay={onPickDay} />);
    fireEvent.mouseDown(dayRects(container)[2]);
    fireEvent.mouseUp(screen.getByRole("slider"));
    expect(onPickDay).toHaveBeenCalledWith("2026-05-20");
    expect(screen.getByTestId("range")).toHaveTextContent("..");
  });

  it("still brushes a drag when a viewer may pick days, and offers no pick otherwise", () => {
    const onPickDay = vi.fn();
    const { container, unmount } = renderChart(<DailyChart days={week} onPickDay={onPickDay} />);
    fireEvent.mouseDown(dayRects(container)[1]);
    fireEvent.mouseEnter(dayRects(container)[3]);
    fireEvent.mouseUp(screen.getByRole("slider"));
    expect(onPickDay).not.toHaveBeenCalled();
    expect(screen.getByTestId("range")).toHaveTextContent("2026-05-19..2026-05-21");
    expect(screen.getByText(/click a day to add a note/)).toBeInTheDocument();
    unmount();
    renderChart(<DailyChart days={week} />);
    expect(screen.queryByText(/click a day to add a note/)).toBeNull();
  });

  it("picks the cursor's day with Enter when nothing is selected", () => {
    const onPickDay = vi.fn();
    renderChart(<DailyChart days={week} onPickDay={onPickDay} />);
    const slider = screen.getByRole("slider");
    fireEvent.keyDown(slider, { key: "ArrowRight" });
    fireEvent.keyDown(slider, { key: "Enter" });
    expect(onPickDay).toHaveBeenCalledWith("2026-05-19");
  });
});
