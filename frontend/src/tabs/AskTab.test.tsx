import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { renderWithProviders } from "../test/renderWithProviders";
import { AskTab } from "./AskTab";
import * as hooks from "../api/hooks";
import * as config from "../api/config";
import * as auth from "../api/auth";
import * as placeLabels from "../api/usePlaceLabels";
import { conversationsAnon } from "../api/conversationsAnon";
import type { ConvMessage } from "../api/types";
import { ShellSlotContext } from "../components/shellSlot";

function mutationStub(overrides: Partial<Record<string, unknown>> = {}) {
  return {
    mutate: vi.fn(),
    mutateAsync: vi.fn().mockResolvedValue(undefined),
    isPending: false,
    isError: false,
    error: null,
    reset: vi.fn(),
    ...overrides,
  } as never;
}

function mockAllHooks() {
  vi.spyOn(hooks, "useIsAuthenticated").mockReturnValue(false);
  vi.spyOn(hooks, "useIsLlmApproved").mockReturnValue(false);
  vi.spyOn(hooks, "useMigrateAnon").mockReturnValue(mutationStub());
  vi.spyOn(hooks, "useConversation").mockReturnValue({
    data: undefined,
    isPending: false,
    isError: false,
    refetch: vi.fn(),
  } as never);
  vi.spyOn(hooks, "useCreateConversation").mockReturnValue(mutationStub());
  vi.spyOn(hooks, "useAppendMessage").mockReturnValue(mutationStub());
  vi.spyOn(hooks, "useUpdateConversation").mockReturnValue(mutationStub());
  vi.spyOn(hooks, "useFollowup").mockReturnValue(mutationStub());
  vi.spyOn(hooks, "useFollowupEnabled").mockReturnValue({ data: { enabled: false, max_question_chars: 500 } } as never);
  vi.spyOn(hooks, "useRoutes").mockReturnValue({ data: [], isLoading: false } as never);
  vi.spyOn(hooks, "useConversations").mockReturnValue({ data: [], isLoading: false } as never);
  vi.spyOn(hooks, "useDeleteConversation").mockReturnValue(mutationStub());
  vi.spyOn(conversationsAnon, "exportAll").mockReturnValue([]);
  // The scope bar and the shell read these; a real fetch still in flight at teardown
  // settles into a React update after jsdom has gone.
  vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: [], isLoading: false } as never);
  vi.spyOn(hooks, "useScopeCoverage").mockReturnValue({ data: undefined } as never);
  vi.spyOn(hooks, "useScopeSummary").mockReturnValue({ data: undefined } as never);
  vi.spyOn(auth, "useSession").mockReturnValue({ data: null, isLoading: false } as never);
  vi.spyOn(config, "useConfig").mockReturnValue({ data: undefined } as never);
  vi.spyOn(config, "useFeatureOn").mockReturnValue(false);
  vi.spyOn(placeLabels, "usePlaceLabels").mockReturnValue({ stopName: () => undefined, settled: true, showIds: false });
}

