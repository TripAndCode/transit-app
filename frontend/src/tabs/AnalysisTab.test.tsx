import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, MemoryRouter, RouterProvider, Routes, Route, useNavigate } from "react-router-dom";
import { renderWithProviders } from "../test/renderWithProviders";
import { decl, ruleBody } from "../test/cssRules";
import * as client from "../api/client";
import { ApiError } from "../api/client";
import * as hooks from "../api/hooks";
import * as adminHook from "../api/useIsAdmin";
import * as config from "../api/config";
import * as snapshots from "../api/snapshots";
import * as annotationsApi from "../api/annotations";
import { AnalysisTab, SingleReportScreen } from "./AnalysisTab";
import { PrintFootProvider, PrintFrame } from "../components/PrintFrame";
import { STILL_WORKING_AFTER_MS } from "../components/StillWorking";
import type { DefinitionMeta, ReportMeta, ReportResponse, ReportType, TrendPayload } from "../api/types";

vi.mock("../components/HeadwayQualityPanel", () => ({ HeadwayQualityPanel: () => <div>headway-panel</div> }));
vi.mock("../components/PerformanceStandardPanel", () => ({ PerformanceStandardPanel: () => <div>standards-panel</div> }));
vi.mock("../components/WeatherDelayPanel", () => ({ WeatherDelayPanel: () => <div>weather-panel</div> }));

// Why reads the rain and headway answers itself to sort what it can show from
// what it can't. Still loading, both keep their panels (mocked above).
beforeEach(() => {
  const loading = { data: undefined, isLoading: true, error: null, refetch: vi.fn() } as never;
  vi.spyOn(hooks, "useWeatherDelay").mockReturnValue(loading);
  vi.spyOn(hooks, "useHeadwayQuality").mockReturnValue(loading);
  // Weather is flag-gated and the probe wording is admin-only; the tests below
  // read the full-featured screen unless one says otherwise.
  vi.spyOn(config, "useFeatureOn").mockReturnValue(true);
  vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(true);
});

const DEFINITION: DefinitionMeta = {
  preset: "legacy_60s",
  early_tolerance_sec: null,
  late_tolerance_sec: 60,
  early_departure_sec: null,
  exclusion_threshold_sec: 7200,
  measurement_point: "all_stops_all_observations",
  dedup_rule: "latest_observation_per_stop_event",
  method_version: "2026.11.0", source: "aggregates",
  built_at: null,
  value_basis: "feed_prediction",
  timetable_versions: null,
  source_mix: null,
};

function reportMeta(reportType: ReportType): ReportMeta {
  return { report_type: reportType, rendered_at: "2026-06-01T00:00:00Z" };
}

function reportResponse(reportType: ReportType): ReportResponse {
  // `rows: []` is valid for every member of the union, but TypeScript can't
  // pick one from a variable discriminant -- the cast names the shape the
  // caller is standing in for rather than widening `rows` back to unknown[].
  return { report_type: reportType, rendered_at: "2026-06-01T00:00:00Z", text: "", rows: [], definition: DEFINITION } as ReportResponse;
}

function mockSupportHooks() {
  // The agency catalogue answered without a tier for this agency, unless a test set one.
  if (!vi.isMockFunction(hooks.useAgencies)) vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: [], isPending: false } as never);
  vi.spyOn(hooks, "useRoutes").mockReturnValue({ data: [], isLoading: false } as never);
}

function renderAnalysis(
  initialPath: string,
  reportTypes: readonly string[] = ["ranking", "on_time"],
  defaultReport?: string,
) {
  const router = createMemoryRouter(
    [
      {
        path: "/agencies/:agencyId/analysis/:lens",
        element: <AnalysisTab reportTypes={reportTypes} defaultReport={defaultReport} />,
      },
    ],
    { initialEntries: [initialPath] },
  );
  renderWithProviders(<RouterProvider router={router} />);
  return { router };
}

function renderSingleReport(initialPath: string, reportType: string) {
  const router = createMemoryRouter(
    [{ path: "/agencies/:agencyId/analysis/:lens", element: <SingleReportScreen reportType={reportType} /> }],
    { initialEntries: [initialPath] },
  );
  renderWithProviders(<RouterProvider router={router} />);
  return { router };
}

const WHEN_TYPES = ["trend", "route_delay", "route_forecast"] as const;

