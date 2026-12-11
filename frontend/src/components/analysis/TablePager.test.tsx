import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../test/renderWithProviders";
import { TablePager } from "./TablePager";

function setup(props: { page?: number; count?: number; total?: number; showAll?: boolean } = {}) {
  const onPage = vi.fn();
  const onShowAll = vi.fn();
  const count = props.count ?? 47;
  renderWithProviders(
    <TablePager
      page={props.page ?? 0}
      pageSize={20}
      count={count}
      total={props.total ?? count}
      showAll={props.showAll ?? false}
      onPage={onPage}
      onShowAll={onShowAll}
    />,
  );
  return { onPage, onShowAll };
}

describe("TablePager", () => {
  it("names the ranks on the first page, with the next page's size and the way back unavailable", async () => {
    const { onPage } = setup();
    const nav = screen.getByRole("navigation", { name: "Table pages" });
    expect(nav).toHaveTextContent("Ranks 1–20 of 47 routes");
    const back = screen.getByRole("button", { name: /^Previous/ });
    expect(back).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(back);
    expect(onPage).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Next 20 routes" })).not.toHaveAttribute("aria-disabled");
  });

  it("counts only the routes left on the page before the last", () => {
    setup({ page: 1 });
    expect(screen.getByText("Ranks 21–40 of 47 routes")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next 7 routes" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous 20 routes" })).not.toHaveAttribute("aria-disabled");
  });

  it("ends on the last page with a way back and the way on unavailable", async () => {
    const { onPage } = setup({ page: 2 });
    expect(screen.getByText("Ranks 41–47 of 47 routes")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous 20 routes" })).not.toHaveAttribute("aria-disabled");
    const on = screen.getByRole("button", { name: /^Next/ });
    expect(on).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(on);
    expect(onPage).not.toHaveBeenCalled();
  });

  it("keeps the focus where it was when a page turn reaches either end", async () => {
    function Harness() {
      const [page, setPage] = useState(0);
      return <TablePager page={page} pageSize={20} count={47} total={47} showAll={false} onPage={setPage} onShowAll={() => {}} />;
    }
    renderWithProviders(<Harness />);
    screen.getByRole("button", { name: /^Next/ }).focus();
    await userEvent.keyboard("{Enter}");
    await userEvent.keyboard("{Enter}");
    expect(screen.getByText("Ranks 41–47 of 47 routes")).toBeInTheDocument();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: /^Next/ }));
    screen.getByRole("button", { name: /^Previous/ }).focus();
    await userEvent.keyboard("{Enter}");
    await userEvent.keyboard("{Enter}");
    expect(screen.getByText("Ranks 1–20 of 47 routes")).toBeInTheDocument();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: /^Previous/ }));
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

  it("ranks against every route when it holds only the top of them, and never calls those all", () => {
    setup({ count: 500, total: 600 });
    expect(screen.getByText("Ranks 1–20 of 600 routes")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Show all/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Show the top 500 routes" })).toBeInTheDocument();
  });

  it("says only the top routes are shown when it holds only the top of them", () => {
    setup({ count: 500, total: 600, showAll: true });
    expect(screen.getByText("Top 500 routes shown")).toBeInTheDocument();
    expect(screen.queryByText(/All 500/)).toBeNull();
  });
});
