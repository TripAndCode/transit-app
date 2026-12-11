import { describe, it, expect, vi, afterEach } from "vitest";
import { renderHook, act, waitFor } from "@testing-library/react";
import { createElement } from "react";
import { QueryClient, QueryClientProvider, type UseQueryResult } from "@tanstack/react-query";
import i18n from "../i18n";
import {
  fetchAllAdminAudit,
  healthRefetchInterval,
  useAckBoardAlert,
  useAgencyDiagnostics,
  useArchitectureDoc,
  useArchitectureDocs,
  useBulkPatchUsers,
  useClearFeatureFlag,
  useCreateAgencyAdmin,
  useDeleteAgency,
  useDeleteUser,
  usePatchAgency,
  usePatchFeatureFlag,
  usePatchUser,
  useRefreshAgencyStatic,
  useRestoreAgency,
  useRevokeSession,
  useUpdateAgency,
  type AdminBoard,
  type AgencyHealthRow,
} from "./admin";

const mockApiPatch = vi.fn();
const mockApiPost = vi.fn();
const mockApiGet = vi.fn();
const mockApiDelete = vi.fn();
vi.mock("./client", () => ({
  apiDelete: (...args: unknown[]) => mockApiDelete(...args),
  apiGet: (...args: unknown[]) => mockApiGet(...args),
  apiPatch: (...args: unknown[]) => mockApiPatch(...args),
  apiPost: (...args: unknown[]) => mockApiPost(...args),
}));

describe("usePatchUser", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    mockApiPatch.mockReset();
  });

  it("PATCHes the user and invalidates the admin user list and detail queries on success", async () => {
    mockApiPatch.mockResolvedValue({ user_id: 5, role: "admin" });
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");
    const { result } = renderHook(() => usePatchUser(), {
      wrapper: ({ children }) => createElement(QueryClientProvider, { client: queryClient }, children),
    });

    let outcome: Awaited<ReturnType<typeof result.current.mutateAsync>> | undefined;
    await act(async () => {
      outcome = await result.current.mutateAsync({ uid: 5, body: { role: "admin" } });
    });

    expect(mockApiPatch).toHaveBeenCalledWith("/api/admin/users/5", { role: "admin" });
    expect(outcome).toEqual({ user_id: 5, role: "admin" });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["adminUsers"] });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["adminUser"] });
  });

  it("does not invalidate anything when the PATCH fails", async () => {
    mockApiPatch.mockRejectedValue(new Error("boom"));
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");
    const { result } = renderHook(() => usePatchUser(), {
      wrapper: ({ children }) => createElement(QueryClientProvider, { client: queryClient }, children),
    });

    await act(async () => {
      await expect(result.current.mutateAsync({ uid: 5, body: { role: "admin" } })).rejects.toThrow("boom");
    });

    expect(invalidateSpy).not.toHaveBeenCalled();
  });
});

function renderWithClient<T>(hook: () => T) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");
  const { result } = renderHook(hook, {
    wrapper: ({ children }) => createElement(QueryClientProvider, { client: queryClient }, children),
  });
  return { result, invalidateSpy };
}

type MutationCall = () => () => Promise<unknown>;

describe.each<[string, MutationCall]>([
  [
    "usePatchUser",
    () => {
      const m = usePatchUser();
      return () => m.mutateAsync({ uid: 5, body: { suspended: true } });
    },
  ],
  [
    "useBulkPatchUsers",
    () => {
      const m = useBulkPatchUsers();
      return () => m.mutateAsync({ ids: [5, 6], patch: { suspended: true } });
    },
  ],
  [
    "useDeleteUser",
    () => {
      const m = useDeleteUser();
      return () => m.mutateAsync(5);
    },
  ],
])("%s", (_name, hook) => {
  afterEach(() => {
    mockApiPatch.mockReset();
    mockApiDelete.mockReset();
  });

  it("refetches the sessions and the board, which a suspend, an approval or a delete changes server-side", async () => {
    mockApiPatch.mockResolvedValue({});
    mockApiDelete.mockResolvedValue(undefined);
    const { result, invalidateSpy } = renderWithClient(hook);

    await act(async () => {
      await result.current();
    });

    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["adminUserSessions"] });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["adminBoard"] });
  });
});

describe.each<[string, MutationCall]>([
  [
    "useCreateAgencyAdmin",
    () => {
      const m = useCreateAgencyAdmin();
      return () => m.mutateAsync({ agency_name: "A", feed_url: "https://x/rt" });
    },
  ],
  [
    "usePatchAgency",
    () => {
      const m = usePatchAgency();
      return () => m.mutateAsync({ id: 8, body: { feed_url: "https://y/rt" } });
    },
  ],
  [
    "useDeleteAgency",
    () => {
      const m = useDeleteAgency();
      return () => m.mutateAsync(8);
    },
  ],
  [
    "useRestoreAgency",
    () => {
      const m = useRestoreAgency();
      return () => m.mutateAsync(8);
    },
  ],
])("%s", (_name, hook) => {
  afterEach(() => {
    mockApiPatch.mockReset();
    mockApiPost.mockReset();
    mockApiDelete.mockReset();
  });

  it("refetches the RT-coverage health and diagnostics, which a new or repointed feed changes", async () => {
    mockApiPatch.mockResolvedValue({});
    mockApiPost.mockResolvedValue({});
    mockApiDelete.mockResolvedValue(undefined);
    const { result, invalidateSpy } = renderWithClient(hook);

    await act(async () => {
      await result.current();
    });

    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["adminAgenciesHealth"] });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["adminAgencyDiagnostics"] });
  });
});