describe("AnalysisTab", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
  });

  it("opens its first report when no report is chosen", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({
      data: [reportMeta("ranking"), reportMeta("on_time")],
      isLoading: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    const useReport = vi.spyOn(hooks, "useReport").mockReturnValue({ data: undefined, isFetching: false, error: null, refetch: vi.fn() } as never);
    renderAnalysis("/agencies/1/analysis/rider");
    expect(screen.getByRole("radio", { name: "Delay ranking" })).toBeChecked();
    expect(useReport.mock.calls.at(-1)?.[1]).toBe("ranking");
  });

  it.each([
    ["on_time", "on_time"],
    ["trend", "ranking"],
  ])("opens default report %s as %s when no report is chosen", (defaultReport, opened) => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({
      data: [reportMeta("ranking"), reportMeta("on_time")],
      isLoading: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    const useReport = vi.spyOn(hooks, "useReport").mockReturnValue({ data: undefined, isFetching: false, error: null, refetch: vi.fn() } as never);
    renderAnalysis("/agencies/1/analysis/rider", ["ranking", "on_time"], defaultReport);
    expect(useReport.mock.calls.at(-1)?.[1]).toBe(opened);
  });

  it("marks a thin route on the route delay list by the ranking floor, the report naming none", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("route_delay")], isLoading: false, error: null, refetch: vi.fn() } as never);
    vi.spyOn(hooks, "useReport").mockReturnValue({
      data: { ...reportResponse("route_delay"), rows: [["R1", null, 4.2, 4.0, 6.9, 40]] },
      isFetching: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    renderAnalysis("/agencies/1/analysis/when?report=route_delay", ["route_delay"]);
    expect(screen.getByRole("checkbox", { name: "Show statistics" })).not.toBeChecked();
    expect(screen.getByRole("columnheader", { name: "Observations" })).toBeInTheDocument();
    expect(screen.queryByRole("columnheader", { name: /Median/ })).toBeNull();
    const badge = screen.getByText("few data");
    expect(badge).toHaveClass("caveat-badge");
    expect(badge.closest("td")).toHaveTextContent("40");
  });

  it("folds the route delay list into delay bands, the slowest open", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("route_delay")], isLoading: false, error: null, refetch: vi.fn() } as never);
    vi.spyOn(hooks, "useReport").mockReturnValue({
      data: {
        ...reportResponse("route_delay"),
        rows: [
          ["R1", null, 1.8, 1.5, 3.0, 300],
          ["R2", null, 5.4, 5.0, 9.0, 300],
        ],
      },
      isFetching: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    renderAnalysis("/agencies/1/analysis/when?report=route_delay", ["route_delay"]);
    const folds = [...document.querySelectorAll<HTMLDetailsElement>("details.route-delay-group")];
    expect(folds.map((d) => d.querySelector(".route-delay-group__range")?.textContent)).toEqual(["5 min or more", "under 2.5 min"]);
    expect(folds.map((d) => d.open)).toEqual([true, false]);
  });

  it("greys the scope conditions the open report did not use", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("route_delay")], isLoading: false, error: null, refetch: vi.fn() } as never);
    vi.spyOn(hooks, "useReport").mockReturnValue({
      data: { ...reportResponse("route_delay"), scope_applied: { from: true, to: true, dow: false, service: false } },
      isFetching: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    renderAnalysis("/agencies/1/analysis/when?report=route_delay&dow=weekday&routes=R1", ["route_delay"]);
    const bar = within(screen.getByRole("region", { name: "What you're viewing" }));
    expect(bar.getByRole("button", { name: "Days weekdays Not used on this screen" })).toHaveClass("scope-bar__control--unused");
    expect(bar.getByRole("button", { name: /^Routes/ })).toBeInTheDocument();
  });

  it("shows no scope bar on the route forecast, whose route picker is its own control", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [], isLoading: false, error: null, refetch: vi.fn() } as never);
    vi.spyOn(hooks, "useReport").mockReturnValue({ data: undefined, isFetching: false, error: null, refetch: vi.fn() } as never);
    vi.spyOn(hooks, "useForecastOverview").mockReturnValue({
      data: {
        grid: [],
        worst: null,
        routes: [],
        forecast_days: [],
        history_from: null,
        history_to: null,
        recent_from: null,
        recent_to: null,
        disclaimer: "",
        scope_applied: { from: false, to: false, dow: false, time_band: false, routes: false },
      },
      isPending: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    vi.spyOn(hooks, "useForecastHeatmap").mockReturnValue({
      data: {
        route: "44242",
        cells: [],
        forecast_days: [],
        history_from: null,
        history_to: null,
        scope_applied: { from: false, to: false, dow: false, time_band: false, routes: true },
      },
      isPending: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    renderAnalysis("/agencies/1/analysis/when?report=route_forecast&routes=44242", ["route_forecast"]);
    expect(document.querySelector(".scope-bar")).toBeNull();
    expect(screen.queryByRole("region", { name: "What you're viewing" })).toBeNull();
  });

  it("keeps the previous report's unused conditions while a new report's response is still on screen, then follows the new report once it answers", async () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("trend"), reportMeta("route_delay")], isLoading: false, error: null, refetch: vi.fn() } as never);
    const useReport = vi.spyOn(hooks, "useReport").mockReturnValue({
      data: { ...reportResponse("route_delay"), scope_applied: { from: true, to: true, dow: false, service: false } },
      isFetching: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    const { router } = renderAnalysis("/agencies/1/analysis/when?report=route_delay&dow=weekday", ["trend", "route_delay"]);
    const bar = () => within(screen.getByRole("region", { name: "What you're viewing" }));
    expect(bar().getByRole("button", { name: "Days weekdays Not used on this screen" })).toHaveClass("scope-bar__control--unused");

    // Switching to "trend" leaves its own answer still in flight: react-query
    // keeps the previous report's data on screen (`detail.data.report_type`
    // not yet "trend"), so this component's own `scopeApplied` goes `undefined`
    // for this render. The bar is not told anything changed, so it keeps
    // showing what it last knew rather than flashing every condition back on.
    useReport.mockReturnValue({
      data: { ...reportResponse("route_delay"), scope_applied: { from: true, to: true, dow: false, service: false } },
      isFetching: true,
      error: null,
      refetch: vi.fn(),
    } as never);
    await act(() => router.navigate("/agencies/1/analysis/when?report=trend"));
    expect(bar().queryByRole("button", { name: /^Days/ })).toBeNull();

    // Once "trend" answers for itself, the bar follows its own scope_applied.
    useReport.mockReturnValue({
      data: { ...reportResponse("trend"), scope_applied: { from: true, to: true, dow: true, service: true } },
      isFetching: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    await act(() => router.navigate("/agencies/1/analysis/when?report=trend&v=2"));
    expect(bar().getByRole("button", { name: /^Days/ })).toBeInTheDocument();
  });

  it("shows every condition once a new report fails, instead of the previous report's", async () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("trend"), reportMeta("route_delay")], isLoading: false, error: null, refetch: vi.fn() } as never);
    const useReport = vi.spyOn(hooks, "useReport").mockReturnValue({
      data: { ...reportResponse("route_delay"), scope_applied: { from: true, to: true, dow: false, service: false } },
      isFetching: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    const { router } = renderAnalysis("/agencies/1/analysis/when?report=route_delay&dow=weekday", ["trend", "route_delay"]);
    const bar = () => within(screen.getByRole("region", { name: "What you're viewing" }));
    expect(bar().getByRole("button", { name: "Days weekdays Not used on this screen" })).toHaveClass("scope-bar__control--unused");

    useReport.mockReturnValue({ data: undefined, isFetching: false, error: new Error("boom"), refetch: vi.fn() } as never);
    await act(() => router.navigate("/agencies/1/analysis/when?report=trend"));
    expect(bar().getByRole("button", { name: /^Days/ })).toBeInTheDocument();
  });

  it("lists only the report types it is given", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({
      data: [reportMeta("ranking"), reportMeta("trend"), reportMeta("route_delay"), reportMeta("dwell_run")],
      isLoading: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    vi.spyOn(hooks, "useReport").mockReturnValue({ data: undefined, isFetching: false, error: null, refetch: vi.fn() } as never);
    renderAnalysis("/agencies/1/analysis/when", WHEN_TYPES);
    expect(screen.getAllByRole("radio").map((radio) => radio.textContent)).toEqual([
      "Trend",
      "Delay by route",
      "Route forecast",
    ]);
  });

  it("falls back to its first report when the report param belongs to another screen", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({
      data: [reportMeta("route_delay"), reportMeta("compare_ranking")],
      isLoading: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    const useReport = vi.spyOn(hooks, "useReport").mockReturnValue({ data: undefined, isFetching: false, error: null, refetch: vi.fn() } as never);
    renderAnalysis("/agencies/1/analysis/when?report=dwell_run", ["route_delay", "compare_ranking"]);
    expect(screen.getByRole("radio", { name: "Delay by route" })).toBeChecked();
    expect(useReport.mock.calls.at(-1)?.[1]).toBe("route_delay");
  });

  it.each([
    ["trend", "Trend"],
    ["route_delay", "Delay by route"],
    ["route_forecast", "Route forecast"],
  ])(
    "an existing ?report=%s link opens that report in the segmented row",
    (report, label) => {
      mockSupportHooks();
      vi.spyOn(hooks, "useReports").mockReturnValue({
        data: [reportMeta("trend"), reportMeta("route_delay")],
        isLoading: false,
        error: null,
        refetch: vi.fn(),
      } as never);
      const useReport = vi.spyOn(hooks, "useReport").mockReturnValue({ data: undefined, isFetching: false, error: null, refetch: vi.fn() } as never);
      renderAnalysis(`/agencies/1/analysis/when?report=${report}&routes=50`, WHEN_TYPES);
      expect(screen.getByRole("radio", { name: label })).toBeChecked();
      expect(screen.getAllByRole("radio", { checked: true })).toHaveLength(1);
      if (report !== "route_forecast") expect(useReport.mock.calls.at(-1)?.[1]).toBe(report);
    },
  );

  it("selecting a report sets the report param, keeps the filters, and adds a history entry", async () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({
      data: [reportMeta("trend"), reportMeta("route_delay")],
      isLoading: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    vi.spyOn(hooks, "useReport").mockReturnValue({ data: undefined, isFetching: false, error: null, refetch: vi.fn() } as never);
    const { router } = renderAnalysis("/agencies/1/analysis/when?routes=50", WHEN_TYPES);
    await userEvent.click(screen.getByRole("radio", { name: "Delay by route" }));
    const params = new URLSearchParams(router.state.location.search);
    expect(params.get("report")).toBe("route_delay");
    expect(params.get("routes")).toBe("50");
    expect(router.state.historyAction).toBe("PUSH");
  });

  it("shows the no-data empty state when the selected report has no rows", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({
      data: [reportMeta("ranking")],
      isLoading: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    vi.spyOn(hooks, "useReport").mockReturnValue({
      data: reportResponse("ranking"),
      isFetching: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    renderAnalysis("/agencies/1/analysis/rider?report=ranking");
    expect(screen.getByText("No matching data")).toBeInTheDocument();
  });

  it("downloads a report's CSV from the API's origin", () => {
    vi.stubEnv("VITE_API_BASE_URL", "https://api.example.test");
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("ranking")], isLoading: false, error: null, refetch: vi.fn() } as never);
    const ranking = { ...reportResponse("ranking"), rows: [["39061", "平日", 5.2, 3.1, 8.4, 120]] } as ReportResponse; // i18n-ignore: GTFS service name
    vi.spyOn(hooks, "useReport").mockReturnValue({ data: ranking, isFetching: false, error: null, refetch: vi.fn() } as never);
    renderAnalysis("/agencies/1/analysis/rider?report=ranking");
    const csvLink = screen.getAllByRole("link").find((a) => a.getAttribute("href")?.includes("format=csv"));
    expect(csvLink?.getAttribute("href")).toMatch(/^https:\/\/api\.example\.test\/api\/1\/reports\/ranking\?/);
    expect(csvLink?.getAttribute("href")).toMatch(/[?&]lang=en(&|$)/);
  });

  it("keeps a report's raw rows for admins, out of everyone else's way", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("ranking")], isLoading: false, error: null, refetch: vi.fn() } as never);
    const ranking = { ...reportResponse("ranking"), rows: [["39061", "平日", 5.2, 3.1, 8.4, 120]] } as ReportResponse; // i18n-ignore: GTFS service name
    vi.spyOn(hooks, "useReport").mockReturnValue({ data: ranking, isFetching: false, error: null, refetch: vi.fn() } as never);
    const isAdmin = vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(false);
    renderAnalysis("/agencies/1/analysis/rider?report=ranking");
    expect(screen.queryByText(/Raw \(/)).not.toBeInTheDocument();
    cleanup();
    isAdmin.mockReturnValue(true);
    renderAnalysis("/agencies/1/analysis/rider?report=ranking");
    expect(screen.getByText("Raw (1 row)")).toBeInTheDocument();
  });

  it("draws the trend's annotations for the one route in scope, and lets only an admin write a note from a day", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("trend")], isLoading: false, error: null, refetch: vi.fn() } as never);
    const days = ["2026-08-05", "2026-08-06", "2026-08-07"].map((date) => ({ date, avg_min: 2, samples: 40, top_offenders: [] }));
    const rows: TrendPayload[] = [{ days, hourly: [], dow_band: { grid: [], worst: null } }];
    vi.spyOn(hooks, "useReport").mockReturnValue({ data: { ...reportResponse("trend"), rows } as ReportResponse, isFetching: false, error: null, refetch: vi.fn() } as never);
    const annotations = vi.spyOn(annotationsApi, "useAnnotations").mockReturnValue({
      data: {
        annotations: [{ kind: "holiday", start_date: "2026-08-06", end_date: "2026-08-06", scope: "agency", scope_id: null, title: "祝日", body: null, value: null, id: null }],
        from_date: "2026-08-05",
        to_date: "2026-08-07",
        thresholds: { heavy_rain_mm: 20, feed_gap_share: 0.5 },
        weather_attribution: null,
        failed_kinds: [],
      },
    } as never);
    const isAdmin = vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(false);
    const path = "/agencies/1/analysis/when?report=trend&from=2026-08-05&to=2026-08-07&routes=R1";
    renderAnalysis(path, ["trend"]);
    expect(annotations).toHaveBeenLastCalledWith(1, "2026-08-05", "2026-08-07", "R1");
    expect(screen.getByRole("checkbox", { name: "Public holiday" })).toBeChecked();
    expect(screen.queryByText(/click a day to add a note/)).toBeNull();
    fireEvent.keyDown(screen.getByRole("slider"), { key: "Enter" });
    expect(screen.queryByTestId("annotation-note-panel")).toBeNull();
    cleanup();
    isAdmin.mockReturnValue(true);
    renderAnalysis(path, ["trend"]);
    fireEvent.keyDown(screen.getByRole("slider"), { key: "ArrowRight" });
    fireEvent.keyDown(screen.getByRole("slider"), { key: "Enter" });
    expect(screen.getByTestId("annotation-note-panel").getAttribute("aria-label")).toBe("Notes for Aug 6, 2026");
    expect(screen.getByRole("button", { name: "Add note" })).toBeInTheDocument();
  });

  it("says calmly when the chart's marks could not be read, in whole or in part", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("trend")], isLoading: false, error: null, refetch: vi.fn() } as never);
    const days = ["2026-08-05", "2026-08-06"].map((date) => ({ date, avg_min: 2, samples: 40, top_offenders: [] }));
    const rows: TrendPayload[] = [{ days, hourly: [], dow_band: { grid: [], worst: null } }];
    vi.spyOn(hooks, "useReport").mockReturnValue({ data: { ...reportResponse("trend"), rows } as ReportResponse, isFetching: false, error: null, refetch: vi.fn() } as never);
    vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(false);
    const annotations = vi.spyOn(annotationsApi, "useAnnotations").mockReturnValue({
      data: {
        annotations: [],
        from_date: "2026-08-05",
        to_date: "2026-08-06",
        thresholds: { heavy_rain_mm: 20, feed_gap_share: 0.5 },
        weather_attribution: null,
        failed_kinds: ["weather_extreme", "note"],
      },
      error: null,
    } as never);
    const path = "/agencies/1/analysis/when?report=trend&from=2026-08-05&to=2026-08-06";
    renderAnalysis(path, ["trend"]);
    expect(screen.getByTestId("annotations-unavailable")).toHaveTextContent("Some marks could not be read just now and are not shown: Heavy rain, Note.");
    vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(true);
    cleanup();
    renderAnalysis(path, ["trend"]);
    fireEvent.keyDown(screen.getByRole("slider"), { key: "ArrowRight" });
    fireEvent.keyDown(screen.getByRole("slider"), { key: "Enter" });
    expect(screen.getByTestId("annotation-note-panel")).toHaveTextContent("The notes are not available just now");
    expect(screen.queryByRole("button", { name: "Add note" })).toBeNull();
    vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(false);
    cleanup();
    annotations.mockReturnValue({ data: undefined, error: new Error("503") } as never);
    renderAnalysis(path, ["trend"]);
    expect(screen.getByTestId("annotations-unavailable")).toHaveTextContent(/could not be read just now; the figures are unaffected/);
    expect(screen.getByRole("img", { name: /daily/i })).toBeInTheDocument();
  });

  it("offers no note writing while the marks shown are still the previous scope's placeholder", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("trend")], isLoading: false, error: null, refetch: vi.fn() } as never);
    const days = ["2026-08-05", "2026-08-06"].map((date) => ({ date, avg_min: 2, samples: 40, top_offenders: [] }));
    const rows: TrendPayload[] = [{ days, hourly: [], dow_band: { grid: [], worst: null } }];
    vi.spyOn(hooks, "useReport").mockReturnValue({ data: { ...reportResponse("trend"), rows } as ReportResponse, isFetching: false, error: null, refetch: vi.fn() } as never);
    vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(true);
    vi.spyOn(annotationsApi, "useAnnotations").mockReturnValue({
      data: {
        annotations: [],
        from_date: "2026-07-01",
        to_date: "2026-07-31",
        thresholds: { heavy_rain_mm: 20, feed_gap_share: 0.5 },
        weather_attribution: null,
        failed_kinds: [],
      },
      error: null,
      isPlaceholderData: true,
    } as never);
    renderAnalysis("/agencies/1/analysis/when?report=trend&from=2026-08-05&to=2026-08-06", ["trend"]);
    fireEvent.keyDown(screen.getByRole("slider"), { key: "ArrowRight" });
    fireEvent.keyDown(screen.getByRole("slider"), { key: "Enter" });
    expect(screen.getByTestId("annotation-note-panel")).toHaveTextContent("The notes are not available just now");
    expect(screen.queryByRole("button", { name: "Add note" })).toBeNull();
  });

  it("says a one-day period has no trend instead of drawing a single dot", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("trend")], isLoading: false, error: null, refetch: vi.fn() } as never);
    const rows: TrendPayload[] = [
      { days: [{ date: "2026-09-28", avg_min: 8.3, samples: 40, top_offenders: [] }], hourly: [], dow_band: { grid: [], worst: null } },
    ];
    const trend = { ...reportResponse("trend"), rows } as ReportResponse;
    vi.spyOn(hooks, "useReport").mockReturnValue({ data: trend, isFetching: false, error: null, refetch: vi.fn() } as never);
    renderAnalysis("/agencies/1/analysis/when?report=trend&from=2026-09-28&to=2026-09-28", ["trend"]);
    expect(screen.getByText("A trend needs more than one day. Pick a longer period to see how delay moved from day to day.")).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: /daily/i })).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Trend" })).toBeInTheDocument();
    expect(screen.queryByTestId("trend-answer")).toBeNull();
    expect(within(screen.getByTestId("trend-basis")).getByTestId("definition-meta")).toBeInTheDocument();
  });

  it("opens the trend with its answer, the latest weekday and band with its basis, and puts the period and definitions under the charts", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("trend")], isLoading: false, error: null, refetch: vi.fn() } as never);
    const rows: TrendPayload[] = [
      {
        days: [],
        hourly: [
          { date: "2026-10-07", hour: 7, avg_min: 3.2, samples: 300 },
          { date: "2026-10-14", hour: 8, avg_min: 3.9, samples: 200 },
          { date: "2026-10-08", hour: 7, avg_min: 1.1, samples: 100 },
        ],
        dow_band: { grid: [], worst: { dow: 3, band: "morning", expected_avg_min: 3.5, samples: 500, source: "baseline" } },
      },
    ];
    const ctx = { from: "2026-10-01", to: "2026-10-28", dow: "all", time_band: "all" };
    vi.spyOn(hooks, "useReport").mockReturnValue({ data: { ...reportResponse("trend"), rows, ctx } as ReportResponse, isFetching: false, error: null, refetch: vi.fn() } as never);
    renderAnalysis("/agencies/1/analysis/when?report=trend&from=2026-10-01&to=2026-10-28", ["trend"]);

    const answer = screen.getByTestId("trend-answer");
    expect(within(answer).getByRole("heading", { level: 2, name: "Latest on average: Wed Morning (5–9h)" })).toBeInTheDocument();
    expect(answer).toHaveTextContent("avg 3.5 min late");
    expect(answer).toHaveTextContent("Average of 500 observations over 2 days (Wed). Among weekday and time bands with enough observations, none ran later.");
    expect(screen.queryByRole("heading", { level: 2, name: "Trend" })).toBeNull();
    expect(screen.queryByText(/^Range:/)).toBeNull();

    const basis = screen.getByTestId("trend-basis");
    expect(basis).toHaveTextContent(/^Based on 600 observations on the 3 days with data in .+2026.*\./);
    expect(within(basis).getByTestId("definition-meta")).toBeInTheDocument();
    const surface = document.querySelector(".heat-surface-card")!;
    expect(surface.compareDocumentPosition(basis) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(answer.compareDocumentPosition(surface) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("reads the answer's period from the response still on screen while a narrower one loads", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("trend")], isLoading: false, error: null, refetch: vi.fn() } as never);
    const rows: TrendPayload[] = [
      {
        days: [],
        hourly: [{ date: "2026-10-07", hour: 7, avg_min: 3.2, samples: 300 }],
        dow_band: { grid: [], worst: { dow: 3, band: "morning", expected_avg_min: 3.5, samples: 300, source: "baseline" } },
      },
    ];
    const ctx = { from: "2026-10-01", to: "2026-10-28", dow: "all", time_band: "all" };
    vi.spyOn(hooks, "useReport").mockReturnValue({
      data: { ...reportResponse("trend"), rows, ctx } as ReportResponse,
      isFetching: true,
      isPlaceholderData: true,
      error: null,
      refetch: vi.fn(),
    } as never);
    renderAnalysis("/agencies/1/analysis/when?report=trend&from=2026-10-28&to=2026-10-28", ["trend"]);
    expect(within(screen.getByTestId("trend-answer")).getByRole("heading", { level: 2, name: "Latest on average: Wed Morning (5–9h)" })).toBeInTheDocument();
    expect(screen.queryByText("A trend needs more than one day. Pick a longer period to see how delay moved from day to day.")).toBeNull();
  });

  it("keeps the Trend heading when no weekday and band has enough data to name, and still dates the charts underneath", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("trend")], isLoading: false, error: null, refetch: vi.fn() } as never);
    const rows: TrendPayload[] = [{ days: [], hourly: [], dow_band: { grid: [], worst: null } }];
    const ctx = { from: "2026-10-01", to: "2026-10-28", dow: "all", time_band: "all" };
    vi.spyOn(hooks, "useReport").mockReturnValue({ data: { ...reportResponse("trend"), rows, ctx } as ReportResponse, isFetching: false, error: null, refetch: vi.fn() } as never);
    renderAnalysis("/agencies/1/analysis/when?report=trend&from=2026-10-01&to=2026-10-28", ["trend"]);
    expect(screen.getByRole("heading", { level: 2, name: "Trend" })).toBeInTheDocument();
    expect(screen.queryByTestId("trend-answer")).toBeNull();
    expect(screen.getByTestId("trend-basis")).toHaveTextContent(/^Range: /);
  });

  it("marks the clicked report as active in the URL-driven list, switching report-type selection", async () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({
      data: [reportMeta("ranking"), reportMeta("on_time")],
      isLoading: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    vi.spyOn(hooks, "useReport").mockReturnValue({ data: undefined, isFetching: false, error: null, refetch: vi.fn() } as never);
    renderAnalysis("/agencies/1/analysis/rider");

    const onTime = screen.getByRole("radio", { name: "On-time rate" });
    expect(onTime).not.toBeChecked();

    await userEvent.click(onTime);

    expect(onTime).toBeChecked();
    expect(screen.getByRole("radio", { name: "Delay ranking" })).not.toBeChecked();
    // The open report's description is the row's subtitle.
    expect(screen.getByText(/Share of departures inside the on-time threshold/)).toBeInTheDocument();
  });
});

