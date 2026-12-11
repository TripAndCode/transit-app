import { afterEach, beforeEach, describe, it, expect, vi } from "vitest";
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { renderWithProviders } from "../test/renderWithProviders";
import { OverviewHeroRow } from "./OverviewHeroRow";
import { stubReducedMotion } from "../test/reducedMotion";
import * as annotationsApi from "../api/annotations";
import type { ReactNode } from "react";
import type { OverviewHeadline, OverviewHeadlineReference, OverviewPeakHour, OverviewServiceSplitDay } from "../api/types";
import { formatDate, formatDateRange } from "../utils/format";

function reference(partial: Partial<OverviewHeadlineReference> = {}): OverviewHeadlineReference {
  return {
    avg_min: 2.8,
    delta_min: 0.5,
    delta_pct: 17.9,
    samples: 4200,
    window_from: "2026-03-05",
    window_to: "2026-06-02",
    days: 90,
    days_selected: 90,
    days_collected: 90,
    min_days: 72,
    min_samples: 100,
    reason: null,
    ...partial,
  };
}

function headline(partial: Partial<OverviewHeadline> = {}): OverviewHeadline {
  return {
    avg_min: 3.3,
    baseline_avg_min: 2.8,
    delta_min: 0.5,
    delta_pct: 17.9,
    samples: 500,
    window_from: "2026-06-03",
    window_to: "2026-06-09",
    reference: reference(),
    ...partial,
  };
}

const peakHour: OverviewPeakHour = { by_hour: [], peak_hour: 17, peak_avg_min: 4.8 };
const day = (date: string): OverviewServiceSplitDay => ({ date, day_type: "weekday", avg_min: 3, samples: 100 });
const TREND_HREF = "/agencies/1/time?from=2026-05-11&to=2026-06-09&report=trend";

function renderHero(overrides: {
  headline?: OverviewHeadline;
  severeCount?: number;
  sparklinePoints?: number[];
  periodAvgMin?: number | null;
  peakHour?: OverviewPeakHour | null;
  routeCount?: number;
  daily?: OverviewServiceSplitDay[];
  headlineWindow?: string | null;
  onShowRoutes?: () => void;
  children?: ReactNode;
  search?: string;
} = {}) {
  return renderWithProviders(
    <MemoryRouter initialEntries={[`/agencies/1/pulse${overrides.search ?? ""}`]}>
    <OverviewHeroRow
      headline={overrides.headline ?? headline()}
      severeCount={overrides.severeCount ?? 3}
      severeThresholdMin={5}
      routeCount={overrides.routeCount ?? 38}
      minSamples={100}
      agencyId={1}
      sparklinePoints={overrides.sparklinePoints ?? [2.1, 2.8, 3.3]}
      periodAvgMin={overrides.periodAvgMin === undefined ? 2.7 : overrides.periodAvgMin}
      headlineWindow={overrides.headlineWindow === undefined ? null : overrides.headlineWindow}
      peakHour={overrides.peakHour === undefined ? peakHour : overrides.peakHour}
      daily={overrides.daily ?? []}
      trendHref={TREND_HREF}
      onShowRoutes={overrides.onShowRoutes ?? (() => {})}
    >
      {overrides.children}
    </OverviewHeroRow>
    </MemoryRouter>,
  );
}

