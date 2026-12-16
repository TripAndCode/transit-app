import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import * as hooks from "../../api/hooks";
import type { ConvMessage, DefinitionMeta } from "../../api/types";
import * as csv from "../../components/analysis/csv";
import * as png from "../../components/exportPng";
import { investigationSteps } from "./investigationSteps";
import { InvestigationCanvas } from "./InvestigationCanvas";
import * as snapshots from "./resultSnapshot";

function message(message_id: number, role: ConvMessage["role"], text: string): ConvMessage {
  return {
    message_id, conversation_id: "thread", role, chip_id: null, tool: null,
    args: null, signature_hash: null, result: null, rendered_summary: text,
    created_at: "2026-09-01T00:00:00Z",
  };
}
const messages = [message(1, "user", "Morning?"), message(2, "assistant", "First answer"),
  message(3, "user", "Evening?"), message(4, "assistant", "Second answer")];
const formatRoute = (code: string | null | undefined) => code ?? "";
function render(ui: ReactElement) {
  const view = renderWithProviders(<MemoryRouter>{ui}</MemoryRouter>);
  return { ...view, rerender: (next: ReactElement) => view.rerender(<MemoryRouter>{next}</MemoryRouter>) };
}

describe("investigation steps", () => {
  it("groups questions with their answers without altering saved messages", () => {
    expect(investigationSteps(messages).map((step) => step.messages.length)).toEqual([2, 2]);
    expect(investigationSteps(messages)[0].messages[0]).toBe(messages[0]);
  });
  it("preserves orphan results and unanswered questions", () => {
    const steps = investigationSteps([messages[1], messages[2]]);
    expect(steps.map((step) => step.question)).toEqual(["", "Evening?"]);
    expect(investigationSteps([])).toEqual([]);
  });
});

describe("investigation canvas", () => {
  it("counts its steps in the singular for one and the plural for more", () => {
    const { unmount } = render(
      <InvestigationCanvas agencyId={9} messages={messages.slice(0, 2)} formatRoute={formatRoute} />,
    );
    expect(screen.getByText("Investigation steps · 1 step")).toBeInTheDocument();
    unmount();
    render(<InvestigationCanvas agencyId={9} messages={messages} formatRoute={formatRoute} />);
    expect(screen.getByText("Investigation steps · 2 steps")).toBeInTheDocument();
  });
  it("retains the exact source chart beside a grounded follow-up answer", () => {
    const source: ConvMessage = { ...messages[1], tool: "segment_hotspots",
      result: { kind: "table", columns: ["stop_sequence", "stop_name", "avg_min", "samples"],
        rows: [[7, "Central", 4.2, 128]], summary: null, series: null, pairs: null } };
    const answer = { ...messages[3], args: { context_message_id: source.message_id } };
    render(<InvestigationCanvas agencyId={9} messages={[messages[0], source, messages[2], answer]} formatRoute={formatRoute} />);
    expect(screen.getByRole("button", { name: /Central, sequence 7/ })).toBeInTheDocument();
    expect(screen.queryByText("Next to look at")).not.toBeInTheDocument();
  });
  it.each([
    ["segment_hotspots", ["stop_sequence", "stop_name", "avg_min", "samples"], [[7, "Central", 4.2, 128]]],
    ["route_stop_patterns", ["pattern_id", "pattern_name", "stop_id", "stop_sequence", "stop_name", "avg_min", "samples"],
      [["p1", "Outbound", "s7", 7, "Central", 4.2, 128]]],
  ])("ends a %s step's stop chart with its summary, next steps and the route's stops page", (tool, columns, rows) => {
    const stops: ConvMessage = { ...messages[3], tool, args: { route: "C10" },
      conditions: { from_date: "2026-11-01", to_date: "2026-11-30" },
      result: { kind: "table", columns, rows, summary: "Central is the most delayed stop", series: null, pairs: null } };
    render(<InvestigationCanvas agencyId={9} messages={[messages[2], stops]} formatRoute={formatRoute} />);
    expect(screen.getByRole("button", { name: /Central, sequence 7/ })).toBeInTheDocument();
    expect(screen.getByText("Central is the most delayed stop")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Next to look at" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "View morning peak only" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "View on the map" })).toBeInTheDocument();
    const home = screen.getByRole("link", { name: "See it stop by stop on this route's page →" });
    expect(home.getAttribute("href")).toContain("sub_tab=stops");
  });
  it("names a next step by the step's question and the change", () => {
    const onChip = vi.fn();
    const answer: ConvMessage = { ...messages[3], tool: "top_n", args: { n: 5 },
      result: { kind: "table", columns: ["route"], rows: [["A"]], summary: "s", series: null, pairs: null } };
    render(<InvestigationCanvas agencyId={9} messages={[messages[2], answer]} formatRoute={formatRoute} onChip={onChip} />);
    fireEvent.click(screen.getByRole("button", { name: "View morning peak only" }));
    expect(onChip).toHaveBeenCalledWith(expect.objectContaining({ kind: "rerun", summary: "Evening? · View morning peak only" }));
  });
  it("defaults to latest and hides follow-ups on older steps", () => {
    render(<InvestigationCanvas agencyId={9} messages={messages} formatRoute={formatRoute}>
      <button>Follow up</button>
    </InvestigationCanvas>);
    fireEvent.click(screen.getByText("Where this result comes from"));
    expect(screen.getByRole("button", { name: "2. Evening?" })).toHaveAttribute("aria-current", "step");
    expect(screen.queryByText("Full conversation")).not.toBeInTheDocument();
    expect(screen.queryByText("First answer")).not.toBeInTheDocument();
    expect(screen.getAllByText("Second answer")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "1. Morning?" }));
    expect(screen.queryByRole("button", { name: "Follow up" })).not.toBeInTheDocument();
    expect(screen.getByText("First answer")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "1. Morning?" })).toHaveAttribute("aria-current", "step");
    fireEvent.click(screen.getByRole("button", { name: "Return to latest" }));
    expect(screen.getByRole("button", { name: "Follow up" })).toBeInTheDocument();
  });
  it("returns to the latest step when a new question arrives", () => {
    const { rerender } = render(<InvestigationCanvas agencyId={9} messages={messages} formatRoute={formatRoute} />);
    fireEvent.click(screen.getByText("Where this result comes from"));
    fireEvent.click(screen.getByRole("button", { name: "1. Morning?" }));
    rerender(<InvestigationCanvas agencyId={9} messages={[...messages, message(5, "user", "Weekends?")]} formatRoute={formatRoute} />);
    expect(screen.getByRole("button", { name: "3. Weekends?" })).toHaveAttribute("aria-current", "step");
  });

  it("replaces the native title on the heading and step nav with a keyboard-reachable Tooltip", () => {
    render(<InvestigationCanvas agencyId={9} messages={messages} formatRoute={formatRoute} />);
    const heading = screen.getByRole("heading", { name: "Evening?" });
    expect(heading).not.toHaveAttribute("title");
    fireEvent.focusIn(heading);
    expect(screen.getByRole("tooltip")).toHaveTextContent("Evening?");
    fireEvent.focusOut(heading);
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();

    fireEvent.click(screen.getByText("Where this result comes from"));
    const step = screen.getByRole("button", { name: "1. Morning?" });
    expect(step).not.toHaveAttribute("title");
    fireEvent.focusIn(step);
    expect(screen.getByRole("tooltip")).toHaveTextContent("Morning?");
    fireEvent.focusOut(step);
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  });
});

