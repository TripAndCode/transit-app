import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { I18nextProvider } from "react-i18next";
import i18n from "../../i18n";
import { AdminRailNav } from "./AdminRailNav";

let mockUsers: { data?: { total: number } };
const usersParams = vi.fn();

vi.mock("../../api/admin", () => ({
  useAdminUsers: (params: unknown) => {
    usersParams(params);
    return mockUsers;
  },
}));

function wrap(path = "/admin", { collapsed = false, inSheet = false } = {}) {
  return render(
    <I18nextProvider i18n={i18n}>
      <MemoryRouter initialEntries={[path]}>
        <AdminRailNav collapsed={collapsed} inSheet={inSheet} />
      </MemoryRouter>
    </I18nextProvider>,
  );
}

function adminNav() {
  return screen.getByRole("navigation", { name: i18n.t("admin.nav.label") });
}

const GROUP_KEYS = ["operations", "people", "governance", "reference"] as const;

describe("AdminRailNav", () => {
  beforeEach(() => {
    mockUsers = { data: { total: 0 } };
    usersParams.mockClear();
  });

  afterEach(async () => {
    await i18n.changeLanguage("en");
  });

  it("groups the destinations under section headings", () => {
    wrap();
    for (const key of ["operations", "people", "reference"] as const) {
      expect(within(adminNav()).getByText(i18n.t(`admin.nav.group.${key}`))).toBeInTheDocument();
    }
  });

  it("shows the governance group now that the audit log gives it a destination", () => {
    wrap();
    expect(within(adminNav()).getByText(i18n.t("admin.nav.group.governance"))).toBeInTheDocument();
    expect(within(adminNav()).getByRole("link", { name: new RegExp(i18n.t("admin.nav.audit")) })).toHaveAttribute(
      "href",
      "/admin/audit",
    );
  });

  it("opens the model evaluation page from the reference group, right after Architecture", () => {
    wrap();
    const links = within(adminNav()).getAllByRole("link");
    const arch = within(adminNav()).getByRole("link", { name: new RegExp(i18n.t("admin.nav.architecture")) });
    const model = within(adminNav()).getByRole("link", { name: /Model evaluation/ });
    expect(model).toHaveAttribute("href", "/model");
    expect(links.indexOf(model)).toBe(links.indexOf(arch) + 1);
  });

  it("puts the control board first, linking at the admin root", () => {
    wrap();
    const links = screen.getAllByRole("link");
    expect(links[0]).toHaveAccessibleName(new RegExp(i18n.t("admin.nav.board")));
    expect(links[0]).toHaveAttribute("href", "/admin");
  });

  it("badges the people group with the count of users awaiting AI approval", () => {
    mockUsers = { data: { total: 2 } };
    wrap();
    const users = screen.getByRole("link", { name: new RegExp(i18n.t("admin.nav.users")) });
    expect(within(users).getByTestId("nav-badge")).toHaveTextContent("2");
  });

  it("asks the server to count the waiting users rather than filtering a page of them", () => {
    // A page-limited list stops counting once the table outgrows it, and
    // the badge then undercounts with nothing to show that it has.
    mockUsers = { data: { total: 2 } };
    wrap();
    expect(usersParams).toHaveBeenCalledWith(expect.objectContaining({ llmApproved: "false", suspended: "false" }));
    const [{ limit }] = usersParams.mock.calls.at(-1) as [{ limit: number }];
    expect(limit).toBeLessThanOrEqual(1);
  });

  it("shows no badge when nothing is waiting", () => {
    wrap();
    const users = screen.getByRole("link", { name: i18n.t("admin.nav.users") });
    expect(within(users).queryByTestId("nav-badge")).not.toBeInTheDocument();
  });

  it("survives the users list being unavailable", () => {
    mockUsers = { data: undefined };
    wrap();
    expect(screen.getByRole("link", { name: i18n.t("admin.nav.users") })).toBeInTheDocument();
  });

  it("marks Model evaluation current on /model", () => {
    wrap("/model");
    expect(screen.getByRole("link", { name: /Model evaluation/ })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: /Control board/ })).not.toHaveAttribute("aria-current");
  });

  it("keeps Users current on a user's drawer", () => {
    wrap("/admin/users/u1");
    expect(screen.getByRole("link", { name: /Users/ })).toHaveAttribute("aria-current", "page");
  });

  it("names the waiting count in the Users link", async () => {
    mockUsers = { data: { total: 2 } };
    const { unmount } = wrap();
    expect(screen.getByRole("link", { name: "Users, 2 awaiting approval" })).toBeInTheDocument();
    unmount();

    await i18n.changeLanguage("ja");
    wrap();
    expect(screen.getByRole("link", { name: "ユーザー管理、承認待ち2件" })).toBeInTheDocument();
  });

  describe("collapsed", () => {
    it("hides the group headings", () => {
      wrap("/admin", { collapsed: true });
      for (const key of GROUP_KEYS) {
        expect(screen.queryByText(i18n.t(`admin.nav.group.${key}`))).toBeNull();
      }
    });

    it("names every link by its label alone, the Users link with its count", () => {
      mockUsers = { data: { total: 2 } };
      wrap("/admin", { collapsed: true });
      const names = within(adminNav())
        .getAllByRole("link")
        .map((link) => link.getAttribute("aria-label"));
      expect(names).toEqual([
        "Control board",
        "Agencies",
        "Ops",
        "Ask ops",
        "Usage",
        "Transfers",
        "Corridors",
        "Pilot evaluations",
        "Ridership data",
        "Users, 2 awaiting approval",
        "Audit log",
        "Feature flags",
        "Architecture",
        "Model evaluation",
      ]);
      for (const link of within(adminNav()).getAllByRole("link")) {
        expect(link.textContent).toBe("");
      }
    });

    it("marks waiting users with a dot rather than a count", () => {
      mockUsers = { data: { total: 2 } };
      wrap("/admin", { collapsed: true });
      const users = screen.getByRole("link", { name: "Users, 2 awaiting approval" });
      const dot = within(users).getByTestId("nav-badge-dot");
      expect(dot).toHaveClass("rail-badge-dot");
      expect(dot.style.boxShadow).toBe("");
      expect(within(users).queryByTestId("nav-badge")).toBeNull();
      expect(users.textContent).not.toMatch(/\d/);
    });

    it("shows no dot when nothing is waiting", () => {
      wrap("/admin", { collapsed: true });
      expect(screen.queryByTestId("nav-badge-dot")).toBeNull();
    });

    it("says the waiting count in the Users tooltip", async () => {
      mockUsers = { data: { total: 2 } };
      const user = userEvent.setup();
      wrap("/admin", { collapsed: true });
      await user.hover(screen.getByRole("link", { name: "Users, 2 awaiting approval" }));
      expect(await screen.findByRole("tooltip")).toHaveTextContent("2 awaiting approval");
    });
  });

  it("gives desktop links the rail's pill and sheet links the sheet's row", () => {
    const { unmount } = wrap("/admin");
    for (const link of within(adminNav()).getAllByRole("link")) {
      expect(link).toHaveClass("other-nav-link");
    }
    unmount();

    wrap("/admin", { inSheet: true });
    for (const link of within(adminNav()).getAllByRole("link")) {
      expect(link).not.toHaveClass("other-nav-link");
    }
  });

  it("marks the current page in the sheet with the shared highlight, not colour alone", () => {
    const rect = (top: number, height: number) =>
      ({ top, height, left: 0, width: 240, bottom: top + height, right: 240, x: 0, y: top, toJSON: () => ({}) }) as DOMRect;
    const spy = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      if (this.tagName === "NAV") return rect(100, 600);
      if (this.getAttribute("href") === "/admin/users") return rect(300, 40);
      return rect(0, 0);
    });
    try {
      wrap("/admin/users", { inSheet: true });
      const indicator = adminNav().querySelector<HTMLElement>(".nav-indicator");
      expect(indicator).not.toBeNull();
      expect([indicator!.style.transform, indicator!.style.height, indicator!.style.opacity]).toEqual([
        "translateY(200px)",
        "40px",
        "1",
      ]);
    } finally {
      spy.mockRestore();
    }
  });

  it("leaves the desktop rail's current page to its own pill", () => {
    wrap("/admin/users");
    expect(adminNav().querySelector(".nav-indicator")).toBeNull();
  });

  it("tells its host when a link is followed", async () => {
    const onNavigate = vi.fn();
    const user = userEvent.setup();
    render(
      <I18nextProvider i18n={i18n}>
        <MemoryRouter initialEntries={["/admin"]}>
          <AdminRailNav collapsed={false} inSheet onNavigate={onNavigate} />
        </MemoryRouter>
      </I18nextProvider>,
    );
    await user.click(screen.getByRole("link", { name: /Audit log/ }));
    expect(onNavigate).toHaveBeenCalledTimes(1);
  });
});
