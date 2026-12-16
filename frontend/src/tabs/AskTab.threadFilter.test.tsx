import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { renderWithProviders } from "../test/renderWithProviders";
import * as hooks from "../api/hooks";
import { conversationsAnon } from "../api/conversationsAnon";
import { resetThreadFilterSaves } from "../api/threadFilterSaver";
import type { Conversation } from "../api/types";
import { AskTab } from "./AskTab";

const session = vi.hoisted(() => ({ signedIn: true }));
const client = vi.hoisted(() => ({
  patches: [] as { path: string; body: { filter_ctx: unknown }; resolve: () => void; reject: (e: unknown) => void }[],
  autoResolve: false,
  /** The thread's filter as the server holds it: the last PATCH that landed. */
  stored: {} as unknown,
  messages: [] as unknown[],
}));

vi.mock("../api/auth", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/auth")>()),
  useSession: () => ({ data: session.signedIn ? { user_id: 1 } : null, isPending: false }),
}));

const THREAD: Conversation = {
  conversation_id: "t1",
  user_id: 1,
  agency_id: 5,
  title: "Thread one",
  filter_ctx: {},
  pinned: false,
  created_at: "2026-11-16T00:00:00Z",
  updated_at: "2026-11-16T00:00:00Z",
};

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    apiGet: vi.fn((path: string) => {
      if (path === "/api/5/conversations/t1") return Promise.resolve({ ...THREAD, filter_ctx: client.stored });
      if (path === "/api/5/conversations/t1/messages") return Promise.resolve(client.messages);
      if (path.startsWith("/api/5/conversations")) return Promise.resolve([THREAD]);
      return new Promise(() => {});
    }),
    apiPatch: vi.fn(
      (path: string, body: { filter_ctx: unknown }) =>
        new Promise((resolve, reject) => {
          const land = () => {
            client.stored = body.filter_ctx;
            resolve({ ...THREAD, filter_ctx: body.filter_ctx });
          };
          client.patches.push({ path, body, resolve: land, reject });
          if (client.autoResolve) land();
        }),
    ),
    apiDelete: vi.fn(() => Promise.resolve({ ok: true })),
  };
});

function stub(overrides: Record<string, unknown> = {}) {
  return { mutate: vi.fn(), mutateAsync: vi.fn(), isPending: false, isError: false, error: null, reset: vi.fn(), ...overrides } as never;
}

let appendMutate: ReturnType<typeof vi.fn>;

beforeEach(() => {
  session.signedIn = true;
  client.patches = [];
  client.autoResolve = false;
  client.stored = {};
  client.messages = [];
  localStorage.clear();
  Element.prototype.scrollTo = vi.fn();
  appendMutate = vi.fn();
  vi.spyOn(hooks, "useAppendMessage").mockReturnValue(stub({ mutate: appendMutate }));
  vi.spyOn(hooks, "useCreateConversation").mockReturnValue(stub());
  vi.spyOn(hooks, "useFollowup").mockReturnValue(stub());
  vi.spyOn(hooks, "useFollowupEnabled").mockReturnValue({ data: { enabled: false, max_question_chars: 500 } } as never);
  vi.spyOn(hooks, "useIsLlmApproved").mockReturnValue(false);
  vi.spyOn(hooks, "useMigrateAnon").mockReturnValue(stub());
  vi.spyOn(hooks, "useRoutes").mockReturnValue({ data: [], isLoading: false } as never);
  vi.spyOn(conversationsAnon, "exportAll").mockReturnValue([]);
});

afterEach(() => {
  vi.restoreAllMocks();
  resetThreadFilterSaves();
});

function tree(conversation = "t1") {
  return (
    <MemoryRouter initialEntries={[`/agencies/5/ask?conversation=${conversation}`]}>
      <Routes>
        <Route path="/agencies/:agencyId/ask" element={<AskTab />} />
      </Routes>
    </MemoryRouter>
  );
}

async function pick(token: string, choice: string) {
  await userEvent.click(await screen.findByRole("button", { name: token }));
  await userEvent.click(screen.getByRole("radio", { name: choice }));
}

function runCard() {
  return within(screen.getByRole("region", { name: "Run at once" })).getAllByRole("button", { name: "Run" })[0];
}

const patchedFilters = () => client.patches.map((p) => p.body.filter_ctx);

function threadInHistory() {
  return screen.findByRole("button", { name: /Thread one/ });
}

