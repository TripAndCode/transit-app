import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { I18nextProvider } from "react-i18next";
import i18n from "../i18n";
import { DataEndContext, defaultPeriod } from "../api/scope";
import { periodLabel } from "./scope/scopePhrases";
import { SidebarTicket } from "./SidebarTicket";

void i18n.changeLanguage("en");

const mockUseAgencies = vi.fn<() => { isPending: boolean }>();
vi.mock("../api/hooks", () => ({ useAgencies: () => mockUseAgencies() }));
vi.mock("./AgencyPicker", () => ({ AgencyPicker: () => <span>picker</span> }));

const DATA_END = "2020-03-15";

function renderTicket(dataEnd: string | null, search = "") {
  return render(
    <I18nextProvider i18n={i18n}>
      <DataEndContext value={dataEnd}>
        <MemoryRouter initialEntries={[`/agencies/1/overview${search}`]}>
          <SidebarTicket />
        </MemoryRouter>
      </DataEndContext>
    </I18nextProvider>,
  );
}

describe("SidebarTicket period", () => {
  beforeEach(() => mockUseAgencies.mockReset());

  it("shows no period while the agency list loads, so no provisional period flashes", () => {
    mockUseAgencies.mockReturnValue({ isPending: true });
    const { container } = renderTicket(null);
    const provisional = periodLabel(defaultPeriod(null), i18n.t);
    expect(container.textContent).not.toContain(provisional);
    expect(container.querySelector(".rail-ticket-days")).toBeNull();
    expect(container.querySelector(".rail-ticket-period")?.textContent).toBe("—");
  });

  it("shows the period that ends at the data end once the list has loaded", () => {
    mockUseAgencies.mockReturnValue({ isPending: false });
    renderTicket(DATA_END);
    expect(screen.getByText(periodLabel(defaultPeriod(DATA_END), i18n.t))).toBeTruthy();
    expect(defaultPeriod(DATA_END).to).toBe(DATA_END);
  });

  it("shows a period the URL names without waiting for the list", () => {
    mockUseAgencies.mockReturnValue({ isPending: true });
    renderTicket(null, "?from=2020-02-01&to=2020-02-07");
    expect(screen.getByText("2/1 \u2013 2/7")).toBeTruthy();
  });
});
