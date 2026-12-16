import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { I18nextProvider } from "react-i18next";
import { QueryClientProvider, QueryClient } from "@tanstack/react-query";
import i18n from "../i18n";
import { Sidebar } from "./Sidebar";
import { ToastProvider } from "./ui/Toast";
import { clearLastAgency, writeLastAgency } from "../api/lastAgency";
import * as auth from "../api/auth";
import * as config from "../api/config";
import { rememberScreenScope } from "../api/screenScope";
import * as hooks from "../api/hooks";
import { togglePinnedRoute } from "../api/pinnedRoutes";
import { blockStorage } from "../test/blockStorage";

const RAIL_ORDER = ["Pulse", "Routes", "Time", "Why", "Compare", "Live", "Reports"];

const adminUsersCalls = vi.fn();

vi.mock("../api/admin", () => ({
  useAdminUsers: (params: unknown) => {
    adminUsersCalls(params);
    return { data: { total: 0 } };
  },
}));

function asAdmin() {
  vi.spyOn(config, "useConfig").mockReturnValue({ data: { auth_enabled: true }, isLoading: false } as never);
  vi.spyOn(auth, "useSession").mockReturnValue({
    data: { email: "admin@example.test", name: "", role: "admin" },
    isLoading: false,
  } as never);
}

function mockMatchMedia(matches: boolean) {
  vi.spyOn(window, "matchMedia").mockReturnValue({
    matches,
    media: "(max-width: 640px)",
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  } as unknown as MediaQueryList);
}

function renderSidebar(path = "/agencies/1/live") {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <I18nextProvider i18n={i18n}>
        <ToastProvider>
          <MemoryRouter initialEntries={[path]}>
            <Routes>
              <Route path="/agencies/:agencyId/*" element={<Sidebar />} />
              <Route path="/help" element={<Sidebar />} />
              <Route path="/admin/*" element={<Sidebar />} />
              <Route path="/model" element={<Sidebar />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </I18nextProvider>
    </QueryClientProvider>
  );
}

