import { describe, it, expect, beforeEach, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { I18nextProvider } from "react-i18next";
import i18n from "../../i18n";
import { AdminLayout } from "./AdminLayout";

let mockUsers: { data?: { total: number } };
let mockBoard: { data?: { alerts: unknown[] } };

vi.mock("../../api/admin", () => ({
  useAdminUsers: () => mockUsers,
  useAdminBoard: () => mockBoard,
  useAckBoardAlert: () => ({ mutateAsync: () => Promise.resolve() }),
}));

function wrap(path = "/admin") {
  return render(
    <I18nextProvider i18n={i18n}>
      <MemoryRouter initialEntries={[path]}>
        <AdminLayout />
      </MemoryRouter>
    </I18nextProvider>,
  );
}

describe("AdminLayout", () => {
  beforeEach(() => {
    mockUsers = { data: { total: 0 } };
    mockBoard = { data: { alerts: [] } };
  });

  it("renders no navigation of its own, leaving the admin groups to the app rail", () => {
    wrap();
    expect(screen.queryByRole("navigation")).toBeNull();
  });
});

describe("AdminLayout alert bell", () => {
  beforeEach(() => {
    mockUsers = { data: { total: 0 } };
    localStorage.clear();
  });

  it("renders the bell with no unread badge when the board has no alerts", () => {
    mockBoard = { data: { alerts: [] } };
    wrap();
    expect(screen.getByRole("button", { name: i18n.t("admin.alert_center.bell_label") })).toBeInTheDocument();
    expect(screen.queryByTestId("alert-count-badge")).not.toBeInTheDocument();
  });

  it("derives its unread count from the same board payload the board page polls", () => {
    mockBoard = {
      data: {
        alerts: [{ level: "warn", code: "agency_stale", params: {}, text: "Toyama Bayline behind", href: "/admin/ops" }],
      },
    };
    wrap();
    expect(
      screen.getByRole("button", { name: i18n.t("admin.alert_center.bell_label_unread", { count: 1 }) }),
    ).toBeInTheDocument();
  });
});