describe("useRevokeSession", () => {
  afterEach(() => mockApiDelete.mockReset());

  it("refetches the session list when the revoke fails, since a 404 means the row is already gone", async () => {
    mockApiDelete.mockRejectedValue(new Error("session not found"));
    const { result, invalidateSpy } = renderWithClient(() => useRevokeSession(5));

    await act(async () => {
      await expect(result.current.mutateAsync("abcd1234")).rejects.toThrow("session not found");
    });

    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["adminUserSessions", 5] });
  });
});

describe("useAckBoardAlert", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    mockApiPost.mockReset();
  });

  const alert = (key: string, acked = false) => ({
    level: "warn" as const,
    code: "agency_stale",
    params: {},
    text: key,
    href: null,
    key,
    acked,
  });

  function setup() {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const board: AdminBoard = { collectors: [], freshness: [], migrations: null, runs: [], alerts: [alert("a1"), alert("b2")] };
    queryClient.setQueryData(["adminBoard"], board);
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");
    const { result } = renderHook(() => useAckBoardAlert(), {
      wrapper: ({ children }) => createElement(QueryClientProvider, { client: queryClient }, children),
    });
    return { queryClient, invalidateSpy, result };
  }

  it("POSTs the acknowledgement and marks that alert acknowledged in the cached board at once", async () => {
    mockApiPost.mockResolvedValue(undefined);
    const { queryClient, invalidateSpy, result } = setup();
    await act(async () => {
      await result.current.mutateAsync("a1");
    });
    expect(mockApiPost).toHaveBeenCalledWith("/api/admin/board/alerts/a1/ack", {});
    const alerts = queryClient.getQueryData<AdminBoard>(["adminBoard"])!.alerts;
    expect(alerts.map((a) => [a.key, a.acked])).toEqual([["a1", true], ["b2", false]]);
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["adminBoard"] });
  });

  it("leaves the cached board alone when the acknowledgement fails", async () => {
    mockApiPost.mockRejectedValue(new Error("403"));
    const { queryClient, result } = setup();
    await act(async () => {
      await expect(result.current.mutateAsync("a1")).rejects.toThrow("403");
    });
    expect(queryClient.getQueryData<AdminBoard>(["adminBoard"])!.alerts.every((a) => !a.acked)).toBe(true);
  });
});

describe("fetchAllAdminAudit", () => {
  afterEach(() => mockApiGet.mockReset());

  const item = (n: number) => ({ at: "2026-09-20T12:00:00Z", action: `a${n}`, target_type: "user", target_id: String(n) });

  it("is not truncated when the last page has no further cursor", async () => {
    mockApiGet
      .mockResolvedValueOnce({ items: [item(1)], next_cursor: "c2" })
      .mockResolvedValueOnce({ items: [item(2)], next_cursor: null });
    const result = await fetchAllAdminAudit({});
    expect(result.items).toHaveLength(2);
    expect(result.truncated).toBe(false);
  });

  it("reports truncation when the page cap is hit with a cursor still set", async () => {
    mockApiGet.mockResolvedValue({ items: [item(1)], next_cursor: "more" });
    const result = await fetchAllAdminAudit({}, 3);
    expect(mockApiGet).toHaveBeenCalledTimes(3);
    expect(result.items).toHaveLength(3);
    expect(result.truncated).toBe(true);
  });

  it("is not truncated when the final allowed page is also the last one", async () => {
    mockApiGet.mockResolvedValue({ items: [item(1)], next_cursor: null });
    const result = await fetchAllAdminAudit({}, 1);
    expect(result.truncated).toBe(false);
  });
});

describe("healthRefetchInterval", () => {
  const row = (over: Partial<AgencyHealthRow>) => ({ in_flight: false, latest_run: null, ...over }) as AgencyHealthRow;
  const run = (status: "running" | "ok" | "error" | "skipped") => ({
    run_id: 1,
    kind: "update",
    status,
    started_at: "2026-10-13T05:00:00Z",
    finished_at: status === "running" ? null : "2026-10-13T05:04:00Z",
    error: null,
    steps: [],
  });

  it("polls every few seconds while an operator's run is in flight", () => {
    expect(healthRefetchInterval([row({}), row({ in_flight: true, latest_run: run("running") })])).toBe(3_000);
  });

  it("polls slowly while only another job, such as a cron sweep, holds an agency", () => {
    expect(healthRefetchInterval([row({ in_flight: true, latest_run: run("ok") })])).toBe(30_000);
  });

  it("stops once nothing is in flight, even for a run row its dead process left running", () => {
    expect(healthRefetchInterval([row({ latest_run: run("ok") }), row({ latest_run: run("error") })])).toBe(false);
    expect(healthRefetchInterval([row({ in_flight: false, latest_run: run("running") })])).toBe(false);
    expect(healthRefetchInterval(undefined)).toBe(false);
  });
});

