import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { I18nextProvider } from "react-i18next";
import i18n from "./i18n";
import { useScope } from "./api/scope";
import App from "./App";

void i18n.changeLanguage("en");

const mockUseAgencies = vi.fn();
vi.mock("./api/hooks", () => ({ useAgencies: () => mockUseAgencies() }));
vi.mock("./api/filterPersistence", () => ({ useFilterPersistence: () => {} }));
vi.mock("./i18n/useDocumentLocale", () => ({ useDocumentLocale: () => {} }));
vi.mock("./hooks/useRoutedPaneScroll", () => ({ routedPage: () => null, useRoutedPaneScroll: () => {} }));
vi.mock("./components/NoticeStack", () => ({ NoticeStack: () => null }));
vi.mock("./components/HelpHint", () => ({ HelpHint: () => null }));
vi.mock("./components/Sidebar", () => ({ Sidebar: () => null }));
vi.mock("./components/PrintFrame", () => ({
  PrintCredit: () => null,
  PrintFrame: () => null,
  PrintFootProvider: ({ children }: { children: React.ReactNode }) => children,
}));
vi.mock("./components/ShellStrip", () => ({ ShellStrip: () => null }));
vi.mock("./components/CommandPalette", () => ({ CommandPalette: () => null }));

const reportRequests = vi.fn<(to: string) => void>();

/** Stands in for a report tab: it requests for whatever period its scope names. */
function Tab() {
  const [scope] = useScope();
  reportRequests(scope.to);
  return <span>tab</span>;
}

function renderApp(search = "") {
  const router = createMemoryRouter(
    [{ element: <App />, children: [{ path: "/agencies/:agencyId/overview", element: <Tab /> }] }],
    { initialEntries: [`/agencies/1/overview${search}`] },
  );
  return render(
    <I18nextProvider i18n={i18n}>
      <RouterProvider router={router} />
    </I18nextProvider>,
  );
}

describe("App while the agency list loads", () => {
  beforeEach(() => {
    mockUseAgencies.mockReset();
    reportRequests.mockReset();
  });

  it("mounts no tab, so nothing is requested for a period nobody chose", () => {
    mockUseAgencies.mockReturnValue({ isPending: true, data: undefined });
    renderApp();
    expect(screen.queryByText("tab")).toBeNull();
    expect(reportRequests).not.toHaveBeenCalled();
  });

  it("mounts the tab at once when the URL names the period", () => {
    mockUseAgencies.mockReturnValue({ isPending: true, data: undefined });
    renderApp("?from=2020-02-01&to=2020-02-07");
    expect(screen.getByText("tab")).toBeTruthy();
    expect(reportRequests.mock.calls.map(([to]) => to)).toEqual(["2020-02-07"]);
  });

  it("still waits when the URL names only one end of the period", () => {
    mockUseAgencies.mockReturnValue({ isPending: true, data: undefined });
    renderApp("?from=2020-02-01");
    expect(screen.queryByText("tab")).toBeNull();
  });

  it("mounts the tab on the data end's period once the list has loaded", () => {
    mockUseAgencies.mockReturnValue({ isPending: false, data: [{ agency_id: 1, agency_name: "A", latest_data_date: "2020-03-15" }] });
    renderApp();
    expect(screen.getByText("tab")).toBeTruthy();
    expect(reportRequests.mock.calls.map(([to]) => to)).toEqual(["2020-03-15"]);
  });
});
