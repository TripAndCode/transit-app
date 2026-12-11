import { describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../test/renderWithProviders";
import { TablePager } from "./TablePager";

function setup(props: { page?: number; count?: number; showAll?: boolean } = {}) {
  const onPage = vi.fn();
  const onShowAll = vi.fn();
  renderWithProviders(
    <TablePager page={props.page ?? 0} pageSize={20} count={props.count ?? 47} showAll={props.showAll ?? false} onPage={onPage} onShowAll={onShowAll} />,
  );
  return { onPage, onShowAll };
}

describe("TablePager", () => {
  it("names the ranks on the first page, with the next page's size and no way back", () => {
    setup();
    const nav = screen.getByRole("navigation", { name: "Table pages" });
    expect(nav).toHaveTextContent("Ranks 1–20 of 47 routes");
    expect(screen.queryByRole("button", { name: /^Previous/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Next 20 routes" })).toBeInTheDocument();
  });

  it("counts only the routes left on the page before the last", () => {
    setup({ page: 1 });
    expect(screen.getByText("Ranks 21–40 of 47 routes")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next 7 routes" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous 20 routes" })).toBeInTheDocument();
  });

  it("ends on the last page with a way back and no way on", () => {
    setup({ page: 2 });
    expect(screen.getByText("Ranks 41–47 of 47 routes")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous 20 routes" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Next/ })).toBeNull();
  });

  it("turns to the page either side", async () => {
    const { onPage } = setup({ page: 1 });
    await userEvent.click(screen.getByRole("button", { name: "Next 7 routes" }));
    expect(onPage).toHaveBeenLastCalledWith(2);
    await userEvent.click(screen.getByRole("button", { name: "Previous 20 routes" }));
    expect(onPage).toHaveBeenLastCalledWith(0);
  });

  it("shows every route on request", async () => {
    const { onShowAll } = setup();
    await userEvent.click(screen.getByRole("button", { name: "Show all 47 routes" }));
    expect(onShowAll).toHaveBeenCalledWith(true);
  });

  it("says every route is shown and offers the pages back", async () => {
    const { onShowAll } = setup({ showAll: true });
    expect(screen.getByText("All 47 routes shown")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^(Next|Previous)/ })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Show 20 at a time" }));
    expect(onShowAll).toHaveBeenCalledWith(false);
  });
});
