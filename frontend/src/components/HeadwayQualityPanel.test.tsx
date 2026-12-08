import { describe, it, expect, vi, afterEach } from "vitest";
import { screen, within } from "@testing-library/react";
import i18n from "../i18n";
import { renderWithProviders } from "../test/renderWithProviders";
import { HeadwayQualityPanel } from "./HeadwayQualityPanel";
import * as hooks from "../api/hooks";
import * as isAdmin from "../api/useIsAdmin";
import type { HeadwayQualityResponse } from "../api/types";

const CTX = { from: "2026-04-01", to: "2026-04-02", dow: "all", time_band: "all", service: "all", routes: [] } as const;

function mockRoutes() {
  // The agency catalogue answered without a tier for this agency, unless a test set one.
  if (!vi.isMockFunction(hooks.useAgencies)) vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: [], isPending: false } as never);
  vi.spyOn(hooks, "useRoutes").mockReturnValue({ data: [], isLoading: false } as never);
}

function mockHeadwayQuality(result: Partial<{ data: HeadwayQualityResponse; isLoading: boolean; error: unknown }>) {
  vi.spyOn(hooks, "useHeadwayQuality").mockReturnValue({
    data: undefined,
    isLoading: false,
    error: null,
    refetch: vi.fn(),
    ...result,
  } as never);
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("HeadwayQualityPanel", () => {
  it("renders a row per high-frequency route with formatted metrics", () => {
    mockRoutes();
    mockHeadwayQuality({
      data: {
        rows: [
          { route_code: "100", ewt_sec: 183.75, cov: 0.875, long_gap_rate: 0.5, samples: 2 },
          { route_code: "200", ewt_sec: 0, cov: 0, long_gap_rate: 0, samples: 4 },
        ],
        ctx: CTX,
      },
    });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics />);

    expect(screen.getByText("Unnamed route (ID 100)")).toBeInTheDocument();
    expect(screen.getByText("Unnamed route (ID 200)")).toBeInTheDocument();
    // 183.75s rounds to +3 min via the shared signed-minute formatting.
    expect(screen.getByText("+3 min")).toBeInTheDocument();
    expect(screen.getByText("0.88")).toBeInTheDocument();
    expect(screen.getByText("50.0%")).toBeInTheDocument();
  });

  it("keeps the spacing's coefficient of variation and its gap count for readers asking for statistics", () => {
    mockRoutes();
    mockHeadwayQuality({
      data: { rows: [{ route_code: "100", ewt_sec: 183.75, cov: 0.875, long_gap_rate: 0.5, samples: 2 }], ctx: CTX },
    });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics={false} />);
    expect(screen.getByText("+3 min")).toBeInTheDocument();
    expect(screen.getByText("50.0%")).toBeInTheDocument();
    expect(screen.queryByText("0.88")).toBeNull();
    const headers = screen.getAllByRole("columnheader").map((h) => h.textContent);
    expect(headers).not.toContain(i18n.t("reports.headway_quality.col.cov"));
    expect(headers).not.toContain(i18n.t("reports.headway_quality.col.samples"));
  });

  it("marks a thinly observed route's figures with few data while its count is hidden", () => {
    mockRoutes();
    mockHeadwayQuality({
      data: {
        rows: [
          { route_code: "100", ewt_sec: 60, cov: 0.4, long_gap_rate: 0.1, samples: 12 },
          { route_code: "200", ewt_sec: 60, cov: 0.4, long_gap_rate: 0.1, samples: 400 },
        ],
        ctx: CTX,
      },
    });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics={false} />);
    const [thin, solid] = screen.getAllByRole("row").slice(1);
    const cells = within(thin).getAllByRole("cell");
    // Columns: route, excess wait, long-gap rate. One count, one mark, on
    // the headline figure.
    expect(within(thin).getAllByText("few data")).toHaveLength(1);
    expect(within(cells[1]).getByText("few data")).toHaveClass("caveat-badge");
    expect(within(solid).queryByText("few data")).toBeNull();
  });

  it("marks no excess wait the panel could not work out", () => {
    mockRoutes();
    mockHeadwayQuality({
      data: { rows: [{ route_code: "100", ewt_sec: null, cov: null, long_gap_rate: 0.1, samples: 12 }], ctx: CTX } as never,
    });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics={false} />);
    expect(screen.queryByText("few data")).toBeNull();
  });

  it("names the timetable each route is compared on", () => {
    mockRoutes();
    mockHeadwayQuality({
      data: {
        rows: [
          { route_code: "100", ewt_sec: 0, cov: 0, long_gap_rate: 0, samples: 2, day_type: "weekday" },
          { route_code: "200", ewt_sec: 0, cov: 0, long_gap_rate: 0, samples: 2, day_type: null },
        ],
        ctx: CTX,
      },
    });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics />);
    expect(screen.getAllByText("Weekdays")).toHaveLength(1);
    expect(screen.getByText(/days that run its main timetable/i)).toBeInTheDocument();
  });

  it("counts the routes left out for not running their main timetable on the selected days", () => {
    mockRoutes();
    mockHeadwayQuality({
      data: {
        rows: [{ route_code: "100", ewt_sec: 0, cov: 0, long_gap_rate: 0, samples: 2, day_type: "weekday" }],
        routes_off_timetable: 2,
        ctx: CTX,
      },
    });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics />);
    expect(screen.getByText(/2 more high-frequency routes/i)).toBeInTheDocument();
  });

  it("says why no route is shown when none runs its main timetable on the selected days", () => {
    mockRoutes();
    mockHeadwayQuality({ data: { rows: [], routes_off_timetable: 2, ctx: CTX } });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics />);
    expect(screen.getByText(/none of them runs its main timetable/i)).toBeInTheDocument();
  });

  it("counts the selected days left out for running a timetable whose scheduled headways weren't kept", () => {
    mockRoutes();
    mockHeadwayQuality({
      data: {
        rows: [{ route_code: "100", ewt_sec: 0, cov: 0, long_gap_rate: 0, samples: 2 }],
        days_timetable_not_kept: 3,
        ctx: CTX,
      },
    });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics />);
    expect(screen.getByText("3 of the selected days ran under a timetable whose scheduled headways weren't kept, so they are left out.")).toBeInTheDocument();
  });

  it("says a day was left out for its timetable even when no route is shown", () => {
    mockRoutes();
    mockHeadwayQuality({ data: { rows: [], days_timetable_not_kept: 1, ctx: CTX } });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics />);
    expect(screen.getByText("1 of the selected days ran under a timetable whose scheduled headways weren't kept, so it is left out.")).toBeInTheDocument();
  });

  it("says why excess wait is missing where a pooled day's timetable has no kept scheduled wait", () => {
    mockRoutes();
    mockHeadwayQuality({
      data: {
        rows: [{ route_code: "100", ewt_sec: null, cov: 0.2, long_gap_rate: 0, samples: 2 }],
        days_scheduled_wait_not_kept: 2,
        ctx: CTX,
      },
    });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics />);
    expect(
      screen.getByText("2 of the selected days ran under a timetable whose scheduled wait wasn't kept, so excess wait isn't shown for the routes that include them."),
    ).toBeInTheDocument();
  });

  it("shows the empty state when there are zero high-frequency routes", () => {
    mockRoutes();
    mockHeadwayQuality({ data: { rows: [], ctx: CTX } });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics />);
    expect(screen.getByText(/no high-frequency route/i)).toBeInTheDocument();
  });

  it("tells a reader a lapsed check only as an unavailable analysis, with no probe state or date", () => {
    mockRoutes();
    vi.spyOn(isAdmin, "useIsAdmin").mockReturnValue(false);
    mockHeadwayQuality({
      data: { rows: [], ctx: CTX, unavailable_reason: "probe_expired", last_checked: "2026-09-11" },
    });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics />);
    expect(screen.getByText("This can't be shown for this agency's feed right now.")).toBeInTheDocument();
    expect(screen.queryByText(/re-checked|Sep 11, 2026/)).not.toBeInTheDocument();
  });

  it("says the feed check has lapsed, with its day, rather than blaming the data", () => {
    mockRoutes();
    vi.spyOn(isAdmin, "useIsAdmin").mockReturnValue(true);
    mockHeadwayQuality({
      data: { rows: [], ctx: CTX, unavailable_reason: "probe_expired", last_checked: "2026-09-11" },
    });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics />);
    expect(
      screen.getByText(
        "The check of this feed's arrival times and related data has expired, so this isn't shown until it is re-checked (last checked Sep 11, 2026).",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/enough data/)).not.toBeInTheDocument();
  });

  it("states a basic-tier agency's tier instead of a pipeline reason", () => {
    mockRoutes();
    vi.spyOn(hooks, "useAgencies").mockReturnValue({
      data: [{ agency_id: 1, agency_name: "Aomori", feed_url: "", static_url: null, latest_data_date: null, capability_tier: "basic" }],
    } as never);
    mockHeadwayQuality({ data: { rows: [], ctx: CTX, unavailable_reason: "probe_refuted", last_checked: "2026-09-11" } });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics />);
    expect(screen.getByText(/carries basic data only/)).toBeInTheDocument();
    expect(screen.queryByText(/last check/)).not.toBeInTheDocument();
  });

  it("gives no cause while the agency's tier is still loading, so a pipeline reason never flashes", () => {
    mockRoutes();
    vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: undefined, isPending: true } as never);
    mockHeadwayQuality({ data: { rows: [], ctx: CTX, unavailable_reason: "feed_unsupported", last_checked: null } });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics />);
    expect(screen.getByText("Loading what this agency's feed covers…")).toBeInTheDocument();
    expect(screen.queryByText(/can't be taken from this agency's feed/)).not.toBeInTheDocument();
    expect(screen.queryByText(/basic data/)).not.toBeInTheDocument();
  });

  it("says when the timetable has no high-frequency route at all", () => {
    mockRoutes();
    mockHeadwayQuality({ data: { rows: [], ctx: CTX, unavailable_reason: "no_high_frequency_routes", last_checked: null } });
    renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics />);
    expect(
      screen.getByText(
        "This agency's timetable has no high-frequency route (gaps of 12 minutes or less filling half the scheduled time or more, and 5+ departures an hour for 3+ hours in a row at the median stop).",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/enough data/)).not.toBeInTheDocument();
  });

  it("shows a skeleton while loading", () => {
    mockRoutes();
    mockHeadwayQuality({ isLoading: true });
    const { container } = renderWithProviders(<HeadwayQualityPanel aid={1} ctx={CTX as never} showStatistics />);
    expect(container.querySelector(".skeleton")).toBeInTheDocument();
  });
});