function emptyReport(reportType: string): ReportResponse {
  return {
    report_type: reportType,
    rendered_at: "2026-09-01T00:00:00Z",
    text: "",
    rows: [],
    definition: {
      preset: null,
      early_tolerance_sec: null,
      late_tolerance_sec: null,
      early_departure_sec: null,
      exclusion_threshold_sec: 0,
      measurement_point: "departure",
      dedup_rule: "",
      method_version: "2026.11.0", source: "aggregates",
      built_at: null,
      value_basis: "feed_prediction",
      timetable_versions: null,
      source_mix: null,
    },
  } as ReportResponse;
}

function renderRecoveryTab(path: string, reportType = "ranking", reportTypes: readonly string[] = ["ranking"]) {
  vi.spyOn(hooks, "useReports").mockReturnValue({ data: [], isLoading: false, error: null } as never);
  vi.spyOn(hooks, "useReport").mockReturnValue({
    data: emptyReport(reportType),
    isPending: false,
    error: null,
    refetch: vi.fn(),
  } as never);
  vi.spyOn(hooks, "useAgencies").mockReturnValue({
    data: [{ agency_id: 8, agency_name: "A", feed_url: "", static_url: null, latest_data_date: "2026-05-01" }],
    isPending: false,
  } as never);
  vi.spyOn(hooks, "useRoutes").mockReturnValue({ data: [], isLoading: false } as never);
  renderWithProviders(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/agencies/:agencyId/analysis/:lens" element={<AnalysisTab reportTypes={reportTypes} />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("AnalysisTab empty state recoveries", () => {
  it("offers a jump-to-latest-data recovery for an empty ranking report", () => {
    renderRecoveryTab("/agencies/8/analysis/rider?report=ranking&from=2020-01-01&to=2020-01-07");
    expect(screen.getByRole("button", { name: "Jump to the latest data" })).toBeInTheDocument();
  });

  it("offers a clear-routes recovery when routes are scoped", () => {
    renderRecoveryTab("/agencies/8/analysis/rider?report=ranking&from=2020-01-01&to=2020-01-07&routes=A05");
    expect(screen.getByRole("button", { name: "Clear the route filter" })).toBeInTheDocument();
  });
});


describe("Why screen empty state recovery", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("offers the recovery only for the no-routes case, not the not_available/unsupported states", () => {
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [], isLoading: false, error: null } as never);
    vi.spyOn(hooks, "useAgencies").mockReturnValue({
      data: [{ agency_id: 8, agency_name: "A", feed_url: "", static_url: null, latest_data_date: "2026-05-01" }],
      isPending: false,
    } as never);
    vi.spyOn(hooks, "useRoutes").mockReturnValue({ data: [], isLoading: false } as never);
    vi.spyOn(hooks, "useReport").mockReturnValue({
      data: { ...emptyReport("dwell_run"), rows: [{ available: true, time_band_supported: true, routes: [] }] },
      isPending: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    renderWithProviders(
      <MemoryRouter initialEntries={["/agencies/8/analysis/why?report=dwell_run&from=2020-01-01&to=2020-01-07&routes=A05"]}>
        <Routes>
          <Route path="/agencies/:agencyId/analysis/:lens" element={<SingleReportScreen reportType="dwell_run" />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByRole("button", { name: "Clear the route filter" })).toBeInTheDocument();
  });
});

