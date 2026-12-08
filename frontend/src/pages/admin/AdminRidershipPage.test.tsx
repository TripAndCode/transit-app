import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import type { RidershipCoverage, RidershipImport, RidershipPreview } from "../../api/admin";
import { AdminRidershipPage } from "./AdminRidershipPage";

const IMPORT: RidershipImport = {
  id: 7,
  agency_id: 9,
  agency_name: "Hiroshima Bus",
  source_kind: "survey",
  label: "June survey",
  period_start: "2026-06-01",
  period_end: "2026-06-30",
  uploaded_by: 1,
  uploaded_by_name: "Admin",
  uploaded_at: "2026-07-02T03:00:00Z",
  accepted_rows: 3,
  suppressed_rows: 1,
  rejected_rows: 1,
};

const PREVIEW: RidershipPreview = {
  encoding: "cp932",
  accepted: 3,
  suppressed: 1,
  rejected: 1,
  rejections: [{ row: 6, code: "ambiguous_stop", column: "stop_name", value: "Kamiyacho" }],
};

const COVERAGE: RidershipCoverage = {
  import_id: 7,
  agency_id: 9,
  routes: [
    {
      route_code: "29",
      route_name: "29 line",
      stops: 4,
      stops_counted: 0,
      stops_withheld: 3,
      stops_without_data: 1,
      share: 0,
      bands: [{ start_min: 1410, end_min: 1500, stops_counted: 0, stops_withheld: 3 }],
    },
    {
      route_code: "31",
      route_name: null,
      stops: 0,
      stops_counted: 0,
      stops_withheld: 0,
      stops_without_data: 0,
      share: null,
      bands: [],
    },
  ],
};

const AGENCIES = [
  { agency_id: 9, agency_name: "Hiroshima Bus", feed_url: "", static_url: null, latest_data_date: null, capability_tier: "full" },
];

type Call = { url: string; method: string; body: unknown; contentType: string | undefined };
type Reply = { status: number; body: unknown };

function stub(replies: Partial<Record<"preview" | "commit" | "delete", Reply>> = {}) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      const u = String(url);
      calls.push({ url: u, method, body: init?.body, contentType: (init?.headers as Record<string, string>)?.["Content-Type"] });
      let reply: Reply = { status: 200, body: [IMPORT] };
      if (u.endsWith("/api/agencies")) reply = { status: 200, body: AGENCIES };
      else if (u.includes("/coverage")) reply = { status: 200, body: COVERAGE };
      else if (u.includes("/preview")) reply = replies.preview ?? { status: 200, body: PREVIEW };
      else if (method === "POST") reply = replies.commit ?? { status: 201, body: IMPORT };
      else if (method === "DELETE") reply = replies.delete ?? { status: 204, body: null };
      if (reply.status === 204) return Promise.resolve(new Response(null, { status: 204 }));
      return Promise.resolve(
        new Response(JSON.stringify(reply.body), { status: reply.status, headers: { "content-type": "application/json" } }),
      );
    }),
  );
  return calls;
}

function open() {
  renderWithProviders(
    <MemoryRouter>
      <AdminRidershipPage />
    </MemoryRouter>,
  );
}

const FILE = new File(["stop_id\nS1\n"], "june.csv", { type: "text/csv" });

async function fillForm() {
  const form = screen.getByRole("form", { name: "Upload a CSV" });
  await within(form).findByRole("option", { name: "Hiroshima Bus" });
  fireEvent.change(within(form).getByLabelText("Operator"), { target: { value: "9" } });
  fireEvent.change(within(form).getByLabelText("Source"), { target: { value: "ic" } });
  fireEvent.change(within(form).getByLabelText("Label"), { target: { value: "June IC" } });
  fireEvent.change(within(form).getByLabelText("Period from"), { target: { value: "2026-06-01" } });
  fireEvent.change(within(form).getByLabelText("Period to"), { target: { value: "2026-06-30" } });
  fireEvent.change(within(form).getByLabelText("CSV file"), { target: { files: [FILE] } });
  return form;
}

