import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import * as hooks from "../../api/hooks";
import type { ConvMessage } from "../../api/types";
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
  });
  it("defaults to latest, hides follow-ups on older steps, and preserves the full log", () => {
    render(<InvestigationCanvas agencyId={9} messages={messages} formatRoute={formatRoute}>
      <button>Follow up</button>
    </InvestigationCanvas>);
    fireEvent.click(screen.getByText(/Investigation steps ·/));
    expect(screen.getByRole("button", { name: "2. Evening?" })).toHaveAttribute("aria-current", "step");
    const log = screen.getByText("Full conversation").closest("details")!;
    expect(log).not.toHaveAttribute("open");
    expect(screen.queryByText("First answer")).not.toBeInTheDocument();
    const recorded = screen.getByText("View returned data and recorded arguments").closest("details")!;
    expect(recorded).not.toHaveAttribute("open");
    expect(screen.getAllByText("Second answer")).toHaveLength(1);
    // jsdom toggles <details>.open on a summary click but doesn't dispatch the
    // native "toggle" event a real browser would, so drive it directly here.
    log.open = true;
    fireEvent(log, new Event("toggle"));
    expect(screen.getByText("First answer")).toBeInTheDocument();
    recorded.open = true;
    fireEvent(recorded, new Event("toggle"));
    // 3: the always-rendered per-message list, plus the now-opened full-log
    // and recorded-data details, which duplicate the same step's content.
    expect(screen.getAllByText("Second answer")).toHaveLength(3);
    fireEvent.click(screen.getByRole("button", { name: "1. Morning?" }));
    expect(screen.queryByRole("button", { name: "Follow up" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "1. Morning?" })).toHaveAttribute("aria-current", "step");
    fireEvent.click(screen.getByRole("button", { name: "Return to latest" }));
    expect(screen.getByRole("button", { name: "Follow up" })).toBeInTheDocument();
  });
  it("returns to the latest step when a new question arrives", () => {
    const { rerender } = render(<InvestigationCanvas agencyId={9} messages={messages} formatRoute={formatRoute} />);
    fireEvent.click(screen.getByText(/Investigation steps ·/));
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

    fireEvent.click(screen.getByText(/Investigation steps ·/));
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