describe("Why screen route cap", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function SwitchAgency() {
    const navigate = useNavigate();
    return (
      <button type="button" onClick={() => navigate("/agencies/9/analysis/why?report=dwell_run&from=2020-01-01&to=2020-01-07")}>
        switch agency
      </button>
    );
  }

  it("lists dwell and running times one row per route, with no service column or note", async () => {
    const route = (route_code: string) => ({
      route_code,
      // The active service filter, the same on every row.
      service_type: "平日",
      dwell_samples: 1,
      dwell_avg_sec: 20,
      dwell_p50_sec: 18,
      dwell_p90_sec: 40,
      run_samples: 1,
      run_avg_sec: 90,
      run_p50_sec: 85,
      run_p90_sec: 130,
    });
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [], isLoading: false, error: null } as never);
    vi.spyOn(hooks, "useReport").mockReturnValue({
      data: {
        ...emptyReport("dwell_run"),
        rows: [{ available: true, time_band_supported: true, routes: [route("R1"), route("R2")] }],
      },
      isPending: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: [], isPending: false } as never);
    vi.spyOn(hooks, "useRoutes").mockReturnValue({ data: [], isLoading: false } as never);
    renderWithProviders(
      <MemoryRouter initialEntries={["/agencies/8/analysis/why?report=dwell_run&from=2020-01-01&to=2020-01-07&service=平日"]}>
        <Routes>
          <Route path="/agencies/:agencyId/analysis/:lens" element={<SingleReportScreen reportType="dwell_run" />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getAllByTestId("dwell-row")).toHaveLength(2);
    await userEvent.click(screen.getByRole("button", { name: "Table" }));
    const table = screen.getByRole("table");
    expect(within(table).getAllByText(/^Unnamed route \(ID R\d\)$/)).toHaveLength(2);
    expect(within(table).queryByRole("columnheader", { name: "Service" })).toBeNull();
    expect(within(table).queryByText("Weekday")).toBeNull();
    expect(screen.queryByText(/Service: the timetable the trip ran on/)).toBeNull();
  });

  it("keeps a raised cap across a refetch of the same report and re-caps when the agency changes", async () => {
    const user = userEvent.setup();
    // A fresh payload per call: every refetch hands back new objects even
    // when nothing in them changed.
    const dwellRun = () => ({
      data: {
        ...emptyReport("dwell_run"),
        rows: [
          {
            available: true,
            time_band_supported: true,
            routes: Array.from({ length: 250 }, (_, i) => ({
              route_code: `R${i + 1}`,
              service_type: null,
              dwell_samples: 1,
              dwell_avg_sec: null,
              dwell_p50_sec: null,
              dwell_p90_sec: null,
              run_samples: 1,
              run_avg_sec: null,
              run_p50_sec: null,
              run_p90_sec: null,
            })),
          },
        ],
      },
      isPending: false,
      error: null,
      refetch: vi.fn(),
    });
    let current = dwellRun();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [], isLoading: false, error: null } as never);
    vi.spyOn(hooks, "useReport").mockImplementation(() => current as never);
    vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: [], isPending: false } as never);
    vi.spyOn(hooks, "useRoutes").mockReturnValue({ data: [], isLoading: false } as never);
    const ui = () => (
      <MemoryRouter initialEntries={["/agencies/8/analysis/why?report=dwell_run&from=2020-01-01&to=2020-01-07"]}>
        <SwitchAgency />
        <Routes>
          <Route path="/agencies/:agencyId/analysis/:lens" element={<SingleReportScreen reportType="dwell_run" />} />
        </Routes>
      </MemoryRouter>
    );
    const routeCells = () => screen.getAllByText(/^ID R\d+$/);

    const { rerender } = renderWithProviders(ui());
    expect(routeCells()).toHaveLength(200);
    await user.click(screen.getByRole("button", { name: "Show 50 more" }));
    expect(routeCells()).toHaveLength(250);

    current = dwellRun();
    rerender(ui());
    expect(routeCells()).toHaveLength(250);

    await user.click(screen.getByRole("button", { name: "switch agency" }));
    expect(routeCells()).toHaveLength(200);
    // The cap is 200 rows, so proving it renders a few hundred table rows
    // four times; on a loaded machine that alone outlasts the default timeout.
  }, 45_000);
});

describe("AnalysisTab evidence panels", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function show(path: string, reportType: ReportType, rows: unknown[]) {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta(reportType)], isLoading: false, error: null, refetch: vi.fn() } as never);
    vi.spyOn(hooks, "useReport").mockReturnValue({
      data: { ...reportResponse(reportType), rows },
      isFetching: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    renderAnalysis(path, [reportType]);
  }

  it("puts the rain and long-gap panels beside dwell vs run in Why", () => {
    show("/agencies/1/analysis/why", "dwell_run", [{ available: true, time_band_supported: true, routes: [] }]);
    expect(screen.getByText("weather-panel")).toBeInTheDocument();
    expect(screen.getByText("headway-panel")).toBeInTheDocument();
    expect(screen.queryByText("standards-panel")).toBeNull();
  });

  it("draws compare_ranking as dumbbells rather than a table", () => {
    show("/agencies/1/analysis/rider", "compare_ranking", [["3", 3.4, 2.7, 0.7, 0.7], ["12", 3.8, 3.1, 0.7, 0.7]]);
    expect(screen.getAllByTestId("compare-row")).toHaveLength(2);
    expect(screen.queryByRole("table")).toBeNull();
  });
});

describe("AnalysisTab route list coverage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function routeDelayResponse(overrides: Record<string, unknown> = {}): ReportResponse {
    return {
      ...reportResponse("route_delay"),
      rows: [
        ["39061", null, 5.2, 4.8, 9.1, 120],
        ["39062", null, 4.0, 3.6, 7.2, 110],
      ],
      ...overrides,
    } as ReportResponse;
  }

  function setup(path: string, response: ReportResponse, reportTypes: readonly string[] = ["route_delay"]) {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({
      data: reportTypes.map((type) => reportMeta(type as ReportType)),
      isLoading: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    const useReport = vi
      .spyOn(hooks, "useReport")
      .mockReturnValue({ data: response, isFetching: false, error: null, refetch: vi.fn() } as never);
    const { router } = renderAnalysis(path, reportTypes);
    return { useReport, router };
  }

  it("says how many retired route codes a list left out, and keeps them on request", async () => {
    const { useReport, router } = setup("/agencies/1/analysis/when?report=route_delay", routeDelayResponse({ retired_rows: 2 }));
    const toggle = screen.getByRole("checkbox", { name: "Include 2 route codes the current timetable no longer runs" });
    expect(useReport.mock.calls.at(-1)?.[3]).toMatchObject({ includeRetired: false });
    await userEvent.click(toggle);
    expect(new URLSearchParams(router.state.location.search).get("retired")).toBe("1");
    expect(useReport.mock.calls.at(-1)?.[3]).toMatchObject({ includeRetired: true });
  });

  it("offers no retired-route toggle when a list left none out", () => {
    setup("/agencies/1/analysis/when?report=route_delay", routeDelayResponse({ retired_rows: 0 }));
    expect(screen.queryByRole("checkbox", { name: /no longer runs/ })).not.toBeInTheDocument();
  });

  it("exports the retired route codes when the table shows them", () => {
    setup("/agencies/1/analysis/when?report=route_delay&retired=1", routeDelayResponse({ retired_rows: 1 }));
    // One code reads in the singular, and the count holds while they are kept.
    expect(screen.getByRole("checkbox", { name: "Include 1 route code the current timetable no longer runs" })).toBeChecked();
    expect(screen.getByRole("link", { name: /CSV/ }).getAttribute("href")).toMatch(/[?&]include_retired=1(&|$)/);
  });

  it("says how many zero-delay routes a list left out, and keeps them on request", async () => {
    const { useReport, router } = setup(
      "/agencies/1/analysis/when?report=route_delay",
      routeDelayResponse({ retired_rows: 0, zero_delay_rows: 2 }),
    );
    const toggle = screen.getByRole("checkbox", { name: "Include 2 routes whose feeds always report zero delay" });
    expect(useReport.mock.calls.at(-1)?.[3]).toMatchObject({ includeZeroDelay: false });
    await userEvent.click(toggle);
    expect(new URLSearchParams(router.state.location.search).get("zero_delay")).toBe("1");
    expect(useReport.mock.calls.at(-1)?.[3]).toMatchObject({ includeZeroDelay: true, includeRetired: false });
  });

  it("names its standalone CSV link Download CSV", () => {
    setup("/agencies/1/analysis/when?report=route_delay", routeDelayResponse());
    expect(screen.getByRole("link", { name: "Download CSV" })).toBeInTheDocument();
  });

  it("switches the route delay list between all days, weekdays and weekends with one row of chips", async () => {
    const { useReport, router } = setup("/agencies/1/analysis/when?report=route_delay", routeDelayResponse());
    const chips = within(screen.getByRole("radiogroup", { name: "Timetable type" }));
    expect(chips.getAllByRole("radio").map((radio) => radio.textContent)).toEqual([
      "All services",
      "Weekday",
      "Weekend/Holiday",
    ]);
    expect(chips.getByRole("radio", { name: "All services" })).toBeChecked();
    await userEvent.click(chips.getByRole("radio", { name: "Weekend/Holiday" }));
    expect(new URLSearchParams(router.state.location.search).get("service")).toBe("土日祝");
    expect(useReport.mock.calls.at(-1)?.[2]).toMatchObject({ service: "土日祝" });
    await userEvent.click(chips.getByRole("radio", { name: "All services" }));
    expect(new URLSearchParams(router.state.location.search).has("service")).toBe(false);
  });

  it("folds the route delay list back to its slowest band when another timetable chip is chosen", async () => {
    setup("/agencies/1/analysis/when?report=route_delay", routeDelayResponse());
    const folds = () => [...document.querySelectorAll<HTMLDetailsElement>("details.route-delay-group")];
    expect(folds().map((d) => d.open)).toEqual([true, false]);
    folds()[1].open = true;
    const chips = within(screen.getByRole("radiogroup", { name: "Timetable type" }));
    await userEvent.click(chips.getByRole("radio", { name: "Weekday" }));
    expect(folds().map((d) => d.open)).toEqual([true, false]);
  });

  it("checks no timetable chip when the bar holds a timetable the chips do not offer", () => {
    setup(`/agencies/1/analysis/when?report=route_delay&service=${encodeURIComponent("土曜")}`, routeDelayResponse());
    const chips = within(screen.getByRole("radiogroup", { name: "Timetable type" }));
    expect(chips.queryByRole("radio", { checked: true })).toBeNull();
  });

  it("keeps the timetable chips on an empty route delay list, so the reader can switch back", () => {
    setup(
      `/agencies/1/analysis/when?report=route_delay&service=${encodeURIComponent("土日祝")}`,
      routeDelayResponse({ rows: [] }),
    );
    expect(screen.getByText("No matching data")).toBeInTheDocument();
    const chips = within(screen.getByRole("radiogroup", { name: "Timetable type" }));
    expect(chips.getByRole("radio", { name: "Weekend/Holiday" })).toBeChecked();
  });

  it("offers the timetable chips on the route delay list alone", () => {
    const rows = [["3", 3.4, 2.7, 0.7, 0.7]];
    setup(
      "/agencies/1/analysis/rider?report=compare_ranking",
      { ...reportResponse("compare_ranking"), rows } as ReportResponse,
      ["compare_ranking"],
    );
    expect(screen.queryByRole("radiogroup", { name: "Timetable type" })).toBeNull();
  });

  it("offers no sort, order or observation floor: those belong to the Routes table", () => {
    const { useReport } = setup("/agencies/1/analysis/when?report=route_delay&sparse=1&order=best", routeDelayResponse());
    expect(screen.getAllByRole("radiogroup").map((group) => group.getAttribute("aria-label"))).toEqual([
      "Reports",
      "Timetable type",
    ]);
    expect(screen.queryByRole("checkbox", { name: /observed fewer than/ })).not.toBeInTheDocument();
    expect(useReport.mock.calls.at(-1)?.[3]).toEqual({ includeRetired: false, includeZeroDelay: false });
    expect(screen.getByRole("link", { name: /CSV/ }).getAttribute("href") ?? "").not.toMatch(/include_sparse|order=/);
  });

  it("says when the compare list stops short of every compared route, with no longer list to offer", () => {
    const rows = [["3", 3.4, 2.7, 0.7, 0.7], ["12", 3.8, 3.1, 0.7, 0.7]];
    setup(
      "/agencies/1/analysis/rider?report=compare_ranking",
      { ...reportResponse("compare_ranking"), rows, rows_total: 812 } as ReportResponse,
      ["compare_ranking"],
    );
    expect(screen.getAllByTestId("compare-row")).toHaveLength(2);
    expect(screen.getByText("Showing 2 of 812")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Show all" })).not.toBeInTheDocument();
  });

  it("states no count when the compare list holds every compared route", () => {
    const rows = [["3", 3.4, 2.7, 0.7, 0.7]];
    setup(
      "/agencies/1/analysis/rider?report=compare_ranking",
      { ...reportResponse("compare_ranking"), rows, rows_total: 1 } as ReportResponse,
      ["compare_ranking"],
    );
    expect(screen.queryByText(/^Showing/)).not.toBeInTheDocument();
  });

  it("answers the compare question in its heading and splits the routes above the list", () => {
    const rows = [["3", 3.4, 2.7, 0.7, 0.7, 120, 80]];
    const compare_summary = {
      weekday_avg_min: 2.04,
      weekend_avg_min: 2.36,
      weekday_samples: 900,
      weekend_samples: 300,
      weekday_days: 20,
      weekend_days: 8,
      routes: 1,
      weekday_later: 1,
      weekend_later: 0,
      even: 0,
    };
    setup(
      "/agencies/1/analysis/rider?report=compare_ranking",
      { ...reportResponse("compare_ranking"), rows, rows_total: 1, compare_summary } as ReportResponse,
      ["compare_ranking"],
    );
    const answer = screen.getByTestId("compare-answer");
    expect(within(answer).getByRole("heading", { level: 2, name: "Average delay, weekday vs weekend/holiday" })).toBeInTheDocument();
    const breakdown = screen.getByTestId("compare-breakdown");
    expect(breakdown.compareDocumentPosition(screen.getAllByTestId("compare-row")[0]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("keeps the report's own heading and no split when the response carries no compare summary", () => {
    const rows = [["3", 3.4, 2.7, 0.7, 0.7]];
    setup(
      "/agencies/1/analysis/rider?report=compare_ranking",
      { ...reportResponse("compare_ranking"), rows, rows_total: 1, compare_summary: null } as ReportResponse,
      ["compare_ranking"],
    );
    expect(screen.queryByTestId("compare-answer")).toBeNull();
    expect(screen.queryByTestId("compare-breakdown")).toBeNull();
    expect(screen.getAllByRole("heading", { level: 2 }).length).toBeGreaterThan(0);
  });

  it("asks for the API's longest compare list, since the bars re-rank it by period rather than by gap", () => {
    const { useReport } = setup("/agencies/1/analysis/rider?report=compare_ranking", reportResponse("compare_ranking"), ["compare_ranking"]);
    expect(useReport.mock.calls.at(-1)?.[3]).toEqual({ limit: 500, includeRetired: false, includeZeroDelay: false });
    const href = screen.getByRole("link", { name: /CSV/ }).getAttribute("href") ?? "";
    expect(href).toMatch(/[?&]limit=500(&|$)/);
    expect(href).not.toContain("include_sparse");
  });
});

describe("Why screen without arrival times", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function showUnavailableDwellRun() {
    mockSupportHooks();
    vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: [], isPending: false } as never);
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("dwell_run")], isLoading: false, error: null, refetch: vi.fn() } as never);
    vi.spyOn(hooks, "useReport").mockReturnValue({
      data: {
        ...emptyReport("dwell_run"),
        rows: [
          {
            available: false,
            time_band_supported: true,
            routes: [],
            unavailable_reason: "probe_expired",
            last_checked: "2026-09-11",
          },
        ],
      },
      isFetching: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    return renderSingleReport("/agencies/1/analysis/why?report=dwell_run&from=2026-09-01&to=2026-09-07", "dwell_run");
  }

  it("says why the split can't be shown and where to look instead", async () => {
    const { router } = showUnavailableDwellRun();
    const dwell = within(screen.getByRole("region", { name: "Analyses not shown" })).getByRole("listitem", {
      name: "Dwell/running time",
    });
    expect(within(dwell).getByText("Needs re-check")).toBeInTheDocument();
    expect(within(dwell).getByText(/re-checked \(last checked Sep 11, 2026\)/)).toBeInTheDocument();
    expect(screen.queryByText(/departures only/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "See when delay happens" }));
    expect(router.state.location.pathname).toBe("/agencies/1/time");
    expect(new URLSearchParams(router.state.location.search).get("from")).toBe("2026-09-01");
  });

  it("points to the weekday and weekend/holiday comparison too", async () => {
    const { router } = showUnavailableDwellRun();
    await userEvent.click(screen.getByRole("button", { name: "Compare weekdays with weekends and holidays" }));
    expect(router.state.location.pathname).toBe("/agencies/1/compare");
    expect(new URLSearchParams(router.state.location.search).has("report")).toBe(false);
  });

  it("offers no CSV of a split it can't make", () => {
    showUnavailableDwellRun();
    expect(screen.queryByRole("link", { name: /CSV/ })).not.toBeInTheDocument();
  });
});