describe.each([
  ["useUpdateAgency", useUpdateAgency, "/api/admin/agencies/8/update"],
  ["useRefreshAgencyStatic", useRefreshAgencyStatic, "/api/admin/agencies/8/refresh-static"],
] as const)("%s", (_name, hook, path) => {
  afterEach(() => mockApiPost.mockReset());

  it("starts the run and refetches the health snapshot so its progress shows at once", async () => {
    mockApiPost.mockResolvedValue({ status: "started", run_id: 77 });
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");
    const { result } = renderHook(() => hook(), {
      wrapper: ({ children }) => createElement(QueryClientProvider, { client: queryClient }, children),
    });

    await act(async () => {
      await result.current.mutateAsync(8);
    });

    expect(mockApiPost).toHaveBeenCalledWith(path, {});
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["adminAgenciesHealth"] });
  });
});

describe("useAgencyDiagnostics", () => {
  afterEach(() => mockApiGet.mockReset());

  it("re-reads when the agency's run ends, keeping the bundle up meanwhile, but never another agency's", async () => {
    mockApiGet.mockResolvedValueOnce({ agency_id: 1, version: "before" });
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { result, rerender } = renderHook(
      ({ id, finished }: { id: number; finished: string | null }) => useAgencyDiagnostics(id, finished),
      {
        initialProps: { id: 1, finished: null as string | null },
        wrapper: ({ children }) => createElement(QueryClientProvider, { client: queryClient }, children),
      },
    );
    await waitFor(() => expect(result.current.data).toEqual({ agency_id: 1, version: "before" }));

    mockApiGet.mockReturnValue(new Promise(() => {}));
    rerender({ id: 1, finished: "2026-10-13T05:04:28Z" });
    expect(mockApiGet).toHaveBeenCalledTimes(2);
    expect(result.current.data).toEqual({ agency_id: 1, version: "before" });

    rerender({ id: 2, finished: "2026-10-13T05:04:28Z" });
    expect(result.current.data).toBeUndefined();
  });
});

describe("feature flag mutations", () => {
  afterEach(() => vi.clearAllMocks());

  function client() {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
    const invalidate = vi.spyOn(qc, "invalidateQueries");
    const wrapper = ({ children }: { children: React.ReactNode }) => createElement(QueryClientProvider, { client: qc }, children);
    return { invalidate, wrapper };
  }

  it("re-reads the public config after a flag is patched, since the SPA gates screens on it", async () => {
    mockApiPatch.mockResolvedValue({});
    const { invalidate, wrapper } = client();
    const { result } = renderHook(() => usePatchFeatureFlag(), { wrapper });
    await act(async () => result.current.mutate({ key: "weather_ingest_enabled", value: true, reason: "r" }));
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["config"] }));
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["adminFlags"] });
  });

  it("re-reads the public config after an override is cleared", async () => {
    mockApiDelete.mockResolvedValue({});
    const { invalidate, wrapper } = client();
    const { result } = renderHook(() => useClearFeatureFlag(), { wrapper });
    await act(async () => result.current.mutate({ key: "weather_ingest_enabled" }));
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["config"] }));
  });
});

// Both endpoints serve the doc in the request's Accept-Language, so a cached
// copy must not survive a language switch.
describe("architecture doc hooks", () => {
  afterEach(() => mockApiGet.mockReset());

  it.each<[string, () => UseQueryResult<unknown>, unknown]>([
    ["useArchitectureDocs", () => useArchitectureDocs(), []],
    ["useArchitectureDoc", () => useArchitectureDoc("ask-tab"), { slug: "ask-tab", title: "Ask", content: "" }],
  ])("%s fetches again after a language switch", async (_name, useHook, response) => {
    mockApiGet.mockResolvedValue(response);
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { result } = renderHook(useHook, {
      wrapper: ({ children }) => createElement(QueryClientProvider, { client: queryClient }, children),
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(mockApiGet).toHaveBeenCalledTimes(1);
    const before = i18n.language;
    const other = before.startsWith("ja") ? "en" : "ja";
    try {
      await act(async () => {
        await i18n.changeLanguage(other);
      });
      await waitFor(() => expect(mockApiGet).toHaveBeenCalledTimes(2));
    } finally {
      await act(async () => {
        await i18n.changeLanguage(before);
      });
    }
  });
});