function renderAskTab(initialPath = "/agencies/5/ask") {
  return renderWithProviders(
    <MemoryRouter initialEntries={[initialPath]}>
      <Routes>
        <Route path="/agencies/:agencyId/ask" element={<AskTab />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("AskTab layout", () => {
  beforeEach(() => {
    mockAllHooks();
    // jsdom doesn't implement scrollTo; AskTab calls it to reset scroll
    // position on a message-list change.
    Element.prototype.scrollTo = vi.fn();
  });

  it("titles the screen with the question it answers, then the conditions an analysis runs under", () => {
    const { container } = renderAskTab();
    const heading = screen.getByRole("heading", { level: 1, name: "Notebook" });
    expect(screen.getByText("Which analysis to run under the current conditions and keep on record.")).toBeInTheDocument();
    const conditions = container.querySelector(".ask-conditions");
    expect(conditions).toHaveTextContent(/^Analyses run under the conditions at the top of the screen\. Right now: /);
    expect(heading.compareDocumentPosition(conditions!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("names an open thread's own conditions, not the screen's", () => {
    vi.spyOn(hooks, "useConversation").mockReturnValue({
      data: {
        conversation: {
          conversation_id: "t1", user_id: null, agency_id: 5, title: "T",
          filter_ctx: { from_date: "2026-08-01", to_date: "2026-08-14", dow: "weekday" },
          pinned: false, created_at: "", updated_at: "",
        },
        messages: [],
      },
      isPending: false, isError: false, refetch: vi.fn(),
    } as never);
    const { container } = renderAskTab("/agencies/5/ask?conversation=t1&dow=weekend");
    const conditions = container.querySelector(".ask-conditions")!;
    expect(conditions.textContent).toMatch(/weekdays/i);
    expect(conditions.textContent).not.toMatch(/weekends/i);
  });

  it("states no conditions for an open thread until its own have loaded", () => {
    vi.spyOn(hooks, "useConversation").mockReturnValue({
      data: undefined, isPending: true, isError: false, refetch: vi.fn(),
    } as never);
    const { container } = renderAskTab("/agencies/5/ask?conversation=t1&dow=weekend");
    expect(container.querySelector(".ask-conditions")).toBeNull();
  });

  it("lays out the analyses to run beside the investigations so far, with no composer, before any message", () => {
    const { container } = renderAskTab();
    expect(container.querySelector(".ask-tool-menu")).toBeNull();
    expect(within(screen.getByRole("region", { name: "Run at once" })).getAllByRole("button", { name: "Run" }).length).toBeGreaterThan(0);
    expect(screen.getByRole("region", { name: "Analyses for one route" })).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Your investigations" })).getByRole("searchbox")).toBeInTheDocument();
  });

  it("offers another analysis after the conversation, once there are messages", () => {
    const messages: ConvMessage[] = [
      {
        message_id: 1,
        conversation_id: "t1",
        role: "user",
        chip_id: null,
        tool: null,
        args: null,
        signature_hash: null,
        result: null,
        rendered_summary: "Hi",
        created_at: "2026-09-01T00:00:00Z",
      },
    ];
    vi.spyOn(hooks, "useConversation").mockReturnValue({
      data: {
        conversation: {
          conversation_id: "t1",
          user_id: null,
          agency_id: 5,
          title: "T",
          filter_ctx: {},
          pinned: false,
          created_at: "",
          updated_at: "",
        },
        messages,
      },
      isPending: false,
      isError: false,
      refetch: vi.fn(),
    } as never);

    renderAskTab("/agencies/5/ask?conversation=t1");
    const another = screen.getByRole("button", { name: "Start another analysis" });
    const conversation = screen.getByText("Hi");
    expect(another.compareDocumentPosition(conversation) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Run at once" })).toBeNull();
  });
});

describe("AskTab follow-up box", () => {
  beforeEach(() => {
    mockAllHooks();
    Element.prototype.scrollTo = vi.fn();
  });

  function openResultThread(llmEnabled: boolean | undefined) {
    vi.spyOn(hooks, "useIsLlmApproved").mockReturnValue(true);
    vi.spyOn(hooks, "useFollowupEnabled").mockReturnValue({ data: { enabled: true, max_question_chars: 500 } } as never);
    vi.spyOn(config, "useFeatureOn").mockReturnValue(llmEnabled === true);
    vi.spyOn(hooks, "useConversation").mockReturnValue({
      data: {
        conversation: {
          conversation_id: "t1",
          user_id: 1,
          agency_id: 5,
          title: "T",
          filter_ctx: {},
          pinned: false,
          created_at: "",
          updated_at: "",
        },
        messages: [
          {
            message_id: 2,
            conversation_id: "t1",
            role: "assistant",
            chip_id: null,
            tool: "top_n",
            args: {},
            signature_hash: null,
            result: { kind: "table", summary: "s", rows: [["A"]], columns: ["route"] },
            rendered_summary: "Result",
            created_at: "2026-09-01T00:00:00Z",
          },
        ],
      },
      isPending: false,
      isError: false,
      refetch: vi.fn(),
    } as never);
    renderAskTab("/agencies/5/ask?conversation=t1");
  }

  it("shows the follow-up box when the deployment has a usable LLM provider", () => {
    openResultThread(true);
    expect(screen.getByPlaceholderText("Ask about this result...")).toBeInTheDocument();
  });

  it.each([false, undefined])("hides the follow-up box when /api/config llm_enabled is %s", (llmEnabled) => {
    openResultThread(llmEnabled);
    expect(screen.queryByPlaceholderText("Ask about this result...")).not.toBeInTheDocument();
  });
});

describe("AskTab investigations", () => {
  beforeEach(() => {
    mockAllHooks();
    Element.prototype.scrollTo = vi.fn();
  });

  function openInvestigation(messages: ConvMessage[]) {
    vi.spyOn(hooks, "useConversation").mockReturnValue({
      data: {
        conversation: {
          conversation_id: "t1",
          user_id: null,
          agency_id: 5,
          title: "Morning delays",
          filter_ctx: {},
          pinned: false,
          created_at: "",
          updated_at: "",
        },
        messages,
      },
      isPending: false,
      isError: false,
      refetch: vi.fn(),
    } as never);
    return renderAskTab("/agencies/5/ask?conversation=t1");
  }

  it("says an opened investigation has no steps yet, instead of looking unopened", () => {
    openInvestigation([]);
    expect(screen.getByText("This investigation has no steps yet. Pick an analysis to start.")).toBeInTheDocument();
  });

  it("leads back to the investigations from an open one, and offers no way back from the landing", async () => {
    openInvestigation([
      {
        message_id: 1,
        conversation_id: "t1",
        role: "user",
        chip_id: null,
        tool: null,
        args: null,
        signature_hash: null,
        result: null,
        rendered_summary: "Hi",
        created_at: "2026-09-01T00:00:00Z",
      },
    ]);
    const back = screen.getByRole("button", { name: /Your investigations/ });
    await userEvent.click(back);
    expect(screen.queryByRole("button", { name: /Your investigations/ })).toBeNull();
  });

  it("offers another analysis once there is one", () => {
    const { container } = openInvestigation([
      {
        message_id: 1,
        conversation_id: "t1",
        role: "user",
        chip_id: null,
        tool: null,
        args: null,
        signature_hash: null,
        result: null,
        rendered_summary: "Hi",
        created_at: "2026-09-01T00:00:00Z",
      },
    ]);
    expect(container.querySelector(".ask-tool-menu")).toBeNull();
    expect(screen.getByRole("button", { name: "Start another analysis" })).toBeInTheDocument();
  });

  it("starts another analysis from the landing under the investigation's own conditions", async () => {
    const none = { data: undefined, isPending: false, isError: false, refetch: vi.fn() };
    vi.spyOn(hooks, "useConversation").mockImplementation((_agencyId, conversationId) => (conversationId !== "t1" ? none : {
      data: {
        conversation: {
          conversation_id: "t1", user_id: null, agency_id: 5, title: "T",
          filter_ctx: { from_date: "2026-08-01", to_date: "2026-08-14", dow: "weekday" },
          pinned: false, created_at: "", updated_at: "",
        },
        messages: [
          {
            message_id: 1, conversation_id: "t1", role: "user", chip_id: null, tool: null, args: null,
            signature_hash: null, result: null, rendered_summary: "Hi", created_at: "2026-09-01T00:00:00Z",
          },
        ],
      },
      isPending: false, isError: false, refetch: vi.fn(),
    }) as never);
    const { container } = renderAskTab("/agencies/5/ask?conversation=t1&dow=weekend");
    await userEvent.click(screen.getByRole("button", { name: "Start another analysis" }));
    expect(screen.getByRole("region", { name: "Run at once" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Your investigations/ })).toBeNull();
    const conditions = container.querySelector(".ask-conditions")!;
    expect(conditions.textContent).toMatch(/weekdays/i);
    expect(conditions.textContent).not.toMatch(/weekends/i);
  });
});

describe("AskTab thinking state", () => {
  beforeEach(() => {
    mockAllHooks();
    Element.prototype.scrollTo = vi.fn();
  });

  const oneMessage: ConvMessage[] = [
    {
      message_id: 1,
      conversation_id: "t1",
      role: "user",
      chip_id: null,
      tool: null,
      args: null,
      signature_hash: null,
      result: null,
      rendered_summary: "Hi",
      created_at: "2026-09-01T00:00:00Z",
    },
  ];

  function openInvestigation(messages: ConvMessage[]) {
    vi.spyOn(hooks, "useConversation").mockReturnValue({
      data: {
        conversation: {
          conversation_id: "t1",
          user_id: null,
          agency_id: 5,
          title: "Morning delays",
          filter_ctx: {},
          pinned: false,
          created_at: "",
          updated_at: "",
        },
        messages,
      },
      isPending: false,
      isError: false,
      refetch: vi.fn(),
    } as never);
    return renderAskTab("/agencies/5/ask?conversation=t1");
  }

  it("shows two hidden skeleton lines alongside the accessible status text while a question is pending", () => {
    vi.spyOn(hooks, "useAppendMessage").mockReturnValue(mutationStub({ isPending: true }));
    openInvestigation(oneMessage);
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent("Thinking...");
    expect(status).toHaveAttribute("aria-live", "polite");
    const lines = status.querySelectorAll(".skeleton");
    expect(lines).toHaveLength(2);
    for (const line of lines) {
      expect(line.closest('[aria-hidden="true"]')).not.toBeNull();
    }
    // No spinner: the pending state is a calm skeleton, not a rotating glyph.
    expect(status.querySelector("svg")).not.toBeInTheDocument();
  });

  it("renders no thinking status when nothing is pending", () => {
    openInvestigation(oneMessage);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });
});

describe("AskTab dispatch failures", () => {
  beforeEach(() => {
    mockAllHooks();
    Element.prototype.scrollTo = vi.fn();
  });

  function firstInstantCard() {
    return within(screen.getByRole("region", { name: "Run at once" })).getAllByRole("button", { name: "Run" })[0];
  }

  it("shows a banner with a retry when creating the thread fails, instead of vanishing silently", async () => {
    const mutateAsync = vi.fn().mockRejectedValue(new Error("boom"));
    vi.spyOn(hooks, "useCreateConversation").mockReturnValue(mutationStub({ mutateAsync }));
    renderAskTab();
    await userEvent.click(firstInstantCard());
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(mutateAsync).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(mutateAsync).toHaveBeenCalledTimes(2));
  });

  it("shows a banner when appending the question to the thread fails", async () => {
    const mutate = vi.fn();
    const createMutateAsync = vi.fn().mockResolvedValue({ conversation_id: "t9" });
    vi.spyOn(hooks, "useCreateConversation").mockReturnValue(mutationStub({ mutateAsync: createMutateAsync }));
    vi.spyOn(hooks, "useAppendMessage").mockReturnValue(mutationStub({ mutate }));
    renderAskTab();
    await userEvent.click(firstInstantCard());
    await waitFor(() => expect(mutate).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    act(() => mutate.mock.calls[0][1].onError(new Error("503")));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    // The thread already exists: retrying adds the question to it rather than
    // creating a second thread.
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(mutate).toHaveBeenCalledTimes(2));
    expect(mutate.mock.calls[1][0].conversationId).toBe("t9");
    expect(createMutateAsync).toHaveBeenCalledTimes(1);
  });
});

describe("AskTab scope bar", () => {
  beforeEach(() => {
    mockAllHooks();
    Element.prototype.scrollTo = vi.fn();
  });

  it("seeds a new thread's conditions from the screen's scope", () => {
    renderAskTab("/agencies/5/ask?from=2026-09-01&to=2026-09-07&dow=weekend&time_band=morning");
    expect(screen.getByRole("button", { name: "Days weekends" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Time Morning (05–09)" })).toBeInTheDocument();
  });

  it("runs the route analyses on the scope's one route without a pick", () => {
    vi.spyOn(hooks, "useRoutes").mockReturnValue({
      data: [
        { route_id: "1", route_code: "J20", route_short_name: "J20", route_long_name: null, trip_headsigns: [] },
        { route_id: "2", route_code: "K01", route_short_name: "K01", route_long_name: null, trip_headsigns: [] },
      ],
      isLoading: false,
    } as never);
    renderAskTab("/agencies/5/ask?from=2026-09-01&to=2026-09-07&routes=K01");
    const routed = screen.getByRole("region", { name: "Analyses for one route" });
    expect(within(routed).getByRole("button", { name: "Route overview" })).toBeEnabled();
  });

  it("offers a thread that cannot be opened a retry, and leaves the way back to the investigations", () => {
    vi.spyOn(hooks, "useConversation").mockReturnValue({
      data: undefined, isPending: false, isError: true, refetch: vi.fn(),
    } as never);
    renderAskTab("/agencies/5/ask?conversation=t1");
    const status = screen.getByRole("status");
    expect(within(status).getAllByRole("button").map((b) => b.textContent)).toEqual(["Try again"]);
    expect(screen.getByRole("button", { name: /Your investigations/ })).toBeInTheDocument();
  });

  it("greys the screen's conditions a thread would not keep while no thread is open", () => {
    renderAskTab("/agencies/5/ask?from=2026-09-01&to=2026-09-07&stop=S1&late=120");
    expect(screen.getByRole("button", { name: /^Stop .*Not used on this screen$/ })).toHaveClass("scope-bar__control--unused");
    expect(screen.getByRole("button", { name: "On time within 2 min Not used on this screen" })).toHaveClass("scope-bar__control--unused");
    expect(screen.getByRole("button", { name: /^Period/ })).toBeInTheDocument();
  });

  it("shows an open thread's own conditions, with no tolerance, saved views or pin", () => {
    vi.spyOn(hooks, "useConversation").mockReturnValue({
      data: {
        conversation: {
          conversation_id: "t1", user_id: null, agency_id: 5, title: "T",
          filter_ctx: { from_date: "2026-08-01", to_date: "2026-08-14", dow: "weekday" },
          pinned: false, created_at: "", updated_at: "",
        },
        messages: [],
      },
      isPending: false, isError: false, refetch: vi.fn(),
    } as never);
    renderAskTab("/agencies/5/ask?conversation=t1&dow=weekend");
    expect(screen.getByRole("button", { name: "Days weekdays" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Days weekends" })).toBeNull();
    expect(screen.queryByRole("button", { name: /^On time/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Saved views/ })).toBeNull();
  });

  function renderInStrip() {
    const slot = document.createElement("div");
    document.body.append(slot);
    const view = renderWithProviders(
      <ShellSlotContext value={{ strip: true, slot }}>
        <MemoryRouter initialEntries={["/agencies/5/ask?from=2026-09-01&to=2026-09-07"]}>
          <Routes>
            <Route path="/agencies/:agencyId/ask" element={<AskTab />} />
          </Routes>
        </MemoryRouter>
      </ShellSlotContext>,
    );
    return { ...view, slot };
  }

  it("disables the bar in the strip while a question runs", () => {
    vi.spyOn(hooks, "useAppendMessage").mockReturnValue(mutationStub({ isPending: true }));
    const { slot } = renderInStrip();
    const bar = within(slot).getByRole("region", { name: "What you're viewing" });
    expect(within(bar).getByRole("button", { name: /^Period/ })).toBeDisabled();
    slot.remove();
  });

  it("leaves no empty padded box in the notebook's column once the bar is in the strip", () => {
    const { container, slot } = renderInStrip();
    const column = container.querySelector(".ask-conditions")!.nextElementSibling!;
    const emptyBoxes = [...column.children].filter((el) => el.childElementCount === 0 && el.textContent === "");
    expect(emptyBoxes).toEqual([]);
    slot.remove();
  });
});