describe("Why screen under a time of day", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function showWhy(query: string) {
    mockSupportHooks();
    const route = { route_code: "R1", service_type: null, dwell_samples: 400, dwell_avg_sec: 20, dwell_p50_sec: 18, dwell_p90_sec: 40, run_samples: 400, run_avg_sec: 90, run_p50_sec: 85, run_p90_sec: 130 };
    const useReport = vi.spyOn(hooks, "useReport").mockReturnValue({
      data: { ...emptyReport("dwell_run"), rows: [{ available: true, time_band_supported: true, routes: [route] }] },
      isFetching: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    const rendered = renderSingleReport(`/agencies/1/analysis/why?from=2026-09-01&to=2026-09-07&${query}`, "dwell_run");
    return { useReport, ...rendered };
  }

  it.each(["time_band=morning", "hour=7-9"])("asks for and exports the whole day under %s", (query) => {
    const { useReport } = showWhy(query);
    expect(useReport.mock.calls.at(-1)?.[2]).toMatchObject({ time_band: "all", hour: null, from: "2026-09-01" });
    const csv = new URL(screen.getByRole("link", { name: /CSV/ }).getAttribute("href")!, "http://localhost");
    expect(csv.searchParams.has("time_band")).toBe(false);
    expect(csv.searchParams.has("hour")).toBe(false);
  });

  it("shows the time fixed at the whole day on the scope bar, with the reason beneath", async () => {
    const { router } = showWhy("time_band=morning");
    const time = screen.getByRole("button", { name: "Time All day" });
    expect(time).toHaveAttribute("aria-disabled", "true");
    expect(time).toHaveAccessibleDescription("These analyses can't be split by time of day, so they cover the whole day.");
    await userEvent.click(time);
    expect(new URLSearchParams(router.state.location.search).get("time_band")).toBe("morning");
  });
});

describe("Compare by day types", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows the days fixed at all days with the reason beneath, and asks for the report without a days filter", async () => {
    mockSupportHooks();
    const useReport = vi.spyOn(hooks, "useReport").mockReturnValue({
      data: { ...reportResponse("compare_ranking"), scope_applied: { from: true, to: true, dow: false, service: false } },
      isFetching: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    const { router } = renderSingleReport("/agencies/1/analysis/compare?from=2026-09-01&to=2026-09-07&dow=weekday", "compare_ranking");
    expect(useReport.mock.calls.at(-1)?.[2]).toMatchObject({ dow: "all", from: "2026-09-01" });
    const csv = new URL(screen.getByRole("link", { name: /CSV/ }).getAttribute("href")!, "http://localhost");
    expect(csv.searchParams.has("dow")).toBe(false);
    const days = screen.getByRole("button", { name: "Days All" });
    expect(days).toHaveAttribute("aria-disabled", "true");
    expect(days).toHaveAccessibleDescription("This page sets weekdays beside weekends and holidays, so it does not use the days condition.");
    await userEvent.click(days);
    expect(new URLSearchParams(router.state.location.search).get("dow")).toBe("weekday");
  });
});