describe("AskTab thread filter saves", () => {
  it("saves a burst of edits as at most two PATCHes, ending with the last value", async () => {
    renderWithProviders(tree());
    await pick("Days All", "Weekdays");
    await pick("Time All day", "Evening (17–20)");
    await pick("Days weekdays", "Weekend");
    expect(screen.getByRole("button", { name: "Days weekends" })).toBeInTheDocument();
    expect(patchedFilters()).toEqual([expect.objectContaining({ dow: "weekday" })]);

    await act(async () => client.patches[0].resolve());
    await waitFor(() => expect(client.patches).toHaveLength(2));
    expect(patchedFilters()[1]).toMatchObject({ dow: "weekend", time_band: "evening" });
    await act(async () => client.patches[1].resolve());
    expect(client.patches).toHaveLength(2);
  });

  it("shows, after a re-pick of the open thread, the filter the dispatch then saves", async () => {
    renderWithProviders(tree());
    await pick("Days All", "Weekdays");
    await userEvent.click(await threadInHistory());
    expect(screen.getByRole("button", { name: "Days weekdays" })).toBeInTheDocument();

    await userEvent.click(runCard());
    expect(appendMutate).not.toHaveBeenCalled();
    await act(async () => client.patches[0].resolve());
    await waitFor(() => expect(appendMutate).toHaveBeenCalledTimes(1));
    expect(patchedFilters().at(-1)).toMatchObject({ dow: "weekday" });
    expect(screen.getByRole("button", { name: "Days weekdays" })).toBeInTheDocument();
  });

  it("raises no alert when the open thread is deleted while its save is in flight", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderWithProviders(tree());
    await pick("Days All", "Weekdays");
    const history = await threadInHistory();
    await userEvent.click(within(history.parentElement!).getByRole("button", { name: "More options" }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Delete" }));
    await act(async () => client.patches[0].reject(new Error("404")));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps a remounted screen's save behind the one still in flight", async () => {
    const first = renderWithProviders(tree());
    await pick("Days All", "Weekdays");
    first.unmount();

    renderWithProviders(tree());
    await pick("Days weekdays", "Weekend");
    expect(client.patches).toHaveLength(1);
    await act(async () => client.patches[0].resolve());
    await waitFor(() => expect(client.patches).toHaveLength(2));
    expect(patchedFilters()).toEqual([expect.objectContaining({ dow: "weekday" }), expect.objectContaining({ dow: "weekend" })]);
  });

  it("writes a signed-out reader's edit to this browser at once", async () => {
    session.signedIn = false;
    const thread = conversationsAnon.create(5, "Local thread");
    renderWithProviders(tree(thread.client_id));
    await pick("Days All", "Weekdays");
    expect(conversationsAnon.get(thread.client_id, 5)?.filter_ctx).toMatchObject({ dow: "weekday" });
  });

  it("blocks the dispatch when the save failed, and its retry saves again and asks once", async () => {
    renderWithProviders(tree());
    await pick("Days All", "Weekdays");
    await act(async () => client.patches[0].reject(new Error("save failed")));

    await userEvent.click(runCard());
    await waitFor(() => expect(client.patches).toHaveLength(2));
    await act(async () => client.patches[1].reject(new Error("save failed again")));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(appendMutate).not.toHaveBeenCalled();

    client.autoResolve = true;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(appendMutate).toHaveBeenCalledTimes(1));
    expect(patchedFilters()).toHaveLength(3);
    expect(patchedFilters()[2]).toMatchObject({ dow: "weekday" });
  });

  it("sends one question for a double press while the save is still landing", async () => {
    renderWithProviders(tree());
    await pick("Days All", "Weekdays");
    const card = runCard();
    fireEvent.click(card);
    fireEvent.click(card);
    await act(async () => client.patches[0].resolve());
    await waitFor(() => expect(appendMutate).toHaveBeenCalledTimes(1));
    await act(async () => {});
    expect(appendMutate).toHaveBeenCalledTimes(1);
  });
});

