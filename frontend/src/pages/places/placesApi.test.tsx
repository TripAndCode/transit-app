import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { apiGet } from "../../api/client";
import { usePlaceSearch } from "./placesApi";

vi.mock("../../api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api/client")>()),
  apiGet: vi.fn(async () => ({ places: [], truncated: false })),
}));

function renderSearch(text: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return renderHook(() => usePlaceSearch(text), {
    wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>,
  });
}

describe("usePlaceSearch", () => {
  afterEach(() => {
    cleanup();
    vi.mocked(apiGet).mockClear();
  });

  it("asks for no more of the text than the API accepts", async () => {
    renderSearch("あ".repeat(80));
    await waitFor(() => expect(apiGet).toHaveBeenCalledOnce());
    const url = new URL(String(vi.mocked(apiGet).mock.calls[0][0]), "http://localhost");
    expect(url.searchParams.get("q")).toBe("あ".repeat(64));
  });
});
