import { describe, it, expect, vi } from "vitest";
import { screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import userEvent from "@testing-library/user-event";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import i18n from "../../i18n";
import { renderWithProviders } from "../../test/renderWithProviders";
import { RichResult } from "./RichResult";
import { MAX_STAGGER } from "./rankedBars";
import type { NextStepAction } from "./nextStepChips";
import type { ToolResult } from "../../api/types";

type WrapperProps = {
  result: ToolResult;
  tool?: string | null;
  args?: Record<string, unknown> | null;
  conditions?: { dow?: string; time_band?: string; service?: string } | null;
  onChip?: (action: NextStepAction) => void;
  agencyId?: number | null;
};

function Wrapper({ result, tool = "top_n", args = {}, conditions = null, onChip, agencyId = null }: WrapperProps) {
  const { t } = useTranslation();
  return (
    <RichResult
      result={result}
      fallbackText="fallback"
      formatRoute={(rc) => rc ?? ""}
      t={t}
      tool={tool}
      args={args}
      conditions={conditions}
      onChip={onChip}
      agencyId={agencyId}
    />
  );
}

const tableResult: ToolResult = {
  kind: "table",
  summary: "遅延ランキングの要約",
  rows: [["39061", 5.2, 3.1, 8.4, 120]],
  columns: ["route_code", "avg_min", "p50_min", "p90_min", "samples"],
};

const seriesResult: ToolResult = {
  kind: "series",
  summary: "推移の要約",
  series: [
    { date: "2026-08-01", avg_min: 4.1, samples: 30 },
    { date: "2026-08-02", avg_min: 4.4, samples: 28 },
  ] as unknown as ToolResult["series"],
};

const t: TFunction = i18n.getFixedT("en");

describe("RichResult on_time low_confidence column", () => {
  it("renders a caveat marker for a low-confidence row", () => {
    renderWithProviders(
      <Wrapper
        result={{
          kind: "table",
          summary: "On-time rate",
          rows: [["39061", 80.0, 0.5, 25, true]],
          columns: ["route_code", "on_time_pct", "avg_min", "samples", "low_confidence"],
        }}
      />,
    );
    expect(screen.getByText(i18n.t("ask.low_confidence_mark"))).toBeInTheDocument();
  });

  it("renders no caveat marker for a confident row", () => {
    renderWithProviders(
      <Wrapper
        result={{
          kind: "table",
          summary: "On-time rate",
          rows: [["39061", 90.0, 0.5, 300, false]],
          columns: ["route_code", "on_time_pct", "avg_min", "samples", "low_confidence"],
        }}
      />,
    );
    expect(screen.queryByText(i18n.t("ask.low_confidence_mark"))).not.toBeInTheDocument();
    // The raw boolean must never leak through as literal text.
    expect(screen.queryByText("false")).not.toBeInTheDocument();
  });

  it("does not special-case any column when low_confidence is absent", () => {
    renderWithProviders(
      <Wrapper
        result={{
          kind: "table",
          summary: "Delay ranking",
          rows: [["39061", 5.2, 3.1, 8.4, 120]],
          columns: ["route_code", "avg_min", "p50_min", "p90_min", "samples"],
        }}
      />,
    );
    expect(screen.getByText("120")).toBeInTheDocument();
  });
});

describe("RichResult ranked bars", () => {
  it("renders one bar per row for a top_n ranking, the largest value at full share", () => {
    const { container } = renderWithProviders(
      <Wrapper
        result={{
          kind: "table",
          summary: "Delay ranking",
          rows: [
            ["39061", 9.4, 7.0, 11.0, 120],
            ["39062", 4.7, 3.0, 6.0, 90],
          ],
          columns: ["route_code", "avg_min", "p50_min", "p90_min", "samples"],
        }}
      />,
    );
    const fills = container.querySelectorAll<HTMLElement>(".ask-rank-bar-fill");
    expect(fills).toHaveLength(2);
    expect(fills[0].style.width).toBe("100%");
    expect(fills[1].style.width).toBe(`${(4.7 / 9.4) * 100}%`);
  });

  it("staggers each bar's entrance by its row, capping long tables at MAX_STAGGER", () => {
    const rows = Array.from({ length: MAX_STAGGER + 3 }, (_, i) => [`r${i}`, 10 - i * 0.5, 0, 0, 10]);
    const { container } = renderWithProviders(
      <Wrapper
        result={{
          kind: "table",
          summary: "Delay ranking",
          rows,
          columns: ["route_code", "avg_min", "p50_min", "p90_min", "samples"],
        }}
      />,
    );
    const staggers = Array.from(container.querySelectorAll<HTMLElement>(".ask-rank-bar-fill")).map((f) =>
      f.style.getPropertyValue("--stagger"),
    );
    expect(staggers.slice(0, 3)).toEqual(["0", "1", "2"]);
    expect(staggers.slice(MAX_STAGGER)).toEqual(Array(3).fill(String(MAX_STAGGER)));
  });

  it("gives every row a track, with an empty one for a zero, negative or missing value, and never a NaN width", () => {
    const { container } = renderWithProviders(
      <Wrapper
        result={{
          kind: "table",
          summary: "Delay ranking",
          rows: [
            ["39061", 8, 0, 0, 10],
            ["39062", 0, 0, 0, 10],
            ["39063", -3, 0, 0, 10],
            ["39064", null, 0, 0, 10],
          ],
          columns: ["route_code", "avg_min", "p50_min", "p90_min", "samples"],
        }}
      />,
    );
    const fills = container.querySelectorAll<HTMLElement>(".ask-rank-bar-fill");
    expect(fills).toHaveLength(4);
    expect([...fills].map((fill) => fill.style.width)).toEqual(["100%", "0%", "0%", "0%"]);
    for (const fill of fills) {
      expect(Number.isNaN(Number.parseFloat(fill.style.width))).toBe(false);
    }
  });

  it("colours a delay-minutes bar with the delay series colour", () => {
    const { container } = renderWithProviders(
      <Wrapper
        result={{
          kind: "table",
          summary: "Delay ranking",
          rows: [["39061", 9.4, 7.0, 11.0, 120]],
          columns: ["route_code", "avg_min", "p50_min", "p90_min", "samples"],
        }}
      />,
    );
    const fill = container.querySelector<HTMLElement>(".ask-rank-bar-fill")!;
    expect(fill.style.background).toBe("var(--series-1)");
  });

  it("colours an on-time-rate bar with the product accent, not the delay series colour", () => {
    const { container } = renderWithProviders(
      <Wrapper
        result={{
          kind: "table",
          summary: "On-time rate",
          rows: [["39061", 80.0, 0.5, 120, false]],
          columns: ["route_code", "on_time_pct", "avg_min", "samples", "low_confidence"],
        }}
      />,
    );
    const fill = container.querySelector<HTMLElement>(".ask-rank-bar-fill")!;
    expect(fill.style.background).toBe("var(--accent)");
  });

  it("renders one bar per row for an on_time_rate ranking too -- same shape as top_n", () => {
    const { container } = renderWithProviders(
      <Wrapper
        tool="on_time_rate"
        result={{
          kind: "table",
          summary: "On-time rate",
          rows: [
            ["39061", 92.0, 0.4, 120, false],
            ["39062", 80.0, 0.9, 90, false],
          ],
          columns: ["route_code", "on_time_pct", "avg_min", "samples", "low_confidence"],
        }}
      />,
    );
    const fills = container.querySelectorAll<HTMLElement>(".ask-rank-bar-fill");
    expect(fills).toHaveLength(2);
    expect(fills[0].style.background).toBe("var(--accent)");
  });

  it("draws no bar for a table that is not a single-metric route ranking", () => {
    const { container } = renderWithProviders(
      <Wrapper
        result={{
          kind: "table",
          summary: "Weekday vs weekend",
          rows: [["39061", 5.2, 6.1, 0.9, 0.9]],
          columns: ["route_code", "heijitsu_min", "kyujitsu_min", "abs_delta", "signed_delta"],
        }}
      />,
    );
    expect(container.querySelectorAll(".ask-rank-bar-fill")).toHaveLength(0);
  });
});

describe("RichResult evidence card", () => {
  it("shows the SQL-only badge for a dispatched (tool-bearing) message", () => {
    renderWithProviders(<Wrapper result={tableResult} tool="top_n" />);
    expect(screen.getByText(t("ask.evidence.badge.sql"))).toBeInTheDocument();
    expect(screen.queryByText(t("ask.evidence.badge.llm"))).not.toBeInTheDocument();
  });

  it("labels the evidence header's count as result rows, not observations", () => {
    renderWithProviders(<Wrapper result={tableResult} tool="top_n" />);
    expect(screen.getByText("1 row")).toBeInTheDocument();
    expect(screen.queryByText(/observations/)).not.toBeInTheDocument();
  });

  it("pluralises the result row count", () => {
    const rows = [...tableResult.rows!, ["39062", 4.0, 2.5, 7.1, 90]];
    renderWithProviders(<Wrapper result={{ ...tableResult, rows }} tool="top_n" />);
    expect(screen.getByText("2 rows")).toBeInTheDocument();
  });

  it("shows the LLM badge for a dispatch-free message", () => {
    renderWithProviders(<Wrapper result={tableResult} tool={null} />);
    expect(screen.getByText(t("ask.evidence.badge.llm"))).toBeInTheDocument();
  });

  it("renders the chart/table before the one-sentence summary", () => {
    const { container } = renderWithProviders(<Wrapper result={tableResult} />);
    const table = container.querySelector("table");
    const summary = screen.getByText(tableResult.summary);
    expect(table).toBeInTheDocument();
    // DOCUMENT_POSITION_FOLLOWING (4) means `summary` comes after `table`.
    expect(table!.compareDocumentPosition(summary)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it("renders the one-sentence summary using the display font token", () => {
    renderWithProviders(<Wrapper result={tableResult} />);
    const summary = screen.getByText(tableResult.summary);
    expect(summary.style.fontFamily).toBe("var(--font-display)");
  });

  it("renders next-step chips and forwards a tap to onChip", async () => {
    const onChip = vi.fn();
    renderWithProviders(
      <Wrapper result={{ ...tableResult }} tool="segment_hotspots" args={{ route: "A05" }} onChip={onChip} />,
    );
    const chip = screen.getByRole("button", { name: t("ask.evidence.chip.view_map") });
    await userEvent.click(chip);
    expect(onChip).toHaveBeenCalledWith({ kind: "map", route: "A05" });
  });

  it("renders no chips for a dispatch-free message", () => {
    renderWithProviders(<Wrapper result={tableResult} tool={null} />);
    expect(screen.queryByText(t("ask.evidence.chip.morning_peak"))).not.toBeInTheDocument();
  });

  it("renders the provenance disclosure with route, conditions, aggregation and confidence", () => {
    renderWithProviders(
      <Wrapper
        result={tableResult}
        tool="segment_hotspots"
        args={{ route: "A05" }}
        conditions={{ dow: "weekend", time_band: "all", service: "all" }}
      />,
    );
    expect(screen.getByText(t("ask.evidence.disclosure_title"))).toBeInTheDocument();
    expect(screen.getByText("A05")).toBeInTheDocument();
    expect(screen.getByText(t("common.service_value.土日"))).toBeInTheDocument();
    expect(screen.getAllByText(t("ask.evidence.tool_label.segment_hotspots")).length).toBeGreaterThan(0);
    expect(screen.getByText(t("ask.evidence.confidence.sql"))).toBeInTheDocument();
  });

  it("shows the LLM confidence copy for a dispatch-free message", () => {
    renderWithProviders(<Wrapper result={tableResult} tool={null} />);
    expect(screen.getByText(t("ask.evidence.confidence.llm"))).toBeInTheDocument();
  });

  it("does not wrap a plain-text fallback result in evidence-card chrome", () => {
    renderWithProviders(<Wrapper result={{ kind: "empty", summary: "" }} />);
    expect(screen.getByText("fallback")).toBeInTheDocument();
    expect(screen.queryByText(t("ask.evidence.disclosure_title"))).not.toBeInTheDocument();
    expect(screen.queryByText(t("ask.evidence.badge.sql"))).not.toBeInTheDocument();
  });

  it("exports the chart as PNG locally for the export_png chip, without requiring onChip", async () => {
    const chartPng = await import("./chartPng");
    const spy = vi.spyOn(chartPng, "exportSvgAsPng").mockImplementation(() => {});
    // DailyChart reads the shared range context, which needs a router.
    renderWithProviders(
      <MemoryRouter>
        <Wrapper result={seriesResult} tool="time_series" />
      </MemoryRouter>,
    );
    const chip = screen.getByRole("button", { name: t("ask.evidence.chip.export_png") });
    await userEvent.click(chip);
    expect(spy).toHaveBeenCalledTimes(1);
    expect(spy.mock.calls[0][0]).toBeInstanceOf(SVGElement);
  });

  it("passes the answer's granularity to the series chart, so weekly buckets are not called days", () => {
    renderWithProviders(
      <MemoryRouter>
        <Wrapper result={seriesResult} tool="time_series" args={{ granularity: "week" }} />
      </MemoryRouter>,
    );
    expect(screen.getByRole("img", { name: t("reports.daily.svg_aria_week") })).toBeInTheDocument();
  });
});

describe("RichResult's link to the screen answering the card's question", () => {
  // As a card records them: the template sends no dates, so the thread's
  // resolved period and routes come from the message's conditions.
  const answered = {
    dow: "weekend",
    time_band: "all",
    service: "all",
    from_date: "2026-06-01",
    to_date: "2026-06-07",
    routes: ["R1"],
  };

  it("links a ranking card to the Routes table over the scope it was answered under", () => {
    renderWithProviders(
      <MemoryRouter>
        <Wrapper result={tableResult} tool="top_n" args={{ metric: "avg_delay", k: 5 }} conditions={answered} agencyId={8} />
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Open on Routes →" })).toHaveAttribute(
      "href",
      "/agencies/8/routes?from=2026-06-01&to=2026-06-07&dow=weekend&routes=R1&sparse=1&retired=1&zero_delay=1&sort=avg",
    );
  });

  it("links a trend card to Time's daily trend, saying so whatever the card's granularity", () => {
    renderWithProviders(
      <MemoryRouter>
        <Wrapper
          result={seriesResult}
          tool="trend"
          args={{ metric: "avg_delay", route_code: "R9", granularity: "week" }}
          conditions={answered}
          agencyId={8}
        />
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "See the daily trend on Time →" })).toHaveAttribute(
      "href",
      "/agencies/8/time?from=2026-06-01&to=2026-06-07&dow=weekend&routes=R9&report=trend",
    );
  });

  it("links a route overview card to its route's page", () => {
    renderWithProviders(
      <MemoryRouter>
        <Wrapper result={tableResult} tool="route_stats" args={{ route_code: "R9" }} conditions={answered} agencyId={8} />
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Open this route's page →" })).toHaveAttribute(
      "href",
      "/agencies/8/routes/R9?from=2026-06-01&to=2026-06-07&dow=weekend",
    );
  });

  it("links a per-stop card to its route's stop-by-stop bars", () => {
    renderWithProviders(
      <MemoryRouter>
        <Wrapper result={tableResult} tool="segment_hotspots" args={{ route: "R9" }} conditions={answered} agencyId={8} />
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "See it stop by stop on this route's page →" })).toHaveAttribute(
      "href",
      "/agencies/8/routes/R9?from=2026-06-01&to=2026-06-07&dow=weekend&sub_tab=stops",
    );
  });

  it("shows no link for a card saved before its conditions kept the period", () => {
    renderWithProviders(
      <MemoryRouter>
        <Wrapper
          result={tableResult}
          tool="top_n"
          args={{ metric: "avg_delay" }}
          conditions={{ dow: "all", time_band: "all", service: "all" }}
          agencyId={8}
        />
      </MemoryRouter>,
    );
    expect(screen.queryByRole("link", { name: /^Open on |daily trend/ })).toBeNull();
  });

  it("shows no link without an agency to link into", () => {
    renderWithProviders(<Wrapper result={tableResult} tool="top_n" args={{ metric: "avg_delay" }} conditions={answered} />);
    expect(screen.queryByRole("link", { name: /^Open on / })).toBeNull();
  });
});