describe("AnalysisTab council report", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  const ALL_SIX = { from: true, to: true, dow: true, time_band: true, service: true, routes: true };
  const DATES_ONLY = { from: true, to: true, dow: false, time_band: false, service: false, routes: false };

  function showCouncil(routes: string[] = [], extra: Record<string, unknown> = {}) {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("council_summary")], isLoading: false, error: null, refetch: vi.fn() } as never);
    vi.spyOn(hooks, "useReport").mockReturnValue({
      data: {
        ...reportResponse("council_summary"),
        rows: [[22.6, 2.5, 540357, 2130, 2100, 98.6, 4.2]],
        definition: { ...DEFINITION, early_departure_sec: 60 },
        text: "Aomori, 9/1 – 9/28\nOn time 22.6%, average delay 2.5 min.\n* On time means within 1 min.",
        ctx: { from: "2026-09-01", to: "2026-09-28", dow: "all", time_band: "all", service: "all", routes },
        scope_applied: ALL_SIX,
        delivered_scope_applied: DATES_ONLY,
        covered_days: 28,
        window_days: 28,
        delivered_missing: null,
        ...extra,
      },
      isFetching: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    return renderAnalysis("/agencies/1/analysis/reports?report=council_summary", ["council_summary"]);
  }

  it("lets an admin freeze the council report it shows, and no one else", async () => {
    const isAdmin = vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(false);
    const create = vi.spyOn(snapshots, "createSnapshot").mockReturnValue(new Promise(() => {}));
    showCouncil();
    await userEvent.click(screen.getByRole("button", { name: "Export" }));
    expect(screen.queryByRole("menuitem", { name: "Create snapshot" })).toBeNull();
    cleanup();
    isAdmin.mockReturnValue(true);
    showCouncil();
    await userEvent.click(screen.getByRole("button", { name: "Export" }));
    expect(screen.queryByRole("menuitem", { name: /print/i })).toBeNull();
    await userEvent.click(screen.getByRole("menuitem", { name: "Create snapshot" }));
    const [, , scope, options] = vi.mocked(hooks.useReport).mock.calls.at(-1)!;
    expect(create).toHaveBeenCalledWith({
      screen: "council_report",
      agencyId: 1,
      query: hooks.reportQueryString(scope, options),
    });
  });

  it("offers everyone the council report as server-built Excel and PowerPoint files of the query it shows", async () => {
    vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(false);
    showCouncil();
    await userEvent.click(screen.getByRole("button", { name: "Export" }));
    const [, , scope, options] = vi.mocked(hooks.useReport).mock.calls.at(-1)!;
    const query = hooks.reportQueryString(scope, options);
    for (const [name, format] of [
      [/excel/i, "xlsx"],
      [/powerpoint/i, "pptx"],
    ] as const) {
      const href = screen.getByRole("menuitem", { name }).getAttribute("href") ?? "";
      expect(href).toContain(`/api/1/reports/council_summary?${query}&format=${format}&lang=`);
    }
  });

  it("lays the council report out as figures and prose, not a one-row table", () => {
    showCouncil();
    const figures = screen.getByRole("list", { name: "Headline figures" });
    expect(figures).toHaveTextContent("22.6%");
    expect(figures).toHaveTextContent("2.5 min");
    expect(figures).toHaveTextContent("540,357");
    expect(figures).toHaveTextContent("2,130");
    expect(screen.getByText("On time 22.6%, average delay 2.5 min.")).toBeInTheDocument();
    expect(screen.queryByRole("grid")).toBeNull();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("labels planned trips as the whole agency's only when a route filter narrows the on-time figures", () => {
    showCouncil();
    expect(screen.getByRole("list", { name: "Headline figures" })).not.toHaveTextContent("whole agency");
    cleanup();
    showCouncil(["R1"]);
    expect(screen.getByRole("list", { name: "Headline figures" })).toHaveTextContent("Planned trips (whole agency)");
  });

  function figure(label: string) {
    const list = screen.getByRole("list", { name: "Headline figures" });
    return within(list).getByText(label).closest("li")!;
  }

  it("shows the early-departure rate beside the on-time rate, naming its threshold", () => {
    showCouncil();
    const labels = [...screen.getByRole("list", { name: "Headline figures" }).querySelectorAll(".council-report__label")].map(
      (l) => l.textContent,
    );
    expect(labels.slice(0, 2)).toEqual(["On time", "Early departures (more than 1 min early)"]);
    expect(figure("Early departures (more than 1 min early)")).toHaveTextContent("4.2%");
  });

  it("names the observation count as stop-level observations, not departures", () => {
    showCouncil();
    expect(figure("Observations (stop level)")).toHaveTextContent("540,357");
    expect(screen.queryByText("Departures observed")).toBeNull();
  });

  it("says how many of the period's days the planned trips cover, in the agencies board's words", () => {
    showCouncil([], { rows: [[22.6, 2.5, 540357, 57887, null, null]], covered_days: 16, window_days: 30 });
    expect(figure("Planned trips")).toHaveTextContent("57,887");
    expect(figure("Planned trips")).toHaveTextContent("16/30 days a timetable plans");
    cleanup();
    showCouncil();
    expect(figure("Planned trips")).not.toHaveTextContent("days a timetable plans");
  });

  it("shows the service-delivered rate, or why it is missing in the agencies board's words", () => {
    showCouncil();
    expect(figure("Service delivered %")).toHaveTextContent("98.6%");
    cleanup();
    showCouncil([], { rows: [[22.6, 2.5, 540357, 2130, null, null]], delivered_missing: "feed_unverified" });
    expect(figure("Service delivered %")).toHaveTextContent("—");
    expect(figure("Service delivered %")).toHaveTextContent("the feed is not yet checked for cancellations");
    cleanup();
    showCouncil([], { rows: [[22.6, 2.5, 540357, 2130, null, null]], delivered_missing: "feed_reports_no_cancellations" });
    expect(figure("Service delivered %")).toHaveTextContent("—");
    expect(figure("Service delivered %")).toHaveTextContent("this feed doesn't report cancellations");
    expect(figure("Planned trips")).toHaveTextContent("2,130");
  });

  const COMPARABLE = {
    comparable: true,
    reason: null,
    coverage_pct: 90.0,
    observed_trips: 900,
    coverage_planned_trips: 1000,
    ci_low: 87.8,
    ci_high: 91.8,
    clamp_pct: 0.2,
    planned_trips: 1000,
    delivered_missing: null,
    thresholds: { min_coverage_pct: 70, max_ci_half_width_pp: 3, max_clamp_pct: 5 },
  };
  const COMPARISON = "Comparison with other operators";

  function value(label: string) {
    return figure(label).querySelector(".council-report__value")?.textContent;
  }

  it("says the agency can be compared with other operators when the agencies board would rank it", () => {
    showCouncil([], { comparability: COMPARABLE });
    expect(value(COMPARISON)).toBe("Comparable");
    expect(figure(COMPARISON).querySelector(".council-report__note")).toBeNull();
  });

  it("says why an agency can't be compared, in the agencies board's words", () => {
    showCouncil([], { comparability: { ...COMPARABLE, comparable: false, reason: "coverage_low", coverage_pct: 41.0 } });
    expect(value(COMPARISON)).toBe("Not comparable");
    expect(figure(COMPARISON)).toHaveTextContent("Observation coverage 41.0% (below 70%)");
    cleanup();
    showCouncil([], { comparability: { ...COMPARABLE, comparable: false, reason: "ci_wide", ci_low: 80.0, ci_high: 86.1 } });
    expect(figure(COMPARISON)).toHaveTextContent("On-time % interval ±3.1 points (wider than ±3)");
    cleanup();
    const unmatched = {
      ...COMPARABLE,
      comparable: false,
      reason: "coverage_unknown",
      coverage_pct: null,
      observed_trips: null,
      coverage_planned_trips: null,
      ci_low: null,
      ci_high: null,
      delivered_missing: "feed_cannot_report",
    };
    // The verdict's reason reads only the verdict's own plan figures, the
    // board's: the report's own fresh ones here say the plan was unreadable.
    showCouncil([], { comparability: unmatched, rows: [[22.6, 2.5, 540357, 0, null, null]], delivered_missing: "unreadable" });
    expect(value(COMPARISON)).toBe("Not comparable");
    expect(figure(COMPARISON)).toHaveTextContent("Observation coverage can't be measured (this feed's trips can't be matched to the timetable)");
  });

  it("states a basic-tier agency's tier for the delivered rate and the comparison, not a pipeline reason", () => {
    const basic = { agency_id: 1, agency_name: "Aomori", feed_url: "", static_url: null, latest_data_date: null, capability_tier: "basic" };
    const unmatched = {
      ...COMPARABLE,
      comparable: false,
      reason: "coverage_unknown",
      coverage_pct: null,
      observed_trips: null,
      coverage_planned_trips: null,
      ci_low: null,
      ci_high: null,
      delivered_missing: "feed_cannot_report",
    };
    vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: [basic] } as never);
    showCouncil([], { comparability: unmatched, rows: [[22.6, 2.5, 540357, 2130, null, null]], delivered_missing: "feed_cannot_report" });
    expect(figure("Service delivered %")).toHaveTextContent("not part of basic data");
    expect(figure("Service delivered %")).not.toHaveTextContent("cancellations");
    expect(figure(COMPARISON)).toHaveTextContent("Basic data: on-time only, so observation coverage can't be measured");
    expect(figure(COMPARISON)).not.toHaveTextContent("can't be matched to the timetable");
  });

  it("labels the comparison as the whole agency's when a filter narrows the on-time figures", () => {
    showCouncil(["R1"], { comparability: COMPARABLE });
    expect(value(`${COMPARISON} (whole agency)`)).toBe("Comparable");
  });

  it("shows no comparison tile for a response that carries no verdict", () => {
    showCouncil();
    expect(within(screen.getByRole("list", { name: "Headline figures" })).queryByText(COMPARISON)).toBeNull();
    cleanup();
    // The board could not be built, or does not list the agency yet.
    showCouncil([], { comparability: null });
    expect(within(screen.getByRole("list", { name: "Headline figures" })).queryByText(COMPARISON)).toBeNull();
  });

  it("keeps each figure on one line in a tile wide enough to hold it, so a phone never breaks a number in two", () => {
    const css = readFileSync(resolve(__dirname, "../components/analysis/CouncilSummaryBlock.css"), "utf8");
    expect(decl(ruleBody(css, ".council-report__value"), "white-space")).toBe("nowrap");
    // A ten-character figure at the tile's type size, plus its padding, fits
    // 200px; narrower than that the tiles stack instead of squeezing it.
    expect(decl(ruleBody(css, ".council-report__figures"), "grid-template-columns")).toBe(
      "repeat(auto-fit, minmax(min(100%, 200px), 1fr))",
    );
  });

  it("offers to print the report or save it as a PDF", async () => {
    const print = vi.spyOn(window, "print").mockImplementation(() => {});
    showCouncil();
    await userEvent.click(screen.getByRole("button", { name: "Print / Save as PDF" }));
    expect(print).toHaveBeenCalledOnce();
  });

  /** apiGet answering the council report's route grades with a month not
   *  yet issued; every other read stays pending. */
  function answerRouteGrades() {
    return vi.spyOn(client, "apiGet").mockImplementation(((path: string) =>
      path.includes("/report-cards/council")
        ? Promise.resolve({ state: "not_issued", month: "2026-08", issued: null, cards: [], definition: null, rules: null })
        : new Promise(() => {})) as never);
  }
  const gradeReads = (get: ReturnType<typeof answerRouteGrades>) =>
    get.mock.calls.map(([path]) => String(path)).filter((path) => path.includes("/report-cards/council"));

  it("lists an admin the routes' issued grades for the period the report resolved to", async () => {
    const get = answerRouteGrades();
    showCouncil();
    expect(await screen.findByText(/August 2026 is not issued yet/)).toBeInTheDocument();
    expect(gradeReads(get)).toEqual(["/api/1/report-cards/council?from=2026-09-01&to=2026-09-28"]);
  });

  it("shows a reader who is not an admin no route grades, and asks the server for none", async () => {
    const get = answerRouteGrades();
    // An admin's view loads the table first, so only the admin check stands
    // between the next reader and the read.
    showCouncil();
    await screen.findByText(/August 2026 is not issued yet/);
    cleanup();
    get.mockClear();
    vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(false);
    showCouncil();
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.queryByRole("heading", { name: /Route grades/ })).toBeNull();
    expect(gradeReads(get)).toEqual([]);
  });
});