describe("the result's heading row", () => {
  afterEach(() => vi.restoreAllMocks());
  const conditions = { dow: "all", time_band: "all", service: "all", from_date: "2026-11-08", to_date: "2026-12-07", routes: ["J20"] };
  const answered: ConvMessage = { ...messages[3], tool: "top_n", args: {}, conditions };
  const table: ConvMessage = { ...answered,
    result: { kind: "table", summary: "Table", columns: ["route"], rows: [["C10"]], series: null, pairs: null } };
  const series: ConvMessage = { ...answered,
    result: { kind: "series", summary: "Trend", columns: null, rows: null, pairs: null,
      series: [{ date: "2026-12-01", avg_delay: 60, samples: 10 }] } } as ConvMessage;
  function openExports() {
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
  }

  it("names the conditions the result was answered under, the agency first and the routes last", () => {
    render(<InvestigationCanvas agencyId={9} agencyName="Aomori City Bus"
      messages={[messages[2], answered]} formatRoute={(code) => `Route ${code}`} />);
    const tags = within(screen.getByRole("list", { name: "This result's conditions" })).getAllByRole("listitem");
    expect(tags.map((tag) => tag.textContent)).toEqual(["Aomori City Bus", "11/8 – 12/7", "every day", "all hours", "Route J20"]);
  });

  it("offers the step's result and conversation as JSON in one export menu, and says when it could not be made", () => {
    const download = vi.spyOn(snapshots, "downloadSnapshot").mockImplementation(() => { throw new Error("unavailable"); });
    render(<InvestigationCanvas agencyId={9} messages={[messages[2], answered]} formatRoute={formatRoute} />);
    expect(screen.getAllByRole("button", { name: "Export" })).toHaveLength(1);
    openExports();
    fireEvent.click(screen.getByRole("menuitem", { name: "Result and conversation (JSON)" }));
    expect(download).toHaveBeenCalledWith(9, expect.objectContaining({ messages: [messages[2], answered] }));
    expect(screen.getByRole("status")).toHaveTextContent("Could not create the file");
    expect(screen.queryByRole("menuitem", { name: /CSV/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: "PNG image" })).not.toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: /link/i })).not.toBeInTheDocument();
  });

  it("offers nothing to export for an unanswered question", () => {
    render(<InvestigationCanvas agencyId={9} messages={[messages[2]]} formatRoute={formatRoute} />);
    expect(screen.queryByRole("button", { name: "Export" })).not.toBeInTheDocument();
  });

  it("credits the agency's data source in each table's CSV", () => {
    vi.spyOn(hooks, "useAgencies").mockReturnValue({
      data: [{ agency_id: 9, agency_name: "Hiroden", feed_url: "https://ajt-mobusta-gtfs.mcapps.jp/realtime/9/trip_updates.bin" }],
    } as never);
    const download = vi.spyOn(csv, "downloadCsv").mockImplementation(() => {});
    render(<InvestigationCanvas agencyId={9} messages={[messages[2], table]} formatRoute={formatRoute} />);
    openExports();
    fireEvent.click(screen.getByRole("menuitem", { name: "Table 1 CSV" }));
    expect(download.mock.calls[0][0]).toBe("ask-9-4");
    expect(download.mock.calls[0][1]).toContainEqual([
      "data_source",
      "This service uses, with modifications, the data of each operator in Hiroshima Prefecture that the " +
        "Hiroshima Bus Association publishes on its GTFS open data site (https://www.bus-kyo.or.jp/) under " +
        "Creative Commons CC0 (https://creativecommons.org/publicdomain/zero/1.0/deed.en).",
    ]);
  });

  it("offers the chart as a PNG only when the result draws one", async () => {
    const toPng = vi.spyOn(png, "svgToPngBlob").mockResolvedValue(new Blob(["png"]));
    const save = vi.spyOn(csv, "triggerBlobDownload").mockImplementation(() => {});
    render(<InvestigationCanvas agencyId={9} messages={[messages[2], series]} formatRoute={formatRoute} />);
    openExports();
    fireEvent.click(screen.getByRole("menuitem", { name: "PNG image" }));
    await vi.waitFor(() => expect(save).toHaveBeenCalledWith(expect.any(Blob), "ask-9-4.png"));
    expect(toPng.mock.calls[0][0]).toHaveAttribute("role", "img");
  });
});