describe("OverviewHeroRow", () => {
  beforeEach(() => {
    stubReducedMotion();
  });

  describe("on-time pointer", () => {
    it("points to Routes and the route page for on-time %", () => {
      renderHero();
      const link = screen.getByRole("link", { name: "Routes" });
      expect(link.closest("p")?.textContent).toBe("On-time % is on Routes and on each route's page.");
    });

    it("links to the Routes tab with the current scope kept", () => {
      renderHero({ search: "?from=2026-05-11&to=2026-06-09&dow=1,2" });
      const link = screen.getByRole("link", { name: "Routes" });
      expect(link.getAttribute("href")).toBe("/agencies/1/routes?from=2026-05-11&to=2026-06-09&dow=1%2C2&sort=on_time");
    });

    it("drops a stale report or sort from the scope", () => {
      renderHero({ search: "?from=2026-05-11&report=ranking_best&sort=avg" });
      const href = screen.getByRole("link", { name: "Routes" }).getAttribute("href");
      expect(href).toBe("/agencies/1/routes?from=2026-05-11&sort=on_time");
    });

    it("keeps a single-route selection on the Routes list", () => {
      renderHero({ search: "?routes=R1&from=2026-05-11&to=2026-06-09" });
      const href = screen.getByRole("link", { name: "Routes" }).getAttribute("href");
      expect(href).toBe("/agencies/1/routes?routes=R1&from=2026-05-11&to=2026-06-09&sort=on_time");
    });

    it("is present with the latest-day note, without a baseline, and with a withheld reference", () => {
      const daily: OverviewServiceSplitDay[] = Array.from({ length: 8 }, (_, i) => ({
        date: `2026-06-0${i + 2}`,
        day_type: "weekday",
        avg_min: i === 7 ? 5.02 : i === 0 ? 5.32 : 3,
        samples: 1000,
      }));
      const withNote = renderHero({ daily });
      expect(withNote.container.querySelector(".ov-hero-note")).not.toBeNull();
      expect(screen.getByRole("link", { name: "Routes" })).toBeInTheDocument();
      withNote.unmount();

      const noBaseline = renderHero({
        headline: headline({ avg_min: null, baseline_avg_min: null, delta_min: null, delta_pct: null }),
      });
      expect(screen.getByRole("link", { name: "Routes" })).toBeInTheDocument();
      noBaseline.unmount();

      renderHero({
        headline: headline({
          reference: {
            avg_min: null,
            delta_min: null,
            delta_pct: null,
            samples: 60,
            window_from: "2026-03-05",
            window_to: "2026-06-02",
            days: 90,
            days_selected: 90,
            days_collected: 90,
            min_days: 72,
            min_samples: 100,
            reason: "insufficient_samples",
          },
        }),
      });
      expect(screen.getByRole("link", { name: "Routes" })).toBeInTheDocument();
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("prints the 90-day reference under the figure, and the verdict states the same comparison", () => {
    renderHero();
    const range = formatDateRange("2026-03-05", "2026-06-02", { year: false });
    const figure = document.querySelector(".ov-hero-figure") as HTMLElement;
    expect(within(figure).getByText(`Past 90 days (${range}): average delay 2.8 min`)).toBeInTheDocument();
    expect(within(figure).getByText("Worse than the past 90 days")).toBeInTheDocument();
    expect(screen.getByText("The average was 3.3 min, 0.5 min (18%) longer than the past 90 days (2.8 min).")).toBeInTheDocument();
  });

  it("labels the primary figure without the period, which the heading line states", () => {
    renderHero();
    expect(document.querySelector(".ov-hero-label")).toHaveTextContent(/^Average delay/);
    expect(document.querySelector(".ov-hero-label")?.textContent).not.toMatch(/\d+\/\d+|days/);
    expect(document.querySelector(".ov-kpi-value")).toHaveTextContent(/^3\.3/);
  });

  it("names the headline's window on the late card only where it is not the period", () => {
    renderHero({ headlineWindow: "May 11 – Jun 7" });
    expect(screen.getByRole("button", { name: /Averaging 5 min or more late/ })).toHaveTextContent(
      "Observed 100+ times · May 11 – Jun 7, through the latest day with data",
    );
  });

  it("states a longer period in one sentence with both averages and the change", () => {
    renderHero({
      headline: headline({ avg_min: 3.23, reference: reference({ avg_min: 2.91, delta_min: 0.32, delta_pct: 11 }) }),
    });
    expect(
      screen.getByText("The average was 3.2 min, 0.3 min (11%) longer than the past 90 days (2.9 min)."),
    ).toBeInTheDocument();
  });

  it("states a shorter period the same way", () => {
    renderHero({
      headline: headline({ avg_min: 2.6, reference: reference({ avg_min: 3.8, delta_min: -1.2, delta_pct: -31.6 }) }),
    });
    expect(
      screen.getByText("The average was 2.6 min, 1.2 min (32%) shorter than the past 90 days (3.8 min)."),
    ).toBeInTheDocument();
  });

  it("calls a period about the same only within the bounds, still with both averages", () => {
    renderHero({
      headline: headline({ avg_min: 2.52, reference: reference({ avg_min: 2.46, delta_min: 0.06, delta_pct: 2.4 }) }),
    });
    expect(screen.getByText("About the same as the past 90 days")).toBeInTheDocument();
    expect(
      screen.getByText("The average was 2.5 min, about the same as the past 90 days (2.5 min)."),
    ).toBeInTheDocument();
  });

  it("notes the latest day when it is among the period's slowest, by its date and the days observed", () => {
    // 2026-06-09, the headline's last day, is the second slowest of eight.
    const daily: OverviewServiceSplitDay[] = Array.from({ length: 8 }, (_, i) => ({
      date: `2026-06-0${i + 2}`,
      day_type: "weekday",
      avg_min: i === 7 ? 5.02 : i === 0 ? 5.32 : 3,
      samples: 1000,
    }));
    const { container } = renderHero({ daily });
    const date = formatDate("2026-06-09", { year: false, weekday: true });
    expect(container.querySelector(".ov-hero-note")).toHaveTextContent(
      `The latest day, ${date}, averaged 5.0 min: the second slowest of the 8 days observed.`,
    );
  });

  it("names what was in effect on the latest day it notes, and only what overlaps that day", () => {
    const daily: OverviewServiceSplitDay[] = Array.from({ length: 8 }, (_, i) => ({
      date: `2026-06-0${i + 2}`,
      day_type: "weekday",
      avg_min: i === 7 ? 9.1 : 3,
      samples: 1000,
    }));
    const note = (start: string, end: string, title: string) => ({
      kind: "note" as const,
      start_date: start,
      end_date: end,
      scope: "agency" as const,
      scope_id: null,
      title,
      body: null,
      value: null,
      id: 1,
    });
    const spy = vi.spyOn(annotationsApi, "useAnnotations").mockReturnValue({
      data: {
        annotations: [note("2026-06-09", "2026-06-09", "平和記念式典 交通規制"), note("2026-06-02", "2026-06-03", "前の週")],
        from_date: "2026-06-09",
        to_date: "2026-06-09",
        thresholds: { heavy_rain_mm: 20, feed_gap_share: 0.5 },
        weather_attribution: null,
        failed_kinds: [],
      },
    } as never);
    try {
      const { container } = renderHero({ daily });
      expect(spy).toHaveBeenLastCalledWith(1, "2026-06-09", "2026-06-09", null);
      expect(container.querySelector(".ov-hero-note")?.textContent).toMatch(/averaged 9\.1 min: .* On that day: 平和記念式典 交通規制\.$/);
    } finally {
      spy.mockRestore();
    }
  });

  it("does not call a latest day it ranked as fully observed partly collected", () => {
    const daily: OverviewServiceSplitDay[] = Array.from({ length: 8 }, (_, i) => ({
      date: `2026-06-0${i + 2}`,
      day_type: "weekday",
      avg_min: i === 7 ? 9.1 : 3,
      samples: 1000,
    }));
    const spy = vi.spyOn(annotationsApi, "useAnnotations").mockReturnValue({
      data: {
        annotations: [
          { kind: "feed_outage", start_date: "2026-06-09", end_date: "2026-06-09", scope: "agency", scope_id: null, title: null, body: null, value: 40, id: null },
        ],
        from_date: "2026-06-09",
        to_date: "2026-06-09",
        thresholds: { heavy_rain_mm: 20, feed_gap_share: 0.5 },
        weather_attribution: null,
        failed_kinds: [],
      },
    } as never);
    try {
      const { container } = renderHero({ daily });
      expect(container.querySelector(".ov-hero-note")?.textContent).not.toMatch(/On that day/);
    } finally {
      spy.mockRestore();
    }
  });

  it("adds no note when the latest day is not among the slowest", () => {
    const daily: OverviewServiceSplitDay[] = Array.from({ length: 8 }, (_, i) => ({
      date: `2026-06-0${i + 2}`,
      day_type: "weekday",
      avg_min: i === 7 ? 2 : 3,
      samples: 1000,
    }));
    const { container } = renderHero({ daily });
    expect(container.querySelector(".ov-hero-note")).toBeNull();
  });

  // The facts have cards of their own, so the sentence carries only the
  // comparison: the two averages and the change between them.
  it("keeps the peak hour out of the sentence", () => {
    const { container } = renderHero({
      headline: headline({ avg_min: 3.7, reference: reference({ delta_min: 0.9, delta_pct: 32.1 }) }),
    });
    expect(container.querySelector(".ov-hero-story")?.textContent).toBe(
      "The average was 3.7 min, 0.9 min (32%) longer than the past 90 days (2.8 min).",
    );
  });

  it("leads with the figure, not a missing comparison, without a reference figure, withheld or absent", () => {
    for (const ref of [undefined, reference({ avg_min: null, delta_min: null, delta_pct: null, reason: "insufficient_days" })]) {
      const { container, unmount } = renderHero({ headline: headline({ reference: ref }) });
      expect(screen.queryByText("No comparison data")).toBeNull();
      expect(container.querySelector(".ov-hero-story")).toBeNull();
      expect(container.querySelector(".ov-hero-reference-chip")).toBeNull();
      unmount();
    }
  });

  it("leaves the comparison line out, with no chip, when the average is negative but the reference has a figure", () => {
    const { container } = renderHero({
      headline: headline({ avg_min: -0.4, reference: reference({ avg_min: 0.2, delta_min: -0.6, delta_pct: null }) }),
    });
    expect(screen.queryByText("No comparison data")).toBeNull();
    expect(container.querySelector(".ov-hero-story")).toBeNull();
    expect(container.querySelector(".ov-hero-reference-chip")).toBeNull();
    expect(container.querySelector(".ov-hero-reference-text")).toHaveTextContent("0.2");
  });

  it("does not repeat the period on the facts, and names only the floor of the late-route count", () => {
    renderHero();
    expect(document.querySelector(".ov-hero-fact-period")).not.toBeNull();
    expect(screen.getByRole("link", { name: /Heaviest hour/ }).querySelector(".ov-hero-fact-period")).toBeNull();
    expect(screen.getByRole("button", { name: /Averaging 5 min or more late/ })).toHaveTextContent("Observed 100+ times");
  });

  it("lists the heaviest hour as a fact row that leads to Time's trend", () => {
    renderHero();
    const row = screen.getByRole("link", { name: /Heaviest hour/ });
    expect(within(row).getByText("17:00–18:00")).toHaveClass("num");
    expect(row).toHaveAttribute("href", TREND_HREF);
  });

  it("links the sparkline's trend to Time", () => {
    renderHero();
    expect(screen.getByRole("link", { name: "See the trend on Time →" })).toHaveAttribute("href", TREND_HREF);
  });

  it("lists the count of routes over the severe threshold, out of the total, with that threshold", async () => {
    const onShowRoutes = vi.fn();
    renderHero({ onShowRoutes });
    const row = screen.getByRole("button", { name: /Averaging 5 min or more late/ });
    expect(row).toHaveTextContent("3/ 38 routes");
    await userEvent.click(row);
    expect(onShowRoutes).toHaveBeenCalledOnce();
  });

  it("prints the late-route count in ink like every other fact while routes are late", () => {
    renderHero();
    const late = screen.getByRole("button", { name: /Averaging 5 min or more late/ });
    expect(late).toHaveClass("ov-hero-fact", { exact: true });
  });

  it("prints a zero late-route count the same way", () => {
    renderHero({ severeCount: 0 });
    const late = screen.getByRole("button", { name: /Averaging 5 min or more late/ });
    expect(late).toHaveTextContent("0/ 38 routes");
    expect(late).toHaveClass("ov-hero-fact", { exact: true });
  });

  // The routes-to-check preview holds five routes; the count is the server's,
  // over every ranked route, not only the listed ones.
  it("prints a count past the five routes the preview holds", () => {
    renderHero({ severeCount: 12 });
    expect(screen.getByRole("button", { name: /Averaging 5 min or more late/ })).toHaveTextContent("12/ 38 routes");
  });

  // Out of the routes the list ranks, not the timetable's: the count and its
  // total are one population.
  it("counts out of the routes ranked in the window, whatever the timetable holds", () => {
    renderHero({ severeCount: 33, routeCount: 163 });
    expect(screen.getByRole("button", { name: /Averaging 5 min or more late/ })).toHaveTextContent("33/ 163 routes");
  });

  it("omits the heaviest-hour row without an hourly profile, keeping the others", () => {
    renderHero({ peakHour: null });
    expect(screen.queryByRole("link", { name: /Heaviest hour/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Averaging 5 min or more late/ })).toBeInTheDocument();
  });

  it("defines the average delay in visible text under its figure, with the manual as a secondary link", () => {
    renderHero();
    const figure = document.querySelector<HTMLElement>(".ov-hero-figure")!;
    expect(within(figure.querySelector<HTMLElement>(".ov-hero-label")!).queryByRole("button", { name: "Hint" })).toBeNull();
    const basis = figure.querySelector<HTMLElement>(".ov-hero-basis")!;
    expect(basis).toHaveTextContent("Early departures stay in the mean as negative delays.");
    expect(basis).toHaveTextContent("the feed's prediction, not a measured departure");
    expect(within(basis).getByRole("link", { name: "More in the user manual" })).toHaveAttribute(
      "href",
      "/help#13-2-delay-figures",
    );
  });

  it("states the observations and the days the figure rests on", () => {
    renderHero({ daily: [day("2026-06-03"), day("2026-06-05"), day("2026-06-09")] });
    expect(document.querySelector(".ov-hero-basis")).toHaveTextContent("Based on 500 observations on 3 days.");
  });

  it("names the headline's window beside the days where it is not the period", () => {
    renderHero({ headlineWindow: "May 11 – Jun 7", daily: [day("2026-06-07"), day("2026-06-04")] });
    expect(document.querySelector(".ov-hero-basis")).toHaveTextContent(
      "Based on 500 observations on 2 days (May 11 – Jun 7).",
    );
  });

  it("names no range for days a scope filter thins inside the period", () => {
    renderHero({ headlineWindow: null, daily: [day("2026-06-04"), day("2026-06-05")] });
    const basis = document.querySelector(".ov-hero-basis");
    expect(basis).toHaveTextContent("Based on 500 observations on 2 days.");
    expect(basis?.textContent).not.toContain("(");
  });

  it("counts a single day and a single observation in the singular, and groups a large count", () => {
    const { unmount } = renderHero({ headline: headline({ samples: 84210 }), daily: [day("2026-06-03")] });
    expect(document.querySelector(".ov-hero-basis")).toHaveTextContent("Based on 84,210 observations on 1 day.");
    unmount();
    renderHero({ headline: headline({ samples: 1 }), daily: [day("2026-06-03")] });
    expect(document.querySelector(".ov-hero-basis")).toHaveTextContent("Based on 1 observation on 1 day.");
  });

  it("names only the observations when no day has data on its own", () => {
    renderHero({ daily: [] });
    const basis = document.querySelector(".ov-hero-basis");
    expect(basis).toHaveTextContent("Based on 500 observations.");
    expect(basis?.textContent).not.toMatch(/on \d+ days?/);
  });

  it("keeps the definition but claims no basis when the window has no observations", () => {
    renderHero({ headline: headline({ avg_min: null, samples: 0 }), daily: [] });
    const basis = document.querySelector(".ov-hero-basis");
    expect(basis).toHaveTextContent("Early departures stay in the mean as negative delays.");
    expect(basis?.textContent).not.toMatch(/Based on/);
  });

  it("defines every fact card beside its control, without following the card", async () => {
    const onShowRoutes = vi.fn();
    renderHero({ onShowRoutes });
    const rows = [...document.querySelectorAll<HTMLElement>(".ov-hero-facts > li")];
    expect(rows).toHaveLength(2);
    const titles: string[] = [];
    const bodies: string[] = [];
    for (const row of rows) {
      const hint = within(row).getByRole("button", { name: "Hint" });
      expect(hint.closest(".ov-hero-fact")).toBeNull();
      await userEvent.click(hint);
      const popover = screen.getByRole("dialog");
      titles.push(document.getElementById(popover.getAttribute("aria-labelledby")!)?.textContent ?? "");
      bodies.push(popover.textContent ?? "");
      expect(within(popover).getByRole("link", { name: "More in the user manual" })).toHaveAttribute(
        "href",
        "/help#4-pulse--the-period-at-a-glance",
      );
      await userEvent.keyboard("{Escape}");
    }
    expect(titles).toEqual(["Heaviest hour", "Routes averaging late"]);
    expect(bodies[1]).toContain("at least 5 min late over the period, out of the routes observed 100 or more times");
    expect(onShowRoutes).not.toHaveBeenCalled();
  });

  it("draws the titled daily trend beside the figure in the hero card, not behind it", () => {
    const { container } = renderHero();
    const trend = container.querySelector<HTMLElement>(".ov-hero .ov-hero-trend")!;
    expect(trend.querySelector("svg")).not.toBeNull();
    expect(within(trend).getByText("Average delay by day")).toBeInTheDocument();
    expect(container.querySelector(".ov-hero-figure svg:not(.lucide-info)")).toBeNull();
    expect(container.querySelector(".ov-hero-figure")?.nextElementSibling).toBe(trend);
    expect(container.querySelector(".ov-pulse-ribbon")).toBeNull();
  });

  it("sets the fact cards and the card it is handed in one row after the hero", () => {
    const { container } = renderHero({ children: <p>Service split card</p> });
    const tier = container.querySelector<HTMLElement>(".ov-tier")!;
    expect(container.querySelector(".ov-hero")?.nextElementSibling).toBe(tier);
    expect(tier.querySelector(".ov-hero-facts")).not.toBeNull();
    expect(within(tier).getByText("Service split card")).toBeInTheDocument();
    expect(container.querySelector(".ov-hero .ov-hero-facts")).toBeNull();
  });

  it("draws no feed status in the hero", () => {
    const { container } = renderHero();
    expect(container.querySelector(".ov-hero-feed, .ov-fresh-dot")).toBeNull();
    expect(screen.queryByText(/Reporting live|No reports|Last report/)).toBeNull();
  });

  it("draws no trend card under two points, keeping the way to Time's trend in the figure card", () => {
    for (const sparklinePoints of [[], [3.3]]) {
      const { container, unmount } = renderHero({ sparklinePoints });
      expect(container.querySelector(".ov-hero-trend")).toBeNull();
      expect(screen.queryByRole("img", { hidden: true })).not.toBeInTheDocument();
      const figure = container.querySelector<HTMLElement>(".ov-hero-figure")!;
      expect(within(figure).getByRole("link", { name: "See the trend on Time →" })).toHaveAttribute("href", TREND_HREF);
      unmount();
    }
  });

  it("prints the hero figure in the text colour, whatever its size", () => {
    const { container } = renderHero({ headline: headline({ avg_min: 7.4 }) });
    expect((container.querySelector(".ov-kpi-value") as HTMLElement).style.color).toBe("");
  });

  it("sets the hero delay value and every fact value in the numeral face", () => {
    const { container } = renderHero();
    const value = container.querySelector(".ov-kpi-value");
    expect(value).not.toBeNull();
    expect(value).toHaveClass("num");
    const facts = container.querySelectorAll(".ov-hero-fact-value");
    expect(facts).toHaveLength(2);
    for (const fact of facts) expect(fact).toHaveClass("num");
  });

  it("anchors the sparkline on the period's sample-weighted mean, labelled in words", () => {
    // The line is the API's period_avg_min, not a mean of the points: [1, 5]
    // would average to 3.0. The weighting itself is the backend's, tested in
    // tests/api/test_overview.py.
    const { container } = renderHero({ sparklinePoints: [1, 5], periodAvgMin: 4.6 });
    // Without a reference the reader cannot tell a half-minute wobble from a
    // ten-minute climb: the shape is auto-scaled to the window's own extremes.
    expect(container.querySelector('[data-testid="sparkline-baseline"]')).not.toBeNull();
    expect(screen.getByText("Period average 4.6 min")).toBeInTheDocument();
  });

  it("drops the reference line when the sparkline has too few points to draw", () => {
    for (const sparklinePoints of [[], [4]]) {
      const { container, unmount } = renderHero({ sparklinePoints, periodAvgMin: 4 });
      expect(container.querySelector('[data-testid="sparkline-baseline"]')).toBeNull();
      expect(screen.queryByText(/Period average/)).toBeNull();
      unmount();
    }
  });

});