describe("AnalysisTab council report print", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  /** The create an admin's print sends for this scope, shared with the
   *  backend test that reads the stored snapshot back (tests/api/test_snapshots.py). */
  const PRINT_FLOW: { search: string; body: { screen: string; query: Record<string, string> } } = JSON.parse(
    readFileSync(resolve(__dirname, "../../../tests/fixtures/council_print_snapshot.json"), "utf8"),
  );
  const ID = "AbCdEfGhIjKlMnOpQrStUv";
  const CREATED = {
    snapshot_id: ID,
    path: `/s/${ID}`,
    created_at: "2026-11-10T03:00:05Z",
    screen: "council_report",
    agency_id: 1,
    method_version: "2026.11.0",
  };
  const LINE = `Snapshot: ${window.location.origin}/s/${ID} (method 2026.11.0)`;

  function councilReport(onTime = 22.6): ReportResponse {
    return {
      ...reportResponse("council_summary"),
      rows: [[onTime, 2.5, 540357, 2130, 2100, 98.6, 4.2]],
      definition: { ...DEFINITION, early_departure_sec: 60 },
      text: `Aomori, 5/14\nOn time ${onTime}%, average delay 2.5 min.`,
      ctx: { from: "2026-05-14", to: "2026-05-14", dow: "all", time_band: "all", service: "all", routes: [] },
      scope_applied: { from: true, to: true },
      delivered_scope_applied: { from: true, to: true },
      covered_days: 1,
      window_days: 1,
      delivered_missing: null,
    } as ReportResponse;
  }

  /** The stored snapshot as its read hands it back: the response served a
   *  moment after the one on the page, its keys in another order. */
  function storedSnapshot(report: ReportResponse) {
    const later = Object.fromEntries(Object.entries({ ...report, rendered_at: "2026-11-10T03:00:04Z" }).reverse());
    return { snapshot_id: ID, payloads: { report: { ja: later, en: later } }, method_version: "2026.11.0" };
  }

  /** The council report on an agency page, with the print frame the app shell
   *  draws around it. */
  function showPrintable({ admin = true, report = councilReport(), placeholder = false } = {}) {
    vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(admin);
    mockSupportHooks();
    vi.spyOn(hooks, "useAgencies").mockReturnValue({
      data: [{ agency_id: 1, agency_name: "Aomori", feed_url: "http://example.com/feed.pb" }],
    } as never);
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("council_summary")], isLoading: false, error: null, refetch: vi.fn() } as never);
    const answer = (data: ReportResponse, isPlaceholderData = false) =>
      ({ data, isPlaceholderData, isFetching: false, error: null, refetch: vi.fn() }) as never;
    const useReport = vi.spyOn(hooks, "useReport").mockReturnValue(answer(report, placeholder));
    const router = createMemoryRouter(
      [
        {
          path: "/agencies/:agencyId/analysis/:lens",
          element: (
            <PrintFootProvider>
              <PrintFrame />
              <AnalysisTab reportTypes={["council_summary"]} />
            </PrintFootProvider>
          ),
        },
      ],
      { initialEntries: [`/agencies/1/analysis/reports?report=council_summary&${PRINT_FLOW.search}`] },
    );
    renderWithProviders(<RouterProvider router={router} />);
    return { router, answerWith: (data: ReportResponse) => useReport.mockReturnValue(answer(data)) };
  }

  /** window.print, recording what the printed footer said when it was called. */
  function printer() {
    const footers: string[] = [];
    const print = vi.spyOn(window, "print").mockImplementation(() => {
      footers.push(screen.getByTestId("print-frame-footer").textContent ?? "");
    });
    return { print, footers };
  }

  function answerSnapshotReads(snapshot: unknown) {
    return vi
      .spyOn(client, "apiGet")
      .mockImplementation((path: string) => (path.startsWith("/api/snapshots/") ? Promise.resolve(snapshot) : new Promise(() => {})) as never);
  }

  const printButton = () => screen.getByRole("button", { name: "Print / Save as PDF" });

  it("stores an admin's printed figures first, then prints the snapshot's link and method in the footer", async () => {
    const post = vi.spyOn(client, "apiPost").mockResolvedValue(CREATED);
    const get = answerSnapshotReads(storedSnapshot(councilReport()));
    const { print, footers } = printer();
    showPrintable();
    await userEvent.click(printButton());
    await waitFor(() => expect(print).toHaveBeenCalledOnce());
    expect(post).toHaveBeenCalledOnce();
    expect(post).toHaveBeenCalledWith("/api/admin/snapshots", { ...PRINT_FLOW.body, agency_id: 1 }, expect.anything());
    expect(get).toHaveBeenCalledWith(`/api/snapshots/${ID}`, expect.anything());
    expect(footers[0]).toContain(LINE);
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent("The printed page carries this snapshot's link at its foot");
    expect(within(status).getByRole("link")).toHaveAttribute("href", `${window.location.origin}/s/${ID}`);
  });

  it("prints anyway, without a link, when the snapshot can't be taken, and says so calmly", async () => {
    vi.spyOn(client, "apiPost").mockRejectedValue(new ApiError(409, "the aggregates changed"));
    const { print, footers } = printer();
    showPrintable();
    await userEvent.click(printButton());
    await waitFor(() => expect(print).toHaveBeenCalledOnce());
    expect(footers[0]).not.toContain("Snapshot:");
    expect(screen.getByRole("status")).toHaveTextContent("Printed without a snapshot link, as one couldn't be prepared.");
  });

  it("prints without a link when the stored figures are not the ones on the page", async () => {
    vi.spyOn(client, "apiPost").mockResolvedValue(CREATED);
    answerSnapshotReads(storedSnapshot(councilReport(30.1)));
    const { print, footers } = printer();
    showPrintable();
    await userEvent.click(printButton());
    await waitFor(() => expect(print).toHaveBeenCalledOnce());
    expect(footers[0]).not.toContain("Snapshot:");
    expect(screen.getByRole("status")).toHaveTextContent("the figures were updated after this page opened");
  });

  it("leaves a reader's print as it is: no snapshot and no note", async () => {
    const post = vi.spyOn(client, "apiPost");
    const { print, footers } = printer();
    showPrintable({ admin: false });
    await userEvent.click(printButton());
    expect(print).toHaveBeenCalledOnce();
    expect(post).not.toHaveBeenCalled();
    expect(footers[0]).not.toContain("Snapshot:");
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("prints figures still held over from another scope without a snapshot of either", async () => {
    const post = vi.spyOn(client, "apiPost");
    const { print } = printer();
    showPrintable({ placeholder: true });
    await userEvent.click(printButton());
    expect(print).toHaveBeenCalledOnce();
    expect(post).not.toHaveBeenCalled();
  });

  it("takes one snapshot per print, never another for a second click or a repaint", async () => {
    const post = vi.spyOn(client, "apiPost").mockReturnValue(new Promise(() => {}));
    const { print } = printer();
    const { router } = showPrintable();
    await userEvent.click(printButton());
    expect(screen.getByRole("status")).toHaveTextContent("Creating a snapshot for the printed page");
    expect(printButton()).toBeDisabled();
    await userEvent.click(printButton());
    await act(() => router.navigate(`/agencies/1/analysis/reports?report=council_summary&${PRINT_FLOW.search}&raw=1`));
    expect(post).toHaveBeenCalledOnce();
    expect(print).not.toHaveBeenCalled();
  });

  it("keeps the link in the footer only while the page shows the figures it was printed with", async () => {
    vi.spyOn(client, "apiPost").mockResolvedValue(CREATED);
    const shown = councilReport();
    answerSnapshotReads(storedSnapshot(shown));
    const { print } = printer();
    const { router, answerWith } = showPrintable({ report: shown });
    await userEvent.click(printButton());
    await waitFor(() => expect(print).toHaveBeenCalledOnce());
    const footer = () => screen.getByTestId("print-frame-footer");

    // A repaint over the same response keeps the line.
    await act(() => router.navigate(`/agencies/1/analysis/reports?report=council_summary&${PRINT_FLOW.search}&raw=1`));
    expect(footer()).toHaveTextContent(LINE);

    // A new response, even one reading the same, is not what was stored.
    answerWith({ ...shown, rendered_at: "2026-11-10T04:00:00Z" });
    await act(() => router.navigate(`/agencies/1/analysis/reports?report=council_summary&${PRINT_FLOW.search}`));
    expect(footer()).not.toHaveTextContent("Snapshot:");
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("drops the link once the scope on screen is another", async () => {
    vi.spyOn(client, "apiPost").mockResolvedValue(CREATED);
    answerSnapshotReads(storedSnapshot(councilReport()));
    const { print } = printer();
    const { router } = showPrintable();
    await userEvent.click(printButton());
    await waitFor(() => expect(print).toHaveBeenCalledOnce());
    expect(screen.getByTestId("print-frame-footer")).toHaveTextContent(LINE);
    await act(() => router.navigate("/agencies/1/analysis/reports?report=council_summary&from=2026-05-01&to=2026-05-14"));
    expect(screen.getByTestId("print-frame-footer")).not.toHaveTextContent("Snapshot:");
  });

  it("prints nothing once the report has left the screen while its snapshot was taken", async () => {
    let answer: (created: typeof CREATED) => void = () => {};
    vi.spyOn(client, "apiPost").mockReturnValue(new Promise((resolve) => (answer = resolve)));
    answerSnapshotReads(storedSnapshot(councilReport()));
    const { print } = printer();
    showPrintable();
    await userEvent.click(printButton());
    cleanup();
    await act(async () => answer(CREATED));
    expect(print).not.toHaveBeenCalled();
  });

  it("cancels a print whose scope changes while its snapshot is taken, and says so instead of printing", async () => {
    let answer: (created: typeof CREATED) => void = () => {};
    vi.spyOn(client, "apiPost").mockReturnValue(new Promise((resolve) => (answer = resolve)));
    answerSnapshotReads(storedSnapshot(councilReport()));
    const { print } = printer();
    const { router } = showPrintable();
    await userEvent.click(printButton());
    await act(() => router.navigate("/agencies/1/analysis/reports?report=council_summary&from=2026-05-01&to=2026-05-14"));
    await act(async () => answer(CREATED));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Printing was cancelled because the view changed."));
    expect(print).not.toHaveBeenCalled();
    expect(printButton()).toBeEnabled();
    expect(screen.getByTestId("print-frame-footer")).not.toHaveTextContent("Snapshot:");
  });

  it("says a print was called off only beside the view it was called off for", async () => {
    let answer: (created: typeof CREATED) => void = () => {};
    vi.spyOn(client, "apiPost").mockReturnValue(new Promise((resolve) => (answer = resolve)));
    answerSnapshotReads(storedSnapshot(councilReport()));
    printer();
    const { router } = showPrintable();
    await userEvent.click(printButton());
    await act(() => router.navigate("/agencies/1/analysis/reports?report=council_summary&from=2026-05-01&to=2026-05-14"));
    await act(async () => answer(CREATED));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Printing was cancelled because the view changed."));
    await act(() => router.navigate("/agencies/1/analysis/reports?report=council_summary&from=2026-05-02&to=2026-05-15"));
    expect(screen.queryByText("Printing was cancelled because the view changed.")).not.toBeInTheDocument();
  });

  it("leaves room below the content for the foot's snapshot line, even wrapped, when the page carries one", () => {
    const shell = ruleBody(readFileSync(resolve(__dirname, "../styles/global.css"), "utf8"), "@media print");
    expect(decl(ruleBody(shell, ".print-frame__footer"), "line-height")).toBe("1.3");
    expect(decl(ruleBody(shell, ".app-shell:has(.print-frame__snapshot:not(:empty)) main"), "padding-bottom")).toBe("20mm");
  });

  it("shows the link on paper and keeps the on-screen notes and the button off it", () => {
    const shell = ruleBody(readFileSync(resolve(__dirname, "../styles/global.css"), "utf8"), "@media print");
    expect(decl(ruleBody(shell, ".print-frame__snapshot"), "display")).toBe("block");
    const own = ruleBody(readFileSync(resolve(__dirname, "../components/analysis/CouncilSummaryBlock.css"), "utf8"), "@media print");
    expect(decl(ruleBody(own, ".council-report__print, .council-report__print-note"), "display")).toBe("none");
  });
});

describe("AnalysisTab delay record", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  // The staff list's heading says what it keys each trip on.
  const STAFF_LIST = "Late departures (delay at each trip's first recorded stop)";

  // Only the staff list reads delay_certificate; the lookup has endpoints of its own.
  const fetchesStaffList = ([, type]: Parameters<typeof hooks.useReport>) => type === "delay_certificate";

  const ROW = ["Aomori City Bus", "W54", "weekday", "2026-09-02", "14:45:00", "14:50:55", 355, "Aomori Station", true];

  function showCertificate(types: ReportType[] = ["delay_certificate"], text = "1 departure left more than 300 s late.") {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: types.map(reportMeta), isLoading: false, error: null, refetch: vi.fn() } as never);
    vi.spyOn(hooks, "useReport").mockImplementation(
      (_aid, reportType) =>
        (reportType == null
          ? { data: undefined, isFetching: false, isPlaceholderData: false, error: null, refetch: vi.fn() }
          : {
              data: {
                ...reportResponse("delay_certificate"),
                rows: [ROW],
                text,
                ctx: { from: "2026-09-02", to: "2026-09-02" },
              },
              isFetching: false,
              isPlaceholderData: false,
              error: null,
              refetch: vi.fn(),
            }) as never,
    );
    return renderAnalysis("/agencies/1/analysis/reports?report=delay_certificate", types);
  }

  it("opens on the passenger's lookup, with the day's late departures folded away until asked for", async () => {
    showCertificate();
    expect(screen.getByLabelText("Date")).toBeInTheDocument();
    const summary = screen.getByText(STAFF_LIST);
    const staff = summary.closest("details")!;
    expect(staff).not.toHaveAttribute("open");
    expect(screen.queryByRole("table")).toBeNull();
    await userEvent.click(summary);
    expect(staff).toHaveTextContent(
      "This list picks late trips by their delay at the first stop the real-time data recorded for each. " +
        "The delay at the stop a passenger boarded is found with the steps above.",
    );
    expect(staff).toContainElement(screen.getByRole("table"));
    expect(staff).toContainElement(screen.getByRole("link", { name: /CSV/ }));
    expect(staff).toHaveTextContent("1 departure left more than 300 s late.");
  });

  it("sets the summary's footnotes, the method version among them, apart from the count", async () => {
    const stamp = "* Method version: 2026.11.0, aggregates built: not applicable (live scan)";
    showCertificate(["delay_certificate"], `1 departure left more than 300 s late.\n${stamp}`);
    await userEvent.click(screen.getByText(STAFF_LIST));
    const footnote = screen.getByText(stamp);
    expect(footnote).toHaveClass("report-footnote");
    expect(footnote.closest(".cert-staff__summary")).toBeNull();
    expect(screen.getByText(/1 departure left more than 300 s late\./)).not.toHaveTextContent("Method version");
  });

  it("counts the late departures only once staff open them, and only for the lookup's day", async () => {
    showCertificate();
    const asked = () => vi.mocked(hooks.useReport).mock.calls.filter(fetchesStaffList);
    expect(asked()).toEqual([]);
    await userEvent.click(screen.getByText(STAFF_LIST));
    const day = (screen.getByLabelText("Date") as HTMLInputElement).value;
    expect(asked().at(-1)![2]).toMatchObject({ from: day, to: day, routes: [] });
    expect(screen.getByRole("link", { name: /CSV/ }).getAttribute("href")).toContain(`from=${day}&to=${day}`);
  });

  it("follows the day the passenger picks", async () => {
    showCertificate();
    await userEvent.click(screen.getByText(STAFF_LIST));
    fireEvent.change(screen.getByLabelText("Date"), { target: { value: "2026-08-20" } });
    expect(vi.mocked(hooks.useReport).mock.calls.filter(fetchesStaffList).at(-1)![2]).toMatchObject({
      from: "2026-08-20",
      to: "2026-08-20",
    });
  });

  it("starts folded again after staff leave the certificate, without counting the list", async () => {
    const { router } = showCertificate(["council_summary", "delay_certificate"]);
    await userEvent.click(screen.getByText(STAFF_LIST));
    await act(() => router.navigate("/agencies/1/analysis/reports?report=council_summary"));
    const before = vi.mocked(hooks.useReport).mock.calls.length;
    await act(() => router.navigate("/agencies/1/analysis/reports?report=delay_certificate"));
    const asked = vi.mocked(hooks.useReport).mock.calls.slice(before).filter(fetchesStaffList);
    expect(asked).toEqual([]);
    expect(screen.getByText(STAFF_LIST).closest("details")).not.toHaveAttribute("open");
  });

  it("leaves the screen's period bar off the record, whose own day and route are its scope", async () => {
    const { router } = showCertificate(["council_summary", "delay_certificate"]);
    expect(document.querySelector(".scope-bar")).toBeNull();
    await act(() => router.navigate("/agencies/1/analysis/reports?report=council_summary"));
    expect(document.querySelector(".scope-bar")).not.toBeNull();
  });

  it("labels the late departures by the day their rows are for, not a day still loading", async () => {
    showCertificate();
    await userEvent.click(screen.getByText(STAFF_LIST));
    fireEvent.change(screen.getByLabelText("Date"), { target: { value: "2026-08-20" } });
    const staff = screen.getByText(STAFF_LIST).closest("details")!;
    expect(staff).toHaveTextContent("Wed, Sep 2, 2026, every route");
    expect(staff).not.toHaveTextContent("Aug 20");
  });

  it("keeps the day's list on screen while a changed day counts", async () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("delay_certificate")], isLoading: false, error: null, refetch: vi.fn() } as never);
    vi.spyOn(hooks, "useReport").mockImplementation(
      (_aid, reportType) =>
        ({
          data:
            reportType == null
              ? undefined
              : {
                  ...reportResponse("delay_certificate"),
                  rows: [ROW],
                  text: "1 departure left more than 300 s late.",
                },
          isFetching: reportType != null,
          isPlaceholderData: reportType != null,
          error: null,
          refetch: vi.fn(),
        }) as never,
    );
    renderAnalysis("/agencies/1/analysis/reports?report=delay_certificate", ["delay_certificate"]);
    const summary = screen.getByText(STAFF_LIST);
    await userEvent.click(summary);
    expect(summary.closest("details")).toContainElement(screen.getByRole("table"));
  });

  it("keeps the passenger's lookup when the day's list fails", async () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("delay_certificate")], isLoading: false, error: null, refetch: vi.fn() } as never);
    vi.spyOn(hooks, "useReport").mockReturnValue({
      data: undefined,
      isFetching: false,
      isPlaceholderData: false,
      error: new Error("query timed out"),
      refetch: vi.fn(),
    } as never);
    renderAnalysis("/agencies/1/analysis/reports?report=delay_certificate", ["delay_certificate"]);
    expect(screen.getByLabelText("Date")).toBeInTheDocument();
    const summary = screen.getByText(STAFF_LIST);
    await userEvent.click(summary);
    expect(summary.closest("details")).toContainElement(screen.getByRole("alert"));
  });

  it("prints a report without the list or the staff list", () => {
    const print = ruleBody(readFileSync(resolve(__dirname, "./analysisTab.css"), "utf8"), "@media print");
    expect(decl(ruleBody(print, ".analysis-report-list"), "display")).toBe("none !important");
    expect(decl(ruleBody(print, ".cert-staff"), "display")).toBe("none");
  });
});

