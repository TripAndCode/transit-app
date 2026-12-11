import { Suspense } from "react";
import { describe, it, expect, afterEach, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { I18nextProvider } from "react-i18next";
import { QueryClientProvider, QueryClient } from "@tanstack/react-query";
import i18n from "../i18n";
import { Sidebar } from "./Sidebar";
import { ToastProvider } from "./ui/Toast";
import * as auth from "../api/auth";
import * as config from "../api/config";

// A module whose import never settles: the admin groups stay loading for the
// whole test, as on a cold load over a slow connection.
vi.mock("../pages/admin/AdminRailNav", () => new Promise(() => {}));

describe("Sidebar while the admin groups are still loading", () => {
  afterEach(() => vi.restoreAllMocks());

  it("keeps the page and the way back on screen rather than handing the app to the root fallback", () => {
    vi.spyOn(config, "useConfig").mockReturnValue({ data: { auth_enabled: true }, isLoading: false } as never);
    vi.spyOn(auth, "useSession").mockReturnValue({
      data: { email: "admin@example.test", name: "", role: "admin" },
      isLoading: false,
    } as never);
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <I18nextProvider i18n={i18n}>
          <ToastProvider>
            <MemoryRouter initialEntries={["/admin"]}>
              <Suspense fallback={<p>root fallback</p>}>
                <Sidebar />
                <p>pane</p>
              </Suspense>
            </MemoryRouter>
          </ToastProvider>
        </I18nextProvider>
      </QueryClientProvider>,
    );
    expect(screen.getByText("pane")).toBeVisible();
    expect(screen.getByRole("link", { name: "Back to analysis" })).toBeVisible();
    expect(screen.queryByText("root fallback")).toBeNull();
  });
});