describe("where the result comes from", () => {
  const definition: DefinitionMeta = {
    preset: "standard_m1_p5", early_tolerance_sec: 60, late_tolerance_sec: 300, early_departure_sec: null,
    exclusion_threshold_sec: 7200, measurement_point: "all_stops_all_observations",
    dedup_rule: "latest_observation_per_stop_event", method_version: "2026.11.0", source: "aggregates",
    built_at: "2026-11-05T15:30:00Z", value_basis: "feed_prediction", timetable_versions: null,
    source_mix: null, feed_quality: null,
  };
  const answered: ConvMessage = { ...messages[3], tool: "top_n", args: { metric: "avg_delay" }, definition,
    result: { kind: "table", summary: "Table", columns: ["route", "samples"], rows: [["C10", 40]], series: null, pairs: null } };

  it("keeps the steps, how each answer was computed and what it recorded in one disclosure after the result", () => {
    const { container } = render(<InvestigationCanvas agencyId={9} messages={[messages[2], answered]} formatRoute={formatRoute} />);
    const disclosures = container.querySelectorAll("details.result-provenance");
    expect(disclosures).toHaveLength(1);
    const provenance = disclosures[0] as HTMLElement;
    expect(within(provenance).getByText("Investigation steps, returned data, and how it was aggregated")).toBeInTheDocument();
    expect(within(provenance).getByText("Investigation steps · 1 step")).toBeInTheDocument();
    expect(within(provenance).getByRole("button", { name: "1. Evening?" })).toHaveAttribute("aria-current", "step");
    expect(within(provenance).getByText("SQL only")).toBeInTheDocument();
    expect(within(provenance).getByText("Exact (computed directly from the aggregate)")).toBeInTheDocument();
    expect(within(provenance).getByTestId("definition-meta")).toBeInTheDocument();
    const recorded = within(provenance).getByText("View returned data and recorded arguments").closest("details")!;
    expect(recorded.querySelector("pre")).toBeNull();
    recorded.open = true;
    fireEvent(recorded, new Event("toggle"));
    expect(recorded.querySelector("pre")?.textContent).toContain('"metric": "avg_delay"');
    expect(container.querySelector(".ask-evidence-card")!.compareDocumentPosition(provenance)
      & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(container.querySelectorAll("[data-testid='definition-meta']")).toHaveLength(1);
  });

  it("records nothing to show for an answer that carries no tool or result", () => {
    const { container } = render(<InvestigationCanvas agencyId={9} messages={messages} formatRoute={formatRoute} />);
    const provenance = container.querySelector("details.result-provenance") as HTMLElement;
    expect(within(provenance).queryByText("View returned data and recorded arguments")).not.toBeInTheDocument();
    expect(within(provenance).getByText("LLM")).toBeInTheDocument();
  });
});
