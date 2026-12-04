import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithProviders } from "../../test/renderWithProviders";
import type { Annotation } from "../../api/types";
import { AnnotationNotePanel } from "./AnnotationNotePanel";

type Call = { url: string; method: string; body: unknown };

function stub(status = 201) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ url: String(url), method, body: init?.body ? JSON.parse(String(init.body)) : null });
      const text = status === 204 ? null : JSON.stringify(status >= 400 ? { detail: "scope_id: not a route of the agency" } : {});
      return Promise.resolve(new Response(text, { status, headers: { "content-type": "application/json" } }));
    }),
  );
  return calls;
}

const NOTE: Annotation = {
  kind: "note",
  start_date: "2026-08-05",
  end_date: "2026-08-07",
  scope: "agency",
  scope_id: null,
  title: "平和記念式典 交通規制",
  body: "市中心部",
  value: null,
  id: 7,
  cause: null,
  effect: null,
};

function open(route: string | null, annotations: Annotation[] = [], notesUnavailable = false) {
  const onClose = vi.fn();
  renderWithProviders(
    <AnnotationNotePanel
      agencyId={3}
      date="2026-08-06"
      route={route}
      annotations={annotations}
      notesUnavailable={notesUnavailable}
      onClose={onClose}
    />,
  );
  return onClose;
}

describe("AnnotationNotePanel", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("adds a note dated the picked day and scoped to the route in view", async () => {
    const calls = stub();
    open("R1");
    fireEvent.click(screen.getByRole("button", { name: "Add note" }));
    expect(screen.getByLabelText("Applies to")).toHaveValue("route");
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "迂回" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")).toEqual({
      url: "/api/admin/annotations",
      method: "POST",
      body: { scope: "route", scope_id: "R1", start_date: "2026-08-06", end_date: "2026-08-06", title: "迂回", body: "", agency_id: 3 },
    });
  });

  it("scopes a note to the agency with no route in view, and offers no route choice", () => {
    stub();
    open(null);
    fireEvent.click(screen.getByRole("button", { name: "Add note" }));
    expect(screen.queryByLabelText("Applies to")).toBeNull();
    expect(screen.getByText(/shown to every reader/)).toBeInTheDocument();
  });

  it("lists the notes covering the day and replaces one's content on edit", async () => {
    const calls = stub(200);
    open(null, [NOTE, { ...NOTE, id: 8, title: "前の週", start_date: "2026-07-27", end_date: "2026-08-02" }]);
    expect(screen.getByText(/平和記念式典 交通規制/)).toBeInTheDocument();
    expect(screen.queryByText(/前の週/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    expect(screen.getByLabelText("Title")).toHaveValue("平和記念式典 交通規制");
    fireEvent.change(screen.getByLabelText("To"), { target: { value: "2026-08-08" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(calls.find((c) => c.method === "PATCH")).toMatchObject({ url: "/api/admin/annotations/7", body: { end_date: "2026-08-08", body: "市中心部" } });
  });

  it("deletes a note after confirming", async () => {
    const calls = stub(204);
    vi.stubGlobal("confirm", vi.fn(() => true));
    open(null, [NOTE]);
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(calls.find((c) => c.method === "DELETE")?.url).toBe("/api/admin/annotations/7"));
  });

  it("shows the server's reason when a save is refused", async () => {
    stub(422);
    open("R1");
    fireEvent.click(screen.getByRole("button", { name: "Add note" }));
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "迂回" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("scope_id: not a route of the agency");
  });

  it("offers no add, edit or delete when the notes could not be read", () => {
    stub();
    open("R1", [NOTE], true);
    expect(screen.getByRole("status")).toHaveTextContent("The notes are not available just now");
    expect(screen.queryByRole("button", { name: "Add note" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
    expect(screen.getByRole("button", { name: "Close" })).toBeInTheDocument();
  });
});
