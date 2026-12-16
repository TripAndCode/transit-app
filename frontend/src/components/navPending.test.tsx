import { describe, it, expect, vi } from "vitest";
import { Suspense, addTransitionType, lazy } from "react";
import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, MemoryRouter, Outlet, RouterProvider, useLocation } from "react-router-dom";
import { renderWithProviders } from "../test/renderWithProviders";
import { NavPendingProvider, PendingNavLink } from "./navPending";

vi.mock("react", async (importOriginal) => ({ ...(await importOriginal<typeof import("react")>()), addTransitionType: vi.fn() }));

// A chunk that never arrives: the navigation stays pending for the whole test.
const NeverLoads = lazy(() => new Promise<never>(() => {}));

function Shell() {
  return (
    <NavPendingProvider>
      <nav>
        <PendingNavLink to="/slow">Slow screen</PendingNavLink>
        <PendingNavLink to="/other">Other screen</PendingNavLink>
        <PendingNavLink to="/slow" spinner={false}>
          Tab
        </PendingNavLink>
      </nav>
      <Suspense fallback={<p>fallback</p>}>
        <Outlet />
      </Suspense>
    </NavPendingProvider>
  );
}

function renderShell() {
  const router = createMemoryRouter(
    [
      {
        path: "/",
        element: <Shell />,
        children: [
          { index: true, element: <p>old page</p> },
          { path: "slow", element: <NeverLoads /> },
          { path: "other", element: <p>other page</p> },
        ],
      },
    ],
    { initialEntries: ["/"] },
  );
  renderWithProviders(<RouterProvider router={router} />);
  return router;
}

describe("PendingNavLink", () => {
  it("keeps the current page and shows progress while the next screen loads", async () => {
    renderShell();
    await userEvent.click(screen.getByRole("link", { name: /Slow screen/ }));
    expect(screen.getByText("old page")).toBeInTheDocument();
    expect(screen.queryByText("fallback")).not.toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Slow screen/ })).toHaveAttribute("aria-busy", "true");
    expect(screen.getByRole("link", { name: /Other screen/ })).not.toHaveAttribute("aria-busy");
  });

  it("marks its navigation as one, so only a screen change animates", async () => {
    renderShell();
    vi.mocked(addTransitionType).mockClear();
    await userEvent.click(screen.getByRole("link", { name: /Other screen/ }));
    expect(addTransitionType).toHaveBeenCalledWith("nav");
  });

  it("can leave the busy mark to the progress bar alone", async () => {
    renderShell();
    await userEvent.click(screen.getByRole("link", { name: "Tab" }));
    const tab = screen.getByRole("link", { name: "Tab" });
    expect(tab).toHaveAttribute("aria-busy", "true");
    expect(tab.querySelector("svg")).toBeNull();
    expect(screen.getByRole("progressbar")).toBeInTheDocument();
  });

  it("tells a screen reader the next screen is loading, and when it is not", async () => {
    renderShell();
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent("");
    await userEvent.click(screen.getByRole("link", { name: /Slow screen/ }));
    expect(screen.getByRole("status")).toHaveTextContent("Loading...");
  });

  it("shows no progress once a screen is in", async () => {
    renderShell();
    await userEvent.click(screen.getByRole("link", { name: /Other screen/ }));
    await act(async () => {});
    expect(screen.getByText("other page")).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("leaves a modified click to the browser", async () => {
    const router = renderShell();
    const user = userEvent.setup();
    await user.keyboard("{Meta>}");
    await user.click(screen.getByRole("link", { name: /Other screen/ }));
    await user.keyboard("{/Meta}");
    expect(router.state.location.pathname).toBe("/");
  });
});

describe("PendingNavLink current", () => {
  function renderAt(path: string, current: boolean) {
    const router = createMemoryRouter(
      [{ path: "*", element: <PendingNavLink to="/live" className="station" current={current}>Live</PendingNavLink> }],
      { initialEntries: [path] },
    );
    renderWithProviders(<RouterProvider router={router} />);
  }

  it("marks a link current on a screen that sits under it, not as the page it leads to", () => {
    renderAt("/bus-town", true);
    const link = screen.getByRole("link", { name: "Live" });
    expect(link).toHaveAttribute("aria-current", "true");
    expect(link).toHaveClass("station", "active");
    expect(link).toHaveAttribute("href", "/live");
  });

  it("leaves the link to its own route match otherwise", () => {
    renderAt("/bus-town", false);
    const link = screen.getByRole("link", { name: "Live" });
    expect(link).not.toHaveAttribute("aria-current");
    expect(link).not.toHaveClass("active");
  });

  it.each([
    ["/live", true],
    ["/live/", true],
    ["/live/map", true],
    ["/lively", false],
    ["/LIVE", true],
  ])("matches its own route on %s as a NavLink would: %s", (path, active) => {
    renderAt(path, false);
    const link = screen.getByRole("link", { name: "Live" });
    expect(link.getAttribute("aria-current")).toBe(active ? "page" : null);
    expect(link.classList.contains("active")).toBe(active);
  });

  it("keeps the same, focused anchor when following it ends the screen it was current for", async () => {
    function Station() {
      const { pathname } = useLocation();
      return (
        <PendingNavLink to="/live" className="station" current={pathname === "/bus-town"}>
          Live
        </PendingNavLink>
      );
    }
    const router = createMemoryRouter([{ path: "*", element: <Station /> }], { initialEntries: ["/bus-town"] });
    renderWithProviders(<RouterProvider router={router} />);
    const link = screen.getByRole("link", { name: "Live" });
    link.focus();
    await userEvent.keyboard("{Enter}");
    expect(router.state.location.pathname).toBe("/live");
    expect(screen.getByRole("link", { name: "Live" })).toBe(link);
    expect(link).toHaveFocus();
    expect(link).toHaveAttribute("aria-current", "page");
  });

  it("names its own route current in the caller's word, as a NavLink does", () => {
    renderWithProviders(
      <MemoryRouter initialEntries={["/live"]}>
        <PendingNavLink to="/live" current={false} aria-current="location">
          Live
        </PendingNavLink>
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Live" })).toHaveAttribute("aria-current", "location");
  });
});