describe("Sidebar", () => {
  beforeEach(() => sessionStorage.clear());

  it("renders the seven destinations in rail order, under the search", () => {
    renderSidebar();
    const nav = screen.getByRole("navigation", { name: "Destinations" });
    const links = within(nav).getAllByRole("link");
    expect(links).toHaveLength(RAIL_ORDER.length);
    expect(RAIL_ORDER.map((name) => links.indexOf(within(nav).getByRole("link", { name })))).toEqual(RAIL_ORDER.map((_, i) => i));
    expect(screen.queryByRole("button", { name: /Open the command palette/ })).toBeNull();
    const search = screen.getByRole("button", { name: "Search routes, reports and screens" });
    expect(search.compareDocumentPosition(nav) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it.each([
    ["en", "Compare"],
    ["ja", "比較"],
  ])("names Compare on the %s rail exactly as the page heading does", async (lang, name) => {
    await i18n.changeLanguage(lang);
    try {
      renderSidebar();
      const link = within(screen.getByRole("navigation", { name: i18n.t("nav.destinations_label") })).getByRole("link", { name });
      expect(link.querySelector(".rail-name")).toHaveTextContent(new RegExp(`^${name}$`));
      expect(link.querySelector(".rail-name")).not.toHaveAttribute("title");
    } finally {
      await i18n.changeLanguage("en");
    }
  });

  it("files Bus Town under Live: no station of its own, and Live is current while it shows", () => {
    renderSidebar("/agencies/1/bus-town");
    const nav = screen.getByRole("navigation", { name: "Destinations" });
    expect(within(nav).queryByRole("link", { name: "Bus Town" })).toBeNull();
    expect(within(nav).getByRole("link", { name: "Live" })).toHaveAttribute("aria-current", "true");
    expect(within(nav).getByRole("link", { name: "Pulse" })).not.toHaveAttribute("aria-current");
  });

  it("keeps its destinations on Help, leading back to the last chosen agency", () => {
    writeLastAgency(3);
    try {
      renderSidebar("/help");
      const nav = screen.getByRole("navigation", { name: "Destinations" });
      expect(within(nav).getByRole("link", { name: "Pulse" }).getAttribute("href")).toMatch(/^\/agencies\/3\/pulse/);
    } finally {
      clearLastAgency();
    }
  });

  describe("each screen keeps its own filters", () => {
    it("keeps a visible Notebook entry below the destinations, without the current screen's filters", () => {
      renderSidebar("/agencies/8/live?from=2026-06-01&to=2026-06-07");
      expect(screen.getByRole("link", { name: "Notebook" })).toHaveAttribute("href", "/agencies/8/ask");
    });

    it("points Live, the screen on show, at its own current filters", () => {
      renderSidebar("/agencies/8/live?from=2026-06-01&to=2026-06-07");
      expect(screen.getByRole("link", { name: "Live" })).toHaveAttribute("href", "/agencies/8/live?from=2026-06-01&to=2026-06-07");
    });

    it.each([
      ["Routes", "routes"],
      ["Time", "time"],
      ["Reports", "reports"],
    ])("points %s at the agency's %s screen without the current screen's filters", (name, dest) => {
      renderSidebar("/agencies/8/live?from=2026-06-01&to=2026-06-07");
      expect(screen.getByRole("link", { name })).toHaveAttribute("href", `/agencies/8/${dest}`);
    });

    it("reopens a screen with the filters it last showed", () => {
      rememberScreenScope("8", "routes", "routes=W54");
      renderSidebar("/agencies/8/live?dow=weekend");
      expect(screen.getByRole("link", { name: "Routes" })).toHaveAttribute("href", "/agencies/8/routes?routes=W54");
      expect(screen.getByRole("link", { name: "Time" })).toHaveAttribute("href", "/agencies/8/time");
    });
  });

  it("leaves data freshness to the shell strip", () => {
    renderSidebar();
    expect(screen.queryByText("Data status")).toBeNull();
  });

  it("marks Routes active on a route dossier", () => {
    renderSidebar("/agencies/8/routes/50?routes=50");
    expect(screen.getByRole("link", { name: "Routes" }).getAttribute("aria-current")).toBe("page");
  });

  it("lists Help under Other, without Admin for a visitor who is not an admin", () => {
    renderSidebar();
    const other = screen.getByRole("navigation", { name: "Other" });
    expect(within(other).getByRole("link", { name: "Help" })).toHaveAttribute("href", "/help");
    expect(within(other).queryByRole("link", { name: "Admin" })).toBeNull();
  });

  describe("the feedback link", () => {
    afterEach(() => vi.restoreAllMocks());

    it("is not shown when the deployment names no address", () => {
      vi.spyOn(config, "useConfig").mockReturnValue({
        data: { auth_enabled: false, local_admin_enabled: false, feedback_url: null },
        isLoading: false,
      } as never);
      renderSidebar();
      const other = screen.getByRole("navigation", { name: "Other" });
      expect(within(other).queryByRole("link", { name: "Send feedback" })).toBeNull();
    });

    it("links the deployment's address under Other, opening it outside the app", () => {
      vi.spyOn(config, "useConfig").mockReturnValue({
        data: { auth_enabled: false, local_admin_enabled: false, feedback_url: "https://forms.example.test/feedback" },
        isLoading: false,
      } as never);
      renderSidebar();
      const other = screen.getByRole("navigation", { name: "Other" });
      const link = within(other).getByRole("link", { name: "Send feedback" });
      expect(link).toHaveAttribute("href", "https://forms.example.test/feedback");
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noopener noreferrer");
    });
  });

  it("links the welcome page under Other, for signed-in and signed-out visitors alike", () => {
    renderSidebar();
    const other = screen.getByRole("navigation", { name: "Other" });
    expect(within(other).getByRole("link", { name: "About this app" })).toHaveAttribute("href", "/welcome");
  });

  describe("with an admin session", () => {
    afterEach(() => vi.restoreAllMocks());

    it("lists Admin under Other", () => {
      asAdmin();
      renderSidebar();
      const other = screen.getByRole("navigation", { name: "Other" });
      expect(within(other).getByRole("link", { name: "Admin" })).toHaveAttribute("href", "/admin");
    });

    const modelLinks = (root: HTMLElement) =>
      within(root)
        .queryAllByRole("link")
        .filter((a) => a.getAttribute("href")?.startsWith("/model"));

    it("leaves the model evaluation page to the admin nav, out of Other", () => {
      asAdmin();
      renderSidebar();
      const other = screen.getByRole("navigation", { name: "Other" });
      expect(modelLinks(other)).toHaveLength(0);
      expect(within(other).getByRole("link", { name: "Admin" })).toHaveAttribute("href", "/admin");
    });

    it("leaves the model evaluation page out of the phone's More sheet", async () => {
      mockMatchMedia(true);
      asAdmin();
      const user = userEvent.setup();
      renderSidebar();
      await user.click(screen.getByRole("button", { name: "More" }));
      const dialog = screen.getByRole("dialog");
      expect(within(dialog).getByRole("link", { name: "Admin" })).toBeTruthy();
      expect(modelLinks(dialog)).toHaveLength(0);
    });

    it("keeps Admin inside the rail's scrolling middle, so a short screen still reaches it", () => {
      asAdmin();
      const { container } = renderSidebar();
      const scroll = container.querySelector(".app-sidebar-desktop .rail-scroll");
      expect(scroll).not.toBeNull();
      expect(scroll!.contains(screen.getByRole("link", { name: "Admin" }))).toBe(true);
    });
  });

  describe("on admin screens", () => {
    const BACK = "Back to analysis";
    const ADMIN_NAV = "Admin navigation";

    // The rail loads the admin groups lazily, so a test that expects them
    // absent first lets a wrongly started load finish.
    async function settleLazyAdminNav() {
      await act(async () => {
        await import("../pages/admin/AdminRailNav");
      });
    }

    const follows = (a: Element, b: Element) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

    beforeEach(() => {
      localStorage.clear();
      adminUsersCalls.mockClear();
    });

    afterEach(() => {
      clearLastAgency();
      vi.restoreAllMocks();
    });

    it("carries the admin groups in place of the reader's nav, under the search and a way back", async () => {
      asAdmin();
      writeLastAgency(1);
      renderSidebar("/admin");
      const adminNav = await screen.findByRole("navigation", { name: ADMIN_NAV });
      expect(screen.queryByRole("navigation", { name: "Other" })).toBeNull();
      expect(screen.queryByRole("navigation", { name: "Destinations" })).toBeNull();
      expect(screen.queryByRole("navigation", { name: "My routes" })).toBeNull();
      const back = screen.getByRole("link", { name: BACK });
      expect(back).toHaveAttribute("href", "/agencies/1/pulse");
      const search = screen.getByRole("button", { name: "Search routes, reports and screens" });
      expect(follows(search, back)).toBe(true);
      expect(follows(back, adminNav)).toBe(true);
    });

    it("marks Model evaluation current on its page", async () => {
      asAdmin();
      renderSidebar("/model");
      const adminNav = await screen.findByRole("navigation", { name: ADMIN_NAV });
      expect(within(adminNav).getByRole("link", { name: "Model evaluation" })).toHaveAttribute("aria-current", "page");
    });

    it("sends Back to the agency picker when no agency has been opened yet", async () => {
      asAdmin();
      renderSidebar("/admin");
      await screen.findByRole("navigation", { name: ADMIN_NAV });
      expect(screen.getByRole("link", { name: BACK })).toHaveAttribute("href", "/");
    });

    it("keeps the reader's rail for a non-admin on an admin path, and never asks for the user list", async () => {
      renderSidebar("/admin");
      expect(screen.getByRole("navigation", { name: "Other" })).toBeTruthy();
      expect(screen.queryByRole("link", { name: BACK })).toBeNull();
      await settleLazyAdminNav();
      expect(screen.queryByRole("navigation", { name: ADMIN_NAV })).toBeNull();
      expect(adminUsersCalls).not.toHaveBeenCalled();
    });

    it("keeps the reader's rail for an admin on a reader screen, and never asks for the user list", async () => {
      asAdmin();
      renderSidebar("/agencies/1/live");
      expect(screen.getByRole("navigation", { name: "Other" })).toBeTruthy();
      expect(screen.queryByRole("link", { name: BACK })).toBeNull();
      await settleLazyAdminNav();
      expect(screen.queryByRole("navigation", { name: ADMIN_NAV })).toBeNull();
      expect(adminUsersCalls).not.toHaveBeenCalled();
    });

    it("names Back by its label alone in the collapsed rail", async () => {
      localStorage.setItem("transit.sidebarCollapsed", "1");
      asAdmin();
      renderSidebar("/admin");
      await screen.findByRole("navigation", { name: ADMIN_NAV });
      const back = screen.getByRole("link", { name: BACK });
      expect(back.textContent).toBe("");
    });

    describe("on a phone", () => {
      beforeEach(() => {
        mockMatchMedia(true);
        vi.spyOn(hooks, "useAgencies").mockReturnValue({
          data: [{ agency_id: 1, agency_name: "North Bus" }],
          isLoading: false,
          isPending: false,
        } as never);
      });

      it("marks More current and fills its sheet with the account row, Back and the admin groups", async () => {
        asAdmin();
        writeLastAgency(1);
        const user = userEvent.setup();
        renderSidebar("/admin");
        const more = screen.getByRole("button", { name: "More" });
        expect(more).toHaveAttribute("aria-current", "true");
        await user.click(more);
        const dialog = screen.getByRole("dialog");
        expect(await within(dialog).findByRole("button", { name: "Account menu" })).toBeTruthy();
        expect(within(dialog).getByRole("link", { name: BACK })).toHaveAttribute("href", "/agencies/1/pulse");
        expect(await within(dialog).findByRole("navigation", { name: ADMIN_NAV })).toBeTruthy();
        expect(within(dialog).queryByText("North Bus")).toBeNull();
        expect(within(dialog).queryByRole("navigation", { name: "Other" })).toBeNull();
        expect(within(dialog).queryByRole("navigation", { name: "Destinations" })).toBeNull();
      });

      it("closes the sheet when an admin destination or Back is followed", async () => {
        asAdmin();
        writeLastAgency(1);
        const user = userEvent.setup();
        renderSidebar("/admin");
        await user.click(screen.getByRole("button", { name: "More" }));
        const adminNav = await within(screen.getByRole("dialog")).findByRole("navigation", { name: ADMIN_NAV });
        await user.click(within(adminNav).getByRole("link", { name: "Audit log" }));
        expect(screen.queryByRole("dialog")).toBeNull();

        await user.click(screen.getByRole("button", { name: "More" }));
        await user.click(within(screen.getByRole("dialog")).getByRole("link", { name: BACK }));
        expect(screen.queryByRole("dialog")).toBeNull();
      });

      it("reaches the admin groups and the agency picker when no agency has been opened yet", async () => {
        asAdmin();
        const user = userEvent.setup();
        renderSidebar("/admin/users");
        const more = screen.getByRole("button", { name: "More" });
        expect(more).toHaveAttribute("aria-current", "true");
        await user.click(more);
        const dialog = screen.getByRole("dialog");
        const adminNav = await within(dialog).findByRole("navigation", { name: ADMIN_NAV });
        expect(within(adminNav).getByRole("link", { name: /Users/ })).toHaveAttribute("aria-current", "page");
        expect(within(dialog).getByRole("link", { name: BACK })).toHaveAttribute("href", "/");
      });
    });
  });

  it("does not render Live outside any agency context", () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <I18nextProvider i18n={i18n}>
          <ToastProvider>
            <MemoryRouter initialEntries={["/"]}>
              <Sidebar />
            </MemoryRouter>
          </ToastProvider>
        </I18nextProvider>
      </QueryClientProvider>
    );
    expect(screen.queryByRole("link", { name: /Live/ })).toBeNull();
  });

  it("marks the current route's nav link as active", () => {
    renderSidebar("/agencies/1/live");
    const mapLink = screen.getByRole("link", { name: "Live" });
    expect(mapLink.getAttribute("aria-current")).toBe("page");
  });

  it("renders the brand as a one-line wordmark above the nav items, leaving the tagline to the sign-in pages", () => {
    renderSidebar();
    const wordmark = screen.getByText("Delay Dashboard");
    expect(wordmark.style.whiteSpace).toBe("nowrap");
    expect(wordmark.style.wordBreak).toBe("keep-all");
    expect(screen.queryByText("Real-time × Timetable")).toBeNull();
  });

  it("renders the brand block even when there is no agencyId, but not the nav items", () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <I18nextProvider i18n={i18n}>
          <ToastProvider>
            <MemoryRouter initialEntries={["/"]}>
              <Sidebar />
            </MemoryRouter>
          </ToastProvider>
        </I18nextProvider>
      </QueryClientProvider>
    );
    expect(screen.getByText("Delay Dashboard")).toBeTruthy();
    expect(screen.queryByText("Live")).toBeNull();
  });

  describe("collapse", () => {
    beforeEach(() => localStorage.clear());

    it("hides nav labels/subtitles, but keeps the nav links, after collapsing", async () => {
      const user = userEvent.setup();
      renderSidebar();
      await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
      expect(screen.queryByText("Live")).toBeNull();
      expect(screen.queryByText("What's happening right now")).toBeNull();
      expect(screen.getByRole("link", { name: "Live" })).toBeTruthy();
    });

    it("shows an expand toggle once collapsed, which restores the labels when clicked", async () => {
      const user = userEvent.setup();
      renderSidebar();
      await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
      await user.click(screen.getByRole("button", { name: "Expand sidebar" }));
      expect(screen.getByText("Live")).toBeTruthy();
    });

    it("renders expanded, and still collapses for the page, where site data is blocked", async () => {
      blockStorage("localStorage");
      blockStorage("sessionStorage");
      const user = userEvent.setup();
      renderSidebar();
      expect(screen.getByText("Live")).toBeTruthy();
      await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
      expect(screen.queryByText("Live")).toBeNull();
    });

    it("persists the collapsed state to localStorage and restores it on remount", () => {
      localStorage.setItem("transit.sidebarCollapsed", "1");
      renderSidebar();
      expect(screen.queryByText("Live")).toBeNull();
      expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeTruthy();
    });

    it("hides the account-menu trigger while collapsed", async () => {
      const user = userEvent.setup();
      renderSidebar();
      expect(await screen.findByRole("button", { name: "Account menu" })).toBeTruthy();
      await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
      expect(screen.queryByRole("button", { name: "Account menu" })).toBeNull();
    });

    it("snaps between widths rather than animating layout", async () => {
      const user = userEvent.setup();
      const { container } = renderSidebar();
      const aside = container.querySelector<HTMLElement>(".app-sidebar-desktop")!;
      expect(aside.style.transition).not.toMatch(/width/);
      await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
      expect(aside.style.width).toBe("76px");
      expect(aside.style.transition).not.toMatch(/width/);
    });
  });

  describe("rail scroll", () => {
    beforeEach(() => localStorage.clear());

    it("scrolls the destinations and Other between a pinned search and a pinned account row", async () => {
      const { container } = renderSidebar();
      const scroll = container.querySelector(".app-sidebar-desktop .rail-scroll")!;
      expect(scroll).not.toBeNull();
      expect(scroll.contains(screen.getByRole("navigation", { name: "Destinations" }))).toBe(true);
      expect(scroll.contains(screen.getByRole("navigation", { name: "Other" }))).toBe(true);
      expect(scroll.contains(screen.getByRole("button", { name: "Search routes, reports and screens" }))).toBe(false);
      const account = await screen.findByRole("button", { name: "Account menu" });
      expect(scroll.contains(account)).toBe(false);
      expect(account.closest(".rail-foot")).not.toBeNull();
      expect(scroll.classList.contains("rail-scroll--collapsed")).toBe(false);
    });

    it("keeps the collapsed rail's middle scrolling too, with no account row", async () => {
      const user = userEvent.setup();
      const { container } = renderSidebar();
      await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
      const scroll = container.querySelector(".app-sidebar-desktop .rail-scroll")!;
      expect(scroll).not.toBeNull();
      expect(scroll.contains(screen.getByRole("navigation", { name: "Other" }))).toBe(true);
      expect(container.querySelector(".rail-foot")).toBeNull();
      expect(scroll.classList.contains("rail-scroll--collapsed")).toBe(true);
    });
  });

  describe("station figures", () => {
    beforeEach(() => localStorage.clear());
    afterEach(() => vi.restoreAllMocks());

    function mockToday(routes: { route_code: string; avg_delay_sec: number; trips_observed: number; bucket: string }[]) {
      vi.spyOn(hooks, "useTodayRouteSummary").mockReturnValue({ data: { routes } } as never);
    }

    it("describes Pulse with today's mean and Live with the routes running later than usual, keeping their names", () => {
      mockToday([
        { route_code: "50", avg_delay_sec: 180, trips_observed: 10, bucket: "anomaly" },
        { route_code: "24", avg_delay_sec: 60, trips_observed: 30, bucket: "normal" },
        { route_code: "3", avg_delay_sec: 240, trips_observed: 10, bucket: "anomaly" },
      ]);
      renderSidebar("/agencies/8/time");
      expect(screen.getByRole("link", { name: "Pulse" })).toHaveAccessibleDescription("Today's mean 2.0 min");
      expect(screen.getByRole("link", { name: "Live" })).toHaveAccessibleDescription("2 unusually late today");
      expect(screen.getByRole("link", { name: "Routes" })).not.toHaveAttribute("aria-describedby");
    });

    it("shows no figure without a summary, or for no route running late", () => {
      mockToday([{ route_code: "24", avg_delay_sec: 60, trips_observed: 0, bucket: "normal" }]);
      renderSidebar("/agencies/8/time");
      expect(screen.getByRole("link", { name: "Pulse" })).not.toHaveAttribute("aria-describedby");
      expect(screen.getByRole("link", { name: "Live" })).not.toHaveAttribute("aria-describedby");
    });

    it("drops the figures from the collapsed rail", async () => {
      const user = userEvent.setup();
      mockToday([{ route_code: "50", avg_delay_sec: 180, trips_observed: 10, bucket: "anomaly" }]);
      renderSidebar("/agencies/8/time");
      await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
      expect(screen.getByRole("link", { name: "Live" })).not.toHaveAttribute("aria-describedby");
    });
  });

  describe("my routes", () => {
    beforeEach(() => localStorage.clear());
    afterEach(() => {
      localStorage.clear();
      vi.restoreAllMocks();
    });

    it("invites a pin from the saved-views menu while the list is empty", () => {
      renderSidebar("/agencies/8/live");
      const mine = screen.getByRole("navigation", { name: "My routes" });
      const invite = within(mine).getByText("Pin a route from “Saved views ▾” on its page to open it from here.");
      expect(invite.textContent).toContain("Saved views\u00a0▾");
    });

    it("opens a pinned route's page with the Routes screen's filters, beside today's mean", () => {
      togglePinnedRoute(8, "50");
      rememberScreenScope("8", "routes", "from=2026-06-01&to=2026-06-07");
      vi.spyOn(hooks, "useTodayRouteSummary").mockReturnValue({
        data: {
          routes: [
            { route_code: "50", avg_delay_sec: 210, trips_observed: 40 },
            { route_code: "24", avg_delay_sec: 600, trips_observed: 5 },
          ],
        },
      } as never);
      renderSidebar("/agencies/8/live");
      const mine = screen.getByRole("navigation", { name: "My routes" });
      expect(within(mine).getByRole("link", { name: "Unnamed route (ID 50), today's mean 3.5 min" })).toHaveAttribute(
        "href",
        "/agencies/8/routes/50?from=2026-06-01&to=2026-06-07",
      );
    });

    it("names a pinned route alone when it has run no trip today", () => {
      togglePinnedRoute(8, "50");
      renderSidebar("/agencies/8/live");
      expect(within(screen.getByRole("navigation", { name: "My routes" })).getByRole("link", { name: "Unnamed route (ID 50)" })).toBeTruthy();
    });

    it("says where a pinned route goes beside its plate, and names it in full", () => {
      togglePinnedRoute(8, "1471981638");
      vi.spyOn(hooks, "useRoutes").mockReturnValue({
        data: [
          {
            route_id: "1471981638",
            route_short_name: "70-3",
            route_long_name: "Asahigaoka Line",
            route_code: "1471981638",
            trip_headsigns: [],
            origin_name: "Bus Center",
            destination_name: "Asahigaoka",
          },
        ],
      } as never);
      renderSidebar("/agencies/8/live");
      const link = within(screen.getByRole("navigation", { name: "My routes" })).getByRole("link", {
        name: "70-3 Asahigaoka Line · Bus Center → Asahigaoka",
      });
      expect(within(link).getByText("70-3")).toBeTruthy();
      expect(within(link).getByText("Bus Center → Asahigaoka")).toBeTruthy();
      expect(link).not.toHaveTextContent("1471981638");
    });

    it("badges a pinned route without a short code by its name, never by its route_code", () => {
      togglePinnedRoute(8, "1471981638");
      vi.spyOn(hooks, "useRoutes").mockReturnValue({
        data: [
          {
            route_id: "1471981638",
            route_short_name: "めいぷる～ぷ",
            route_long_name: "めいぷる～ぷ（新天地経由）",
            route_code: "1471981638",
            trip_headsigns: [],
          },
        ],
      } as never);
      renderSidebar("/agencies/8/live");
      const link = within(screen.getByRole("navigation", { name: "My routes" })).getByRole("link", {
        name: "めいぷる～ぷ（新天地経由）",
      });
      expect(link.querySelector(".rail-pin-code")).toHaveTextContent(/^め$/);
      expect(link.querySelector(".rail-pin-name")).toHaveTextContent("めいぷる～ぷ（新天地経由）");
      expect(link).not.toHaveTextContent("1471981638");
    });

    it("gives a pinned route a plain badge until the static routes name it", () => {
      togglePinnedRoute(8, "1471981638");
      renderSidebar("/agencies/8/live");
      const link = within(screen.getByRole("navigation", { name: "My routes" })).getByRole("link", { name: "Unnamed route (ID 1471981638)" });
      expect(link.querySelector(".rail-pin-code")).toHaveTextContent("\u2022");
    });

    it("leaves the collapsed rail without the list while it is empty", async () => {
      const user = userEvent.setup();
      renderSidebar("/agencies/8/live");
      await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
      expect(screen.queryByRole("navigation", { name: "My routes" })).toBeNull();
    });
  });

  describe("line map", () => {
    beforeEach(() => localStorage.clear());

    it.each([
      "/agencies/8/routes",
      "/agencies/8/routes?sort=late5_share",
      "/agencies/8/time?report=route_forecast",
      "/agencies/8/compare?by=agencies",
      "/agencies/8/reports?doc=saved",
    ])("lists screens only on %s, with no stops under any of them", (path) => {
      renderSidebar(path);
      const nav = screen.getByRole("navigation", { name: "Destinations" });
      expect(within(nav).getAllByRole("link")).toHaveLength(RAIL_ORDER.length);
      expect(screen.queryByRole("group", { name: /views$/ })).toBeNull();
    });

    it("opens a screen with its own remembered filters", () => {
      renderSidebar("/agencies/8/time?from=2026-06-01&to=2026-06-07&report=trend");
      expect(screen.getByRole("link", { name: "Routes" })).toBeTruthy();
      expect(screen.queryByRole("link", { name: "Route forecast" })).toBeNull();
    });

    it("marks each station with its screen's own icon rather than a station code, the link carrying the name", async () => {
      const user = userEvent.setup();
      const { container } = renderSidebar("/agencies/8/pulse");
      const badges = [...container.querySelectorAll(".rail-line .rail-station .rail-badge")];
      expect(badges).toHaveLength(7);
      for (const badge of badges) {
        expect(badge).toHaveAttribute("aria-hidden", "true");
        expect(badge.querySelector("svg")).not.toBeNull();
        expect(badge.textContent).toBe("");
      }
      expect(screen.getByRole("link", { name: /^Pulse/ })).toBeTruthy();
      await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
      expect(screen.getByRole("link", { name: "Pulse" })).toBeTruthy();
    });

    it("names Notebook by its label alone, with no transfer tag that reads as a journey planner", () => {
      renderSidebar();
      expect(screen.getByRole("link", { name: "Notebook" })).not.toHaveTextContent("Transfer");
      expect(screen.queryByText("Transfer")).toBeNull();
    });

    it("leaves the agency and period to the shell strip", () => {
      const { container } = renderSidebar("/agencies/8/live?from=2026-06-01&to=2026-06-07&dow=weekend");
      expect(container.querySelector(".rail-ticket")).toBeNull();
      expect(screen.queryByText("Period")).toBeNull();
      expect(screen.queryByText("6/1 – 6/7")).toBeNull();
    });
  });

  it("renders the account-menu trigger (agency-independent) at the bottom of the sidebar", async () => {
    // A prior test in this file (the "collapse" describe) persists the
    // collapsed preference to localStorage; clear it so this test starts
    // from the expanded state regardless of run order.
    localStorage.clear();
    renderSidebar();
    expect(await screen.findByRole("button", { name: "Account menu" })).toBeTruthy();
  });

  describe("desktop/mobile split", () => {
    afterEach(() => {
      vi.restoreAllMocks();
    });

    it("renders only the desktop rail (no mobile trigger) on a wide viewport", () => {
      mockMatchMedia(false);
      renderSidebar();
      // Previously both the desktop <aside> and the mobile rail+trigger
      // mounted unconditionally (toggled only via a CSS display media
      // query), so the mobile trigger existed in the DOM at every viewport
      // width. Conditionally rendering on isMobile means it's now absent
      // entirely on a wide viewport.
      expect(screen.queryByRole("button", { name: "Open menu" })).toBeNull();
      expect(screen.getAllByRole("link", { name: /Live/ }).length).toBe(1);
    });

    it("renders the bottom tab bar (no desktop rail) on a narrow viewport", () => {
      mockMatchMedia(true);
      renderSidebar();
      expect(screen.getByRole("navigation", { name: "Primary navigation" })).toBeTruthy();
      // The desktop rail's own collapse toggle is the clearest sign the
      // desktop variant isn't also mounted underneath.
      expect(screen.queryByRole("button", { name: "Collapse sidebar" })).toBeNull();
    });
  });

  describe("mobile tab bar", () => {
    beforeEach(() => {
      mockMatchMedia(true);
    });

    afterEach(() => {
      vi.restoreAllMocks();
    });

    it("renders Pulse, Routes, Time and Reports as tabs, then More, leaving the rest to the sheet", () => {
      renderSidebar();
      const nav = screen.getByRole("navigation", { name: "Primary navigation" });
      expect(within(nav).getAllByRole("link").map((link) => link.textContent)).toEqual(["Pulse", "Routes", "Time", "Reports"]);
      expect(within(nav).getAllByRole("button").map((button) => button.textContent)).toEqual(["More"]);
    });

    it("marks the active tab", () => {
      renderSidebar("/agencies/1/time");
      const nav = screen.getByRole("navigation", { name: "Primary navigation" });
      expect(within(nav).getByRole("link", { name: /Time/ })).toHaveAttribute("aria-current", "page");
      expect(within(nav).getByRole("button", { name: "More" })).not.toHaveAttribute("aria-current");
    });

    it.each(["live", "why", "compare", "ask", "bus-town"])("marks More when the screen is %s, which has no tab", (screenName) => {
      renderSidebar(`/agencies/1/${screenName}`);
      const nav = screen.getByRole("navigation", { name: "Primary navigation" });
      expect(within(nav).getByRole("button", { name: "More" })).toHaveAttribute("aria-current", "true");
      expect(within(nav).queryByRole("link", { current: "page" })).toBeNull();
    });

    it("does not render the four destinations outside any agency context", () => {
      render(
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <I18nextProvider i18n={i18n}>
            <ToastProvider>
              <MemoryRouter initialEntries={["/"]}>
                <Sidebar />
              </MemoryRouter>
            </ToastProvider>
          </I18nextProvider>
        </QueryClientProvider>
      );
      expect(screen.queryByRole("link", { name: /Time/ })).toBeNull();
      expect(screen.getByRole("button", { name: "More" })).toBeTruthy();
    });

    it("sets the More label in the same type as the other tab labels", () => {
      renderSidebar();
      const more = screen.getByRole("button", { name: "More" });
      const pulse = screen.getByRole("link", { name: "Pulse" });
      expect(more.style.fontSize).toBe(pulse.style.fontSize);
    });

    it("sets the tab labels bold at the 12px text floor, and the icons at 20px with a heavier stroke", () => {
      renderSidebar();
      const pulse = screen.getByRole("link", { name: "Pulse" });
      expect(pulse.style.fontSize).toBe("var(--text-xs)");
      expect(pulse.style.fontWeight).toBe("700");
      const icon = pulse.querySelector("svg")!;
      expect(icon.getAttribute("width")).toBe("20");
      expect(icon.getAttribute("stroke-width")).toBe("2");
    });

    it("renders a More trigger that does not mount the agency picker until opened", () => {
      renderSidebar();
      expect(screen.getByRole("button", { name: "More" })).toBeTruthy();
      expect(screen.queryByRole("dialog")).toBeNull();
    });

    it("stacks under the sheet's backdrop, so an aria-modal sheet is genuinely modal", async () => {
      const user = userEvent.setup();
      renderSidebar();
      const nav = screen.getByRole("navigation", { name: "Primary navigation" });
      await user.click(screen.getByRole("button", { name: "More" }));

      const backdrop = Number(screen.getByRole("presentation").style.zIndex);
      // A tab bar above the backdrop stays tappable while the sheet claims
      // `aria-modal`, and the route change it causes leaves the backdrop and
      // the focus trap mounted over the page that replaced it.
      expect(Number(nav.style.zIndex)).toBeLessThan(backdrop);
    });
  });

  describe("mobile more sheet", () => {
    beforeEach(() => {
      mockMatchMedia(true);
    });

    afterEach(() => {
      vi.restoreAllMocks();
    });

    it("opens a dialog with the brand block and account menu, but not the tab destinations again", async () => {
      const user = userEvent.setup();
      renderSidebar();
      await user.click(screen.getByRole("button", { name: "More" }));
      const dialog = screen.getByRole("dialog");
      expect(within(dialog).getByText("Delay Dashboard")).toBeTruthy();
      expect(await within(dialog).findByRole("button", { name: "Account menu" })).toBeTruthy();
      // The nav destinations already live in the tab bar underneath; the
      // sheet must not repeat them.
      expect(within(dialog).queryByRole("link", { name: "Reports" })).toBeNull();
    });

    it("keeps the agency picker in the sheet, where the phone's strip has no room for it, and no rail search", async () => {
      vi.spyOn(hooks, "useAgencies").mockReturnValue({
        data: [
          { agency_id: 1, agency_name: "North Bus" },
          { agency_id: 2, agency_name: "South Bus" },
        ],
        isLoading: false,
        isPending: false,
      } as never);
      const user = userEvent.setup();
      renderSidebar();
      await user.click(screen.getByRole("button", { name: "More" }));
      const dialog = screen.getByRole("dialog");
      expect(within(dialog).getByRole("button", { name: /North Bus/ })).toBeTruthy();
      expect(within(dialog).queryByRole("button", { name: "Search routes, reports and screens" })).toBeNull();
    });

    it("keeps the sheet's own layout, with no rail scroll or rail foot", async () => {
      const user = userEvent.setup();
      renderSidebar();
      await user.click(screen.getByRole("button", { name: "More" }));
      const dialog = screen.getByRole("dialog");
      await within(dialog).findByRole("button", { name: "Account menu" });
      expect(dialog.querySelector(".rail-scroll")).toBeNull();
      expect(dialog.querySelector(".rail-foot")).toBeNull();
    });

    it("puts the account menu above the destinations, on the sheet's first screen", async () => {
      const user = userEvent.setup();
      renderSidebar();
      await user.click(screen.getByRole("button", { name: "More" }));
      const dialog = screen.getByRole("dialog");
      const account = await within(dialog).findByRole("button", { name: "Account menu" });
      const nav = within(dialog).getByRole("navigation", { name: "Destinations" });
      expect(account.compareDocumentPosition(nav) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });

    it("keeps its close button pinned while the sheet scrolls", async () => {
      const user = userEvent.setup();
      renderSidebar();
      await user.click(screen.getByRole("button", { name: "More" }));
      const close = within(screen.getByRole("dialog")).getByRole("button", { name: "Close menu" });
      expect(close.parentElement?.style.position).toBe("sticky");
    });

    it("carries the destinations that have no tab of its own on a phone, Bus Town, and Help", async () => {
      const user = userEvent.setup();
      renderSidebar("/agencies/1/live?from=2026-06-01&to=2026-06-07");
      await user.click(screen.getByRole("button", { name: "More" }));
      const dialog = screen.getByRole("dialog");
      const nav = within(dialog).getByRole("navigation", { name: "Destinations" });
      expect(within(nav).getAllByRole("link").map((link) => link.textContent)).toEqual([
        "Why",
        "Compare",
        "Live",
        "Notebook",
        "Bus Town",
      ]);
      expect(within(nav).getByRole("link", { name: "Live" })).toHaveAttribute("href", "/agencies/1/live?from=2026-06-01&to=2026-06-07");
      expect(within(nav).getByRole("link", { name: "Bus Town" })).toHaveAttribute("href", "/agencies/1/bus-town");
      expect(within(dialog).getByRole("link", { name: "Help" })).toHaveAttribute("href", "/help");
    });

    it("closes the sheet when the Bus Town link is clicked, like its other destinations", async () => {
      const user = userEvent.setup();
      renderSidebar();
      await user.click(screen.getByRole("button", { name: "More" }));
      await user.click(within(screen.getByRole("dialog")).getByRole("link", { name: "Bus Town" }));
      expect(screen.queryByRole("dialog")).toBeNull();
    });

    it("leaves Bus Town out of the sheet outside any agency context, like the other agency-scoped links", async () => {
      const user = userEvent.setup();
      render(
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <I18nextProvider i18n={i18n}>
            <ToastProvider>
              <MemoryRouter initialEntries={["/"]}>
                <Sidebar />
              </MemoryRouter>
            </ToastProvider>
          </I18nextProvider>
        </QueryClientProvider>,
      );
      await user.click(screen.getByRole("button", { name: "More" }));
      expect(screen.queryByRole("link", { name: "Bus Town" })).toBeNull();
    });

    it("closes when the close button inside it is clicked", async () => {
      const user = userEvent.setup();
      renderSidebar();
      await user.click(screen.getByRole("button", { name: "More" }));
      expect(screen.getByRole("dialog")).toBeTruthy();
      await user.click(screen.getByRole("button", { name: "Close menu" }));
      expect(screen.queryByRole("dialog")).toBeNull();
    });

    it("renders through the shared overlay base", async () => {
      const user = userEvent.setup();
      renderSidebar();
      await user.click(screen.getByRole("button", { name: "More" }));
      expect(screen.getByRole("dialog")).toHaveClass("ui-overlay-panel");
      expect(screen.getByRole("presentation")).toHaveClass("ui-overlay-scrim");
    });

    it("closes when the backdrop is clicked", async () => {
      const user = userEvent.setup();
      renderSidebar();
      await user.click(screen.getByRole("button", { name: "More" }));
      expect(screen.getByRole("dialog")).toBeTruthy();
      await user.click(screen.getByRole("presentation"));
      expect(screen.queryByRole("dialog")).toBeNull();
    });

    it("closes when Escape is pressed", async () => {
      const user = userEvent.setup();
      renderSidebar();
      await user.click(screen.getByRole("button", { name: "More" }));
      expect(screen.getByRole("dialog")).toBeTruthy();
      await user.keyboard("{Escape}");
      expect(screen.queryByRole("dialog")).toBeNull();
    });

    it("closes when a nav link inside it is clicked", async () => {
      const user = userEvent.setup();
      renderSidebar();
      await user.click(screen.getByRole("button", { name: "More" }));
      await user.click(within(screen.getByRole("dialog")).getByRole("link", { name: "Why" }));
      expect(screen.queryByRole("dialog")).toBeNull();
    });
  });
});