describe("AdminRidershipPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("lists each import with its provenance and row counts", async () => {
    stub();
    open();
    const row = (await screen.findByText("June survey")).closest("tr")!;
    expect(row).toHaveTextContent("Hiroshima Bus");
    expect(row).toHaveTextContent("Boarding survey");
    expect(row).toHaveTextContent("3 kept · 1 withheld · 1 refused");
  });

  it("checks the file first, showing what would be kept and why rows were refused, and stores nothing", async () => {
    const calls = stub();
    open();
    const form = await fillForm();
    fireEvent.click(within(form).getByRole("button", { name: "Check" }));
    const preview = await screen.findByRole("region", { name: "Check before importing" });
    expect(preview).toHaveTextContent("3 rows ready, 1 with a count withheld (below 10), 1 refused.");
    const refused = within(preview).getByRole("grid", { name: "Refused rows" });
    expect(refused).toHaveTextContent("6");
    expect(refused).toHaveTextContent("Kamiyacho");
    expect(refused).toHaveTextContent("Several stops share this name; use stop_id.");

    const sent = calls.find((c) => c.url.includes("/preview"))!;
    expect(sent.method).toBe("POST");
    expect(sent.body).toBe(FILE);
    expect(sent.contentType).toBe("text/csv");
    expect(new URL(sent.url, "http://x").searchParams.get("source_kind")).toBe("ic");
    expect(new URL(sent.url, "http://x").searchParams.get("label")).toBe("June IC");
    expect(calls.some((c) => c.url.includes("/imports") && c.method === "POST")).toBe(false);
  });

  it("imports the same file once checked, then shows that import's coverage", async () => {
    const calls = stub();
    open();
    const form = await fillForm();
    fireEvent.click(within(form).getByRole("button", { name: "Check" }));
    const preview = await screen.findByRole("region", { name: "Check before importing" });
    fireEvent.click(within(preview).getByRole("button", { name: "Import" }));
    await waitFor(() => expect(calls.some((c) => c.url.includes("/api/admin/ridership/imports?"))).toBe(true));
    expect(calls.find((c) => c.url.includes("/api/admin/ridership/imports?"))!.body).toBe(FILE);
    expect(await screen.findByRole("grid", { name: "Coverage by route" })).toBeInTheDocument();
  });

  it("checks the period before sending anything", async () => {
    const calls = stub();
    open();
    const form = await fillForm();
    fireEvent.change(within(form).getByLabelText("Period to"), { target: { value: "2026-05-01" } });
    expect(within(form).getByRole("button", { name: "Check" })).toBeDisabled();
    expect(within(form).getByText("The period ends before it starts.")).toBeInTheDocument();
    fireEvent.change(within(form).getByLabelText("Period from"), { target: { value: "2025-01-01" } });
    fireEvent.change(within(form).getByLabelText("Period to"), { target: { value: "2026-01-02" } });
    expect(within(form).getByRole("button", { name: "Check" })).toBeDisabled();
    expect(within(form).getByText("The period spans more than 366 days.")).toBeInTheDocument();
    fireEvent.change(within(form).getByLabelText("Period to"), { target: { value: "2026-01-01" } });
    expect(within(form).getByRole("button", { name: "Check" })).toBeEnabled();
    expect(calls.some((c) => c.url.includes("/preview"))).toBe(false);
  });

  it("names a refused file's reason in the reader's language", async () => {
    stub({ preview: { status: 422, body: { detail: "upload refused", code: "unknown_columns", columns: "card_id, 備考" } } });
    open();
    const form = await fillForm();
    fireEvent.click(within(form).getByRole("button", { name: "Check" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The file has columns the import does not read: card_id, 備考. Delete them and upload the file again; the import takes only aggregate counts by stop and time band.",
    );
  });

  it("reads a 413 without a code, as a proxy in front of the API answers, as a file too large", async () => {
    stub({ preview: { status: 413, body: "<html>Request Entity Too Large</html>" } });
    open();
    const form = await fillForm();
    fireEvent.click(within(form).getByRole("button", { name: "Check" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The file is too large to import.");
  });

  it("reads a stop whose every count is below 10 as unknown, never as zero or as no data", async () => {
    stub();
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Coverage" }));
    const table = await screen.findByRole("grid", { name: "Coverage by route" });
    const r29 = within(table).getByText("29 line").closest("tr")!;
    const cells = within(r29).getAllByRole("gridcell").map((c) => c.textContent);
    expect(cells).toEqual(["29 line", "4", "0 (0%)", "3 stops, count unknown", "1", "23:30–25:00 (3 unknown)"]);
    const r31 = within(table).getByText("31").closest("tr")!;
    expect(r31).toHaveTextContent("Not served in the loaded timetable");
  });

  it("deletes an import once confirmed", async () => {
    const calls = stub();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE")).toBe(true));
    expect(calls.find((c) => c.method === "DELETE")!.url).toContain("/api/admin/ridership/imports/7");
  });
});