describe("AskTab next-step re-run", () => {
  const ANSWERED = {
    dow: "weekday",
    time_band: "all",
    service: "all",
    from_date: "2026-08-01",
    to_date: "2026-08-14",
    routes: [],
  };

  beforeEach(() => {
    client.stored = { dow: "weekend" };
    client.messages = [
      {
        message_id: 2,
        conversation_id: "t1",
        role: "assistant",
        chip_id: null,
        tool: "top_n",
        args: { n: 5 },
        signature_hash: null,
        result: { kind: "table", summary: "s", rows: [["A"]], columns: ["route"], series: null, pairs: null },
        rendered_summary: null,
        conditions: ANSWERED,
        created_at: "2026-11-16T00:00:00Z",
      },
    ];
  });

  it("asks the same analysis again at the morning peak, under the result's own conditions, once they are saved", async () => {
    renderWithProviders(tree());
    await userEvent.click(await screen.findByRole("button", { name: "View morning peak only" }));

    expect(appendMutate).not.toHaveBeenCalled();
    expect(patchedFilters()).toEqual([
      expect.objectContaining({ dow: "weekday", time_band: "morning", from_date: "2026-08-01", to_date: "2026-08-14" }),
    ]);
    await act(async () => client.patches[0].resolve());
    await waitFor(() => expect(appendMutate).toHaveBeenCalledTimes(1));
    expect(appendMutate.mock.calls[0][0]).toMatchObject({
      tool: "top_n",
      args: { n: 5 },
      user_summary: "View morning peak only",
      filter_ctx: { dow: "weekday", time_band: "morning", from_date: "2026-08-01", to_date: "2026-08-14" },
    });
  });

  it("saves and asks once for a double press", async () => {
    renderWithProviders(tree());
    const chip = await screen.findByRole("button", { name: "View morning peak only" });
    fireEvent.click(chip);
    fireEvent.click(chip);
    await act(async () => client.patches[0].resolve());
    await waitFor(() => expect(appendMutate).toHaveBeenCalledTimes(1));
    await act(async () => {});
    expect(appendMutate).toHaveBeenCalledTimes(1);
    expect(client.patches).toHaveLength(1);
  });

  it("does not ask again while the first question is still being answered", async () => {
    let pending = false;
    appendMutate.mockImplementation(() => { pending = true; });
    vi.mocked(hooks.useAppendMessage).mockImplementation(() => stub({ mutate: appendMutate, isPending: pending }));
    renderWithProviders(tree());
    fireEvent.click(await screen.findByRole("button", { name: "View morning peak only" }));
    await act(async () => client.patches[0].resolve());
    await waitFor(() => expect(appendMutate).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByRole("button", { name: "View morning peak only" }));
    await act(async () => {});
    expect(appendMutate).toHaveBeenCalledTimes(1);
    expect(client.patches).toHaveLength(1);
  });

  it("asks the same question over the period before, under the result's own conditions, named by the question and the change", async () => {
    const answer = client.messages[0] as Record<string, unknown>;
    client.messages = [
      { ...answer, message_id: 1, role: "user", tool: null, args: null, result: null,
        rendered_summary: "Which routes ran late?", conditions: null },
      answer,
    ];
    renderWithProviders(tree());
    await userEvent.click(await screen.findByRole("button", { name: "Compare with the period before" }));

    expect(patchedFilters()).toEqual([
      expect.objectContaining({ dow: "weekday", from_date: "2026-07-18", to_date: "2026-07-31" }),
    ]);
    await act(async () => client.patches[0].resolve());
    await waitFor(() => expect(appendMutate).toHaveBeenCalledTimes(1));
    expect(appendMutate.mock.calls[0][0]).toMatchObject({
      tool: "top_n",
      args: { n: 5 },
      user_summary: "Which routes ran late? · Compare with the period before",
      filter_ctx: { dow: "weekday", from_date: "2026-07-18", to_date: "2026-07-31" },
    });
  });

  it("shifts the answer's own dates and keeps its recorded conditions", async () => {
    const answer = client.messages[0] as Record<string, unknown>;
    client.messages = [{ ...answer, args: { n: 5, from_date: "2026-08-15", to_date: "2026-08-28" } }];
    renderWithProviders(tree());
    await userEvent.click(await screen.findByRole("button", { name: "Compare with the period before" }));
    await act(async () => client.patches[0].resolve());
    await waitFor(() => expect(appendMutate).toHaveBeenCalledTimes(1));
    expect(appendMutate.mock.calls[0][0]).toMatchObject({
      tool: "top_n",
      args: { n: 5, from_date: "2026-08-01", to_date: "2026-08-14" },
      filter_ctx: { dow: "weekday" },
    });
  });
});