describe("AnalysisTab slow reports", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("says a slow report is still working, and offers the period's last week", () => {
    vi.useFakeTimers();
    mockSupportHooks();
    vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta("ranking")], isLoading: false, error: null, refetch: vi.fn() } as never);
    vi.spyOn(hooks, "useReport").mockReturnValue({ data: undefined, isFetching: true, error: null, refetch: vi.fn() } as never);
    const { router } = renderAnalysis("/agencies/1/analysis/compare?report=ranking&from=2026-09-01&to=2026-09-30", ["ranking"]);
    act(() => vi.advanceTimersByTime(STILL_WORKING_AFTER_MS));
    expect(screen.getByText("Still working: a long period takes longer to count.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Narrow to the last 7 days of the period" }));
    const params = new URLSearchParams(router.state.location.search);
    expect([params.get("from"), params.get("to")]).toEqual(["2026-09-24", "2026-09-30"]);
  });
});

describe("SingleReportScreen", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function setup(path: string, reportType: ReportType) {
    mockSupportHooks();
    const useReports = vi.spyOn(hooks, "useReports").mockReturnValue({ data: [reportMeta(reportType)], isLoading: false, error: null, refetch: vi.fn() } as never);
    const useReport = vi.spyOn(hooks, "useReport").mockReturnValue({ data: reportResponse(reportType), isFetching: false, error: null, refetch: vi.fn() } as never);
    renderSingleReport(path, reportType);
    return { useReports, useReport };
  }

  it.each([
    ["dwell_run", "/agencies/1/analysis/why"],
    ["compare_ranking", "/agencies/1/analysis/compare"],
  ] as const)("renders %s as the page itself, with no report list beside it", (reportType, path) => {
    const { useReports, useReport } = setup(path, reportType);
    expect(document.querySelector(".analysis-report-list")).toBeNull();
    expect(screen.queryByText("Reports")).toBeNull();
    expect(screen.queryByRole("button", { name: /^(Dwell\/running time|Weekday and weekend\/holiday gap)/ })).toBeNull();
    expect(useReport.mock.calls.at(-1)?.[1]).toBe(reportType);
    expect(useReports).not.toHaveBeenCalled();
  });

  it.each([
    ["dwell_run", "report=dwell_run"],
    ["compare_ranking", "report=compare_ranking"],
    ["dwell_run", "report=trend"],
  ] as const)("opens %s for the link ?%s", (reportType, query) => {
    const { useReport } = setup(`/agencies/1/analysis/x?${query}`, reportType);
    expect(useReport.mock.calls.at(-1)?.[1]).toBe(reportType);
  });

  it("keeps the report's heading, export and statistics toggle", () => {
    mockSupportHooks();
    vi.spyOn(hooks, "useReport").mockReturnValue({
      data: { ...emptyReport("dwell_run"), rows: [{ available: true, time_band_supported: true, routes: [{ route_code: "R1", service_type: null, dwell_samples: 1, dwell_avg_sec: 20, dwell_p50_sec: 18, dwell_p90_sec: 40, run_samples: 1, run_avg_sec: 90, run_p50_sec: 85, run_p90_sec: 130 }] }] },
      isFetching: false,
      error: null,
      refetch: vi.fn(),
    } as never);
    renderSingleReport("/agencies/1/analysis/why", "dwell_run");
    expect(screen.getByRole("heading", { level: 2, name: "Dwell/running time" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /CSV/ })).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Show statistics" })).toBeInTheDocument();
  });
});
