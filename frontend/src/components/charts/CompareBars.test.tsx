import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { renderWithProviders } from "../../test/renderWithProviders";
import i18n from "../../i18n";
import { stubReducedMotion } from "../../test/reducedMotion";
import * as useRouteNamesModule from "../../api/useRouteNames";
import * as useAgencyIdModule from "../../api/useAgencyId";
import { CompareBars } from "./CompareBars";

// Printed gaps (weekday minus weekend): "3" +0.7, "12" +0.7, "2" -1.3; each side's count rides last.
const ROWS = [["3", 3.4, 2.7, 0.7, 0.7, 120, 80], ["12", 3.8, 3.1, 0.7, 0.7, 500, 400], ["2", 2.2, 3.5, 1.3, 1.3, 90, 400]];
beforeEach(() => {
  stubReducedMotion();
  vi.spyOn(useAgencyIdModule, "useAgencyId").mockReturnValue(1);
  vi.spyOn(useRouteNamesModule, "useRouteNames").mockReturnValue({ ...useRouteNamesModule.buildRouteNames([], i18n.t), format: (c) => c ?? "—" });
});
afterEach(() => vi.restoreAllMocks());
const mount = (rows: unknown[][] = ROWS, resetKey = "scope-a") =>
  renderWithProviders(<MemoryRouter initialEntries={["/agencies/1/compare"]}><CompareBars rows={rows} resetKey={resetKey} /></MemoryRouter>);
const keys = () => screen.getAllByTestId("compare-row").map((r) => r.getAttribute("data-route"));
const many = (n: number) => Array.from({ length: n }, (_, i) => [`r${String(i).padStart(2, "0")}`, 1 + i / 10, 1, 0, 0, 200, 200]);

describe("CompareBars", () => {
  it("ranks by the size of the printed gap, largest first", () => {
    mount();
    expect(keys()).toEqual(["2", "12", "3"]);
  });

  it("prints one compact gap figure per row, naming the later side, with no sentence", () => {
    mount();
    const gaps = screen.getAllByTestId("compare-gap").map((g) => g.textContent);
    expect(gaps[0]).toContain("+1.3 min Weekend/Holiday");
    expect(gaps[1]).toContain("+0.7 min Weekday");
    expect(screen.queryByText(/later/)).toBeNull();
  });

  it("states a gap that prints as 0.0 as no gap", () => {
    mount([["7", 1.24, 1.2, 0.04, -0.04, 200, 200]]);
    expect(screen.getByTestId("compare-gap")).toHaveTextContent("No gap");
  });

  it("draws a circle for the weekday and a diamond for the weekend, joined by a line, on one axis", () => {
    mount();
    const row = screen.getAllByTestId("compare-row")[0];
    const dots = row.querySelectorAll(".compare-dumbbell__mark");
    expect([...dots].map((d) => d.getAttribute("data-shape"))).toEqual(["circle", "diamond"]);
    expect(row.querySelector(".compare-dumbbell__mark--weekday")).not.toBeNull();
    expect(row.querySelector(".compare-dumbbell__mark--weekend")).not.toBeNull();
    expect(within(row).getByTestId("compare-line")).toBeInTheDocument();
    // Route "2" runs 2.2 and 3.5 on a 0-4 axis: the dots sit at 0.55 and 0.875 of the axis.
    const at = [...row.querySelectorAll<HTMLElement>(".compare-dumbbell__dot")].map((d) => d.style.getPropertyValue("--bar-share"));
    expect(at).toEqual(["0.55", "0.875"]);
  });

  it("shows the legend above the rows with both marks, and the axis above the rows", () => {
    mount();
    const legend = screen.getByTestId("compare-bars-legend");
    expect(legend).toHaveTextContent("Weekday");
    expect(legend).toHaveTextContent("Weekend/Holiday");
    expect([...legend.querySelectorAll(".compare-dumbbell__mark")].map((d) => d.getAttribute("data-shape"))).toEqual(["circle", "diamond"]);
    const rowOne = screen.getAllByTestId("compare-row")[0];
    const axis = screen.getByTestId("compare-axis");
    expect(legend.compareDocumentPosition(axis) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(axis.compareDocumentPosition(rowOne) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(axis).toHaveTextContent("Average delay (min)");
  });

  it("lists the top 15 and folds the rest behind a disclosure naming how many", async () => {
    mount(many(40));
    expect(screen.getAllByTestId("compare-row")).toHaveLength(15);
    const fold = screen.getByRole("button", { name: "25 more routes" });
    expect(fold).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(fold);
    expect(fold).toHaveAttribute("aria-expanded", "true");
    expect(screen.getAllByTestId("compare-row")).toHaveLength(40);
  });

  it("has no disclosure when everything fits, and folds again for a different list", async () => {
    const { rerender } = mount(many(15));
    expect(screen.queryByRole("button", { name: /more routes/ })).toBeNull();
    const ui = (key: string) => <MemoryRouter initialEntries={["/agencies/1/compare"]}><CompareBars rows={many(20)} resetKey={key} /></MemoryRouter>;
    rerender(ui("scope-a"));
    await userEvent.click(screen.getByRole("button", { name: "5 more routes" }));
    expect(screen.getAllByTestId("compare-row")).toHaveLength(20);
    rerender(ui("scope-b"));
    expect(screen.getAllByTestId("compare-row")).toHaveLength(15);
  });

  it("carries both means and their sample counts for a hover and a screen reader", async () => {
    mount();
    const row = screen.getAllByTestId("compare-row")[0];
    expect(row).toHaveTextContent("Weekday 2.2 min (90 observations)");
    expect(row).toHaveTextContent("Weekend/Holiday 3.5 min (400 observations)");
    await userEvent.hover(row);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("2: Weekday 2.2 min (90 observations) · Weekend/Holiday 3.5 min (400 observations)");
  });

  it("marks a row resting on fewer observations than the few-data floor", () => {
    mount();
    const gaps = screen.getAllByTestId("compare-gap");
    expect(gaps[0].querySelector(".caveat-badge")).not.toBeNull();
    expect(gaps[1].querySelector(".caveat-badge")).toBeNull();
  });

  it("switches to the table view of the same figures and back", async () => {
    mount();
    expect(screen.getByRole("button", { name: "Chart" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: "Table" }));
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.queryByTestId("compare-bars-legend")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Chart" }));
    expect(screen.getByTestId("compare-bars-legend")).toBeInTheDocument();
  });

  it("keeps the few-data mark in the table view, with both sides' observations behind it", async () => {
    mount();
    await userEvent.click(screen.getByRole("button", { name: "Table" }));
    const [thin, full] = screen.getAllByRole("row").slice(1);
    expect(within(thin).getByText("few data")).toBeInTheDocument();
    expect(within(full).queryByText("few data")).toBeNull();
    await userEvent.hover(within(thin).getByText("few data"));
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Weekday 3.4 min (120 observations) · Weekend/Holiday 2.7 min (80 observations)");
  });

  it("leaves a side with no reading undrawn and the gap blank", () => {
    mount([["885", null, 1.1, "", "", null, 50]]);
    const row = screen.getByTestId("compare-row");
    expect(row.querySelectorAll(".compare-dumbbell__mark")).toHaveLength(1);
    expect(screen.queryByTestId("compare-line")).toBeNull();
    expect(screen.getByTestId("compare-gap")).toHaveTextContent("—");
  });
});
