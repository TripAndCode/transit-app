import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import type { AdminExperiment } from "../../api/admin";
import { AdminExperimentsPage } from "./AdminExperimentsPage";

const EXPERIMENT: AdminExperiment = {
  id: 7,
  name: "Feeder pilot",
  start_date: "2026-11-20",
  end_date: "2026-11-26",
  pre_days: 28,
  post_days: null,
  hub_place_id: "p1",
  routes: [
    { agency_id: 1, route_code: "29", role: "treated" },
    { agency_id: 2, route_code: "2", role: "control" },
  ],
  active: true,
  created_at: "2026-11-01T00:00:00Z",
  updated_at: "2026-11-01T00:00:00Z",
  hub: { place_id: "p9", name: "Nukushina" },
};

const AGENCIES = [
  { agency_id: 1, agency_name: "Bus Co", feed_url: "", static_url: null, latest_data_date: null, capability_tier: "full" },
  { agency_id: 2, agency_name: "Tram Co", feed_url: "", static_url: null, latest_data_date: null, capability_tier: "full" },
];
const ROUTES = {
  rows: [
    {
      route_id: "30",
      route_short_name: "30",
      route_long_name: "Loop",
      route_code: "30",
      trip_headsigns: [],
      origin_name: null,
      via_name: null,
      destination_name: null,
      is_loop: false,
      bidirectional: false,
    },
  ],
};

type Call = { url: string; method: string; body: unknown };

function stub(saveStatus = 200, saveBody: unknown = EXPERIMENT) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      const path = String(url);
      calls.push({ url: path, method, body: init?.body ? JSON.parse(String(init.body)) : null });
      let body: unknown = [EXPERIMENT];
      if (method !== "GET") body = saveBody;
      else if (path.includes("/api/agencies")) body = AGENCIES;
      else if (path.includes("/routes")) body = ROUTES;
      const status = method === "GET" ? 200 : saveStatus;
      const text = status === 204 ? null : JSON.stringify(body);
      return Promise.resolve(new Response(text, { status, headers: { "content-type": "application/json" } }));
    }),
  );
  return calls;
}

function open() {
  renderWithProviders(
    <MemoryRouter>
      <AdminExperimentsPage />
    </MemoryRouter>,
  );
}

describe("AdminExperimentsPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("lists each experiment with its treated and control routes", async () => {
    stub();
    open();
    expect(await screen.findByText("Feeder pilot")).toBeInTheDocument();
    expect(await screen.findByText("Bus Co 29 (treated), Tram Co 2 (control)")).toBeInTheDocument();
  });

  it("needs a treated route before it saves, then sends the whole definition", async () => {
    const calls = stub(201);
    open();
    await screen.findByText("Feeder pilot");
    const form = screen.getByRole("form", { name: "New pilot" });
    fireEvent.change(within(form).getByLabelText("Name"), { target: { value: "Loop pilot" } });
    fireEvent.change(within(form).getByLabelText("First day"), { target: { value: "2026-12-01" } });
    fireEvent.change(within(form).getByLabelText("Last day"), { target: { value: "2026-12-31" } });
    const create = within(form).getByRole("button", { name: "Create" });
    expect(create).toBeDisabled();
    fireEvent.change(within(form).getByLabelText("Operator"), { target: { value: "1" } });
    await within(form).findByRole("option", { name: "30 Loop" });
    fireEvent.change(within(form).getByLabelText("Route"), { target: { value: "30" } });
    fireEvent.click(within(form).getByRole("button", { name: "Add route" }));
    expect(within(form).getByRole("list", { name: "Routes in this pilot" })).toHaveTextContent("Bus Co 30 (treated)");
    fireEvent.click(create);
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      name: "Loop pilot",
      start_date: "2026-12-01",
      end_date: "2026-12-31",
      pre_days: 28,
      post_days: null,
      hub_place_id: null,
      routes: [{ agency_id: 1, route_code: "30", role: "treated" }],
      active: true,
    });
  });

  it("shows the hub as read now and saves it back as last written", async () => {
    const calls = stub(200);
    open();
    await screen.findByText("Feeder pilot");
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    const form = screen.getByRole("form", { name: "Edit pilot" });
    expect(within(form).getByText("Nukushina")).toBeInTheDocument();
    fireEvent.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    const body = calls.find((c) => c.method === "PATCH")?.body as { hub_place_id: string; refresh_hub: boolean };
    expect(body.refresh_hub).toBe(false);
    expect(body.hub_place_id).toBe("p1");
  });

  it("reads a hub picked from the search again, even under the same id", async () => {
    const calls: { method: string; body: unknown }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => {
        const method = init?.method ?? "GET";
        const path = String(url);
        calls.push({ method, body: init?.body ? JSON.parse(String(init.body)) : null });
        let body: unknown = [EXPERIMENT];
        if (method !== "GET") body = EXPERIMENT;
        else if (path.includes("/api/agencies")) body = AGENCIES;
        else if (path.includes("/api/places?")) body = { places: [{ place_id: "p1", name: "Nukushina", agencies: ["Bus Co"], operators: 1, stops: 3 }], truncated: false };
        return Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } }));
      }),
    );
    open();
    await screen.findByText("Feeder pilot");
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    const form = screen.getByRole("form", { name: "Edit pilot" });
    fireEvent.change(within(form).getByLabelText("Search places"), { target: { value: "Nuku" } });
    fireEvent.click(await within(form).findByRole("button", { name: "Use Nukushina" }));
    fireEvent.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ hub_place_id: "p1", refresh_hub: true });
  });

  it("flags a hub none of whose stops is in a place now", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        const path = String(url);
        const body = path.includes("/api/agencies") ? AGENCIES : [{ ...EXPERIMENT, hub: { place_id: null, name: null } }];
        return Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } }));
      }),
    );
    open();
    await screen.findByText("Feeder pilot");
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    expect(screen.getByRole("status")).toHaveTextContent("no longer in a place");
  });

  it("refuses a period longer than the longest range", async () => {
    stub();
    open();
    await screen.findByText("Feeder pilot");
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    const form = screen.getByRole("form", { name: "Edit pilot" });
    fireEvent.change(within(form).getByLabelText("Last day"), { target: { value: "2027-11-20" } });
    expect(within(form).getByRole("status")).toHaveTextContent("at most 365 days");
    expect(within(form).getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("edits an experiment in place and shows the server's reason when refused", async () => {
    const calls = stub(422, { detail: "hub_place_id: unknown place p1" });
    open();
    await screen.findByText("Feeder pilot");
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    const form = screen.getByRole("form", { name: "Edit pilot" });
    expect(within(form).getByLabelText("Name")).toHaveValue("Feeder pilot");
    fireEvent.click(within(form).getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("unknown place p1");
    expect(calls.find((c) => c.method === "PATCH")?.url).toContain("/api/admin/experiments/7");
  });

  it("deletes an experiment once confirmed", async () => {
    const calls = stub(204, null);
    vi.spyOn(window, "confirm").mockReturnValue(true);
    open();
    await screen.findByText("Feeder pilot");
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url.endsWith("/api/admin/experiments/7"))).toBe(true));
  });
});
