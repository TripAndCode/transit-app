import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import type { AdminCorridor } from "../../api/admin";
import { AdminCorridorsPage } from "./AdminCorridorsPage";

const CORRIDOR: AdminCorridor = {
  id: 3,
  name: "Station to Kamiyacho",
  place_ids: ["p0", "old", "p2"],
  active: true,
  created_at: "2026-11-01T00:00:00Z",
  updated_at: "2026-11-01T00:00:00Z",
  points: [
    { position: 0, place_id: "p0", state: "ok", name: "Station" },
    { position: 1, place_id: "p1", state: "ok", name: "Hatchobori" },
    { position: 2, place_id: null, state: "unresolved", name: null },
  ],
};

const HITS = { places: [{ place_id: "p9", name: "Kamiyacho", agencies: ["Bus", "Tram"], operators: 2, stops: 4 }], truncated: false };

type Call = { url: string; method: string; body: unknown };

function stub(saveStatus = 200, saveBody: unknown = CORRIDOR) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ url: String(url), method, body: init?.body ? JSON.parse(String(init.body)) : null });
      const body = method !== "GET" ? saveBody : String(url).includes("/api/places?") ? HITS : [CORRIDOR];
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
      <AdminCorridorsPage />
    </MemoryRouter>,
  );
}

describe("AdminCorridorsPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("lists each corridor's places as read now, a lost one marked", async () => {
    stub();
    open();
    expect(await screen.findByText("Station → Hatchobori → (not found)")).toBeInTheDocument();
  });

  it("builds a corridor from searched places in order and saves their ids", async () => {
    const calls = stub(201);
    open();
    await screen.findByText("Station to Kamiyacho");
    const form = screen.getByRole("form", { name: "New corridor" });
    fireEvent.change(within(form).getByLabelText("Name"), { target: { value: "Loop" } });
    fireEvent.change(within(form).getByLabelText("Find a place by stop name"), { target: { value: "Kami" } });
    fireEvent.click(await within(form).findByRole("button", { name: "Add Kamiyacho" }));
    // One place is too few to save.
    expect(within(form).getByRole("button", { name: "Add" })).toBeDisabled();
    expect(within(form).getByRole("button", { name: "Add Kamiyacho" })).toBeDisabled();
    fireEvent.click(screen.getAllByRole("button", { name: "Edit" })[0]);
    const editing = screen.getByRole("form", { name: "Edit corridor" });
    // The lost point is left out; the moved place is saved under its id now.
    const places = within(editing).getByRole("list", { name: "The corridor's places" });
    expect(within(places).getAllByRole("listitem").map((li) => li.textContent?.split("↑")[0])).toEqual(["Station", "Hatchobori"]);
    fireEvent.click(within(editing).getByRole("button", { name: "Move Hatchobori up" }));
    fireEvent.click(within(editing).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    const patch = calls.find((c) => c.method === "PATCH");
    expect(patch?.url).toContain("/api/admin/corridors/3");
    expect(patch?.body).toEqual({ name: "Station to Kamiyacho", place_ids: ["p1", "p0"], active: true });
  });

  it("shows the server's reason when a save is refused", async () => {
    stub(422, { detail: "place_ids: unknown places ['p0']" });
    open();
    await screen.findByText("Station to Kamiyacho");
    fireEvent.click(screen.getAllByRole("button", { name: "Edit" })[0]);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("unknown places");
  });

  it("deletes a corridor once confirmed", async () => {
    const calls = stub(204, null);
    vi.spyOn(window, "confirm").mockReturnValue(true);
    open();
    await screen.findByText("Station to Kamiyacho");
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url.endsWith("/api/admin/corridors/3"))).toBe(true));
  });

  it("leaves the form when the corridor it edits is deleted", async () => {
    stub(204, null);
    vi.spyOn(window, "confirm").mockReturnValue(true);
    open();
    await screen.findByText("Station to Kamiyacho");
    fireEvent.click(screen.getAllByRole("button", { name: "Edit" })[0]);
    expect(screen.getByRole("form", { name: "Edit corridor" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(await screen.findByRole("form", { name: "New corridor" })).toBeInTheDocument();
    expect(within(screen.getByRole("form", { name: "New corridor" })).getByLabelText("Name")).toHaveValue("");
  });

  it("names the points an edit leaves out, but not a merged one", async () => {
    const corridor: AdminCorridor = {
      ...CORRIDOR,
      points: [
        { position: 0, place_id: "p0", state: "ok", name: "Station" },
        { position: 1, place_id: "p0", state: "merged", name: "Station" },
        { position: 2, place_id: "p0", state: "repeated", name: "Station" },
        { position: 3, place_id: null, state: "unresolved", name: null },
        { position: 4, place_id: "p4", state: "ok", name: "Kamiyacho" },
      ],
    };
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        Promise.resolve(
          new Response(JSON.stringify(String(url).includes("/api/places?") ? HITS : [corridor]), {
            status: 200,
            headers: { "content-type": "application/json" },
          }),
        ),
      ),
    );
    open();
    await screen.findByText("Station to Kamiyacho");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: "Edit" })[0]);
    expect(screen.getByRole("status")).toHaveTextContent("Points 3, 4 no longer read as a place of their own");
  });
});
