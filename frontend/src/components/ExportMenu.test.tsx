import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent, cleanup, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import * as adminHook from "../api/useIsAdmin";
import * as snapshots from "../api/snapshots";
import i18n from "../i18n";
import { ExportMenu } from "./ExportMenu";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

type Row = { a: string };
const columns = [{ header: "a", value: (r: Row) => r.a }];

function renderMenu(initialPath: string, props: Partial<React.ComponentProps<typeof ExportMenu<Row>>> = {}) {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <ExportMenu<Row> csv={{ filenameBase: "test", rows: [{ a: "1" }], columns }} {...props} />
    </MemoryRouter>,
  );
}

function openMenu() {
  fireEvent.click(screen.getByRole("button", { name: /export/i }));
}

describe("ExportMenu", () => {
  it("copies a link containing the current useUrlState query keys", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    renderMenu("/agencies/1/reports?from=2026-01-01&to=2026-01-31&view=saved");
    openMenu();
    fireEvent.click(screen.getByRole("menuitem", { name: /copy link|link/i }));
    await vi.waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
    const copiedUrl = writeText.mock.calls[0][0] as string;
    expect(copiedUrl).toContain("from=2026-01-01");
    expect(copiedUrl).toContain("to=2026-01-31");
    expect(copiedUrl).toContain("view=saved");
  });

  it("falls back to a selectable input when the clipboard API is unavailable", async () => {
    vi.stubGlobal("navigator", { ...navigator, clipboard: undefined });
    renderMenu("/agencies/1/reports?view=saved");
    openMenu();
    fireEvent.click(screen.getByRole("menuitem", { name: /copy link|link/i }));
    const fallbackInput = await screen.findByRole("textbox");
    expect((fallbackInput as HTMLInputElement).value).toContain("view=saved");
  });

  it("falls back to a selectable input when clipboard.writeText rejects", async () => {
    const writeText = vi.fn().mockRejectedValue(new Error("denied"));
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    renderMenu("/agencies/1/reports?view=saved");
    openMenu();
    fireEvent.click(screen.getByRole("menuitem", { name: /copy link|link/i }));
    const fallbackInput = await screen.findByRole("textbox");
    expect((fallbackInput as HTMLInputElement).value).toContain("view=saved");
  });

  it("does not render a CSV item when no csv spec is given", () => {
    renderMenu("/agencies/1/reports", { csv: null });
    openMenu();
    expect(screen.queryByRole("menuitem", { name: /csv/i })).not.toBeInTheDocument();
  });

  it("triggers a CSV download via buildCsv when the CSV item is clicked", () => {
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    renderMenu("/agencies/1/reports");
    openMenu();
    fireEvent.click(screen.getByRole("menuitem", { name: /csv/i }));
    expect(clickSpy).toHaveBeenCalledTimes(1);
    clickSpy.mockRestore();
  });

  it("closes the menu on Escape", () => {
    renderMenu("/agencies/1/reports");
    openMenu();
    expect(screen.getByRole("menu")).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("closes when focus leaves it entirely, as Tab off the last item does", () => {
    // Escape and an outside click both fire; walking off the end fires
    // neither, and leaves a mounted role="menu" with aria-expanded still
    // true behind a user who has already moved on.
    renderMenu("/agencies/1/reports");
    openMenu();
    const outside = document.createElement("button");
    document.body.appendChild(outside);

    fireEvent.blur(screen.getByRole("menu"), { relatedTarget: outside });
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /export/i })).toHaveAttribute("aria-expanded", "false");
    outside.remove();
  });

  it("stays open while focus moves between its own items", () => {
    renderMenu("/agencies/1/reports");
    openMenu();
    const items = screen.getAllByRole("menuitem");

    fireEvent.blur(screen.getByRole("menu"), { relatedTarget: items[1] });
    expect(screen.getByRole("menu")).toBeInTheDocument();
  });

  it("moves focus onto the first item when the menu opens", () => {
    renderMenu("/agencies/1/reports");
    openMenu();
    expect(screen.getAllByRole("menuitem")[0]).toHaveFocus();
  });

  it("walks the items with the arrow keys, wrapping at both ends", () => {
    renderMenu("/agencies/1/reports");
    openMenu();
    const items = screen.getAllByRole("menuitem");
    expect(items.length).toBeGreaterThan(1);

    fireEvent.keyDown(items[0], { key: "ArrowDown" });
    expect(items[1]).toHaveFocus();
    fireEvent.keyDown(items[1], { key: "ArrowUp" });
    expect(items[0]).toHaveFocus();
    fireEvent.keyDown(items[0], { key: "ArrowUp" });
    expect(items[items.length - 1]).toHaveFocus();
    fireEvent.keyDown(items[items.length - 1], { key: "ArrowDown" });
    expect(items[0]).toHaveFocus();
  });

  it("jumps to the first and last item with Home and End", () => {
    renderMenu("/agencies/1/reports");
    openMenu();
    const items = screen.getAllByRole("menuitem");
    fireEvent.keyDown(items[0], { key: "End" });
    expect(items[items.length - 1]).toHaveFocus();
    fireEvent.keyDown(items[items.length - 1], { key: "Home" });
    expect(items[0]).toHaveFocus();
  });

  it("returns focus to the trigger when Escape closes the menu", () => {
    renderMenu("/agencies/1/reports");
    const trigger = screen.getByRole("button", { name: /export/i });
    openMenu();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });
});

describe("ExportMenu placement", () => {
  function openWithTriggerAt(left: number, right: number) {
    const { container } = renderMenu("/agencies/1/reports");
    const trigger = screen.getByRole("button", { name: /export/i });
    vi.spyOn(trigger, "getBoundingClientRect").mockReturnValue(
      { left, right, top: 100, bottom: 130, width: right - left, height: 30, x: left, y: 100, toJSON: () => ({}) } as DOMRect,
    );
    openMenu();
    return container.querySelector(".export-menu");
  }

  it("opens rightward from a trigger left of the page's middle", () => {
    expect(window.innerWidth).toBe(1024);
    expect(openWithTriggerAt(24, 118)).toHaveClass("export-menu--start");
  });

  it("keeps the panel under the trigger's right edge from a trigger right of the middle", () => {
    expect(openWithTriggerAt(900, 1000)).not.toHaveClass("export-menu--start");
  });

  // An 800px window with the 248px rail open: anchored at its right edge, the
  // panel would start at 226px, behind the rail, where the pane cuts it off.
  it("weighs the room inside the scrolling pane that clips it, not the whole window", () => {
    vi.stubGlobal("innerWidth", 800);
    const { container } = render(
      <MemoryRouter>
        <main data-testid="pane" style={{ overflowY: "auto" }}>
          <ExportMenu<Row> csv={{ filenameBase: "test", rows: [{ a: "1" }], columns }} />
        </main>
      </MemoryRouter>,
    );
    const rect = (left: number, right: number) =>
      ({ left, right, top: 0, bottom: 30, width: right - left, height: 30, x: left, y: 0, toJSON: () => ({}) }) as DOMRect;
    vi.spyOn(screen.getByTestId("pane"), "getBoundingClientRect").mockReturnValue(rect(248, 800));
    vi.spyOn(screen.getByRole("button", { name: /export/i }), "getBoundingClientRect").mockReturnValue(rect(380, 474));
    openMenu();
    expect(container.querySelector(".export-menu")).toHaveClass("export-menu--start");
  });
});

describe("ExportMenu snapshot", () => {
  const SPEC = { screen: "route_table" as const, agencyId: 3, query: "from=2026-10-01&to=2026-10-31&sort=avg&limit=50" };
  const ID = "X".repeat(22);

  function created() {
    return {
      snapshot_id: ID,
      path: `/s/${ID}`,
      created_at: "2026-11-09T05:05:00Z",
      screen: "route_table",
      agency_id: 3,
      method_version: "2026.11.0",
    };
  }

  it("offers a snapshot only to an admin, and only where the screen names one", () => {
    const isAdmin = vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(false);
    renderMenu("/agencies/3/routes", { csv: null, snapshot: SPEC });
    openMenu();
    expect(screen.queryByRole("menuitem", { name: /snapshot/i })).toBeNull();
    cleanup();
    isAdmin.mockReturnValue(true);
    renderMenu("/agencies/3/routes", { csv: null });
    openMenu();
    expect(screen.queryByRole("menuitem", { name: /snapshot/i })).toBeNull();
    cleanup();
    renderMenu("/agencies/3/routes", { csv: null, snapshot: SPEC });
    openMenu();
    expect(screen.getByRole("menuitem", { name: /snapshot/i })).toBeInTheDocument();
  });

  it("stores the screen's own query and copies the snapshot's link", async () => {
    vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(true);
    const create = vi.spyOn(snapshots, "createSnapshot").mockResolvedValue(created());
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    renderMenu("/agencies/3/routes", { csv: null, snapshot: SPEC });
    openMenu();
    fireEvent.click(screen.getByRole("menuitem", { name: /snapshot/i }));
    await vi.waitFor(() => expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/s/${ID}`));
    expect(create).toHaveBeenCalledWith(SPEC);
    expect(screen.getByRole("status")).toHaveTextContent("Snapshot created; link copied");
    expect(screen.getByRole("link", { name: `${window.location.origin}/s/${ID}` })).toBeInTheDocument();
  });

  it("hands over the snapshot's link to select when the clipboard is unavailable", async () => {
    vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(true);
    vi.spyOn(snapshots, "createSnapshot").mockResolvedValue(created());
    vi.stubGlobal("navigator", { ...navigator, clipboard: undefined });
    renderMenu("/agencies/3/routes", { csv: null, snapshot: SPEC });
    openMenu();
    fireEvent.click(screen.getByRole("menuitem", { name: /snapshot/i }));
    const input = await screen.findByRole("textbox");
    expect((input as HTMLInputElement).value).toBe(`${window.location.origin}/s/${ID}`);
  });

  it("says so, calmly, when the snapshot could not be made", async () => {
    vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(true);
    vi.spyOn(snapshots, "createSnapshot").mockRejectedValue(new Error("boom"));
    renderMenu("/agencies/3/routes", { csv: null, snapshot: SPEC });
    openMenu();
    fireEvent.click(screen.getByRole("menuitem", { name: /snapshot/i }));
    expect(await screen.findByText("Couldn't create the snapshot")).toBeInTheDocument();
  });
});

describe("ExportMenu office files", () => {
  const BASE = "/api/3/reports/council_summary?from=2026-10-01&to=2026-10-31";

  it("offers no Excel or PowerPoint file where the screen names no endpoint", () => {
    renderMenu("/agencies/3/reports", { csv: null });
    openMenu();
    expect(screen.queryByRole("menuitem", { name: /excel/i })).toBeNull();
    expect(screen.queryByRole("menuitem", { name: /powerpoint/i })).toBeNull();
  });

  it("links each file to the endpoint in its format and the UI's language", () => {
    renderMenu("/agencies/3/reports", { csv: null, officeHref: BASE });
    openMenu();
    const excel = screen.getByRole("menuitem", { name: /excel/i });
    const slides = screen.getByRole("menuitem", { name: /powerpoint/i });
    expect(excel).toHaveAttribute("href", expect.stringMatching(new RegExp(`^${BASE.replace(/[?]/g, "\\?")}&format=xlsx&lang=(ja|en)$`)));
    expect(slides).toHaveAttribute("href", expect.stringMatching(/&format=pptx&lang=(ja|en)$/));
    expect(excel).toHaveAttribute("download");
  });

  it("starts the query string on an endpoint that has none", () => {
    renderMenu("/s/x", { csv: null, officeHref: "/api/snapshots/abc/export" });
    openMenu();
    expect(screen.getByRole("menuitem", { name: /excel/i })).toHaveAttribute(
      "href",
      expect.stringMatching(/^\/api\/snapshots\/abc\/export\?format=xlsx&lang=/),
    );
  });

  it("reaches the file links with the arrow keys and closes once one is chosen", () => {
    renderMenu("/agencies/3/reports", { csv: null, officeHref: BASE });
    openMenu();
    const items = screen.getAllByRole("menuitem");
    fireEvent.keyDown(items[0], { key: "ArrowDown" });
    expect(screen.getByRole("menuitem", { name: /powerpoint/i })).toHaveFocus();
    fireEvent.click(screen.getByRole("menuitem", { name: /powerpoint/i }));
    expect(screen.queryByRole("menu")).toBeNull();
  });
});

describe("ExportMenu groups", () => {
  const SPEC = { screen: "route_table" as const, agencyId: 3, query: "from=2026-10-01&to=2026-10-31" };
  const chart = { current: document.createElement("div") };
  const names = (items: HTMLElement[]) => items.map((item) => item.textContent?.trim());

  it("groups downloads first, then sharing, then what only an admin may do", () => {
    vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(true);
    renderMenu("/agencies/3/reports", { svgContainerRef: chart, officeHref: "/api/3/reports/x?from=a", snapshot: SPEC });
    openMenu();
    expect(names(screen.getAllByRole("menuitem"))).toEqual([
      "PNG image",
      "CSV (.csv)",
      "Excel workbook (.xlsx)",
      "PowerPoint, 3 slides (.pptx)",
      "Create share link",
      "Print / Save as PDF",
      "Create snapshot",
    ]);
    expect(names(within(screen.getByRole("group", { name: "Download" })).getAllByRole("menuitem"))).toEqual([
      "PNG image",
      "CSV (.csv)",
      "Excel workbook (.xlsx)",
      "PowerPoint, 3 slides (.pptx)",
    ]);
    expect(names(within(screen.getByRole("group", { name: "Admins only" })).getAllByRole("menuitem"))).toEqual(["Create snapshot"]);
    expect(screen.getAllByRole("separator")).toHaveLength(2);
  });

  it("offers the download group where the screen gives only its chart", () => {
    renderMenu("/agencies/3/reports", { csv: null, svgContainerRef: chart });
    openMenu();
    expect(names(within(screen.getByRole("group", { name: "Download" })).getAllByRole("menuitem"))).toEqual(["PNG image"]);
    expect(screen.getAllByRole("separator")).toHaveLength(1);
  });

  it("draws no heading or separator around a group that is empty", () => {
    renderMenu("/agencies/3/reports", { csv: null });
    openMenu();
    expect(screen.queryByRole("group")).toBeNull();
    expect(screen.queryAllByRole("separator")).toHaveLength(0);
    expect(screen.queryByText("Download")).toBeNull();
  });

  it("shows a guest no admin heading even where the screen offers a snapshot", () => {
    vi.spyOn(adminHook, "useIsAdmin").mockReturnValue(false);
    renderMenu("/agencies/3/routes", { snapshot: SPEC });
    openMenu();
    expect(screen.queryByRole("group", { name: "Admins only" })).toBeNull();
    expect(screen.queryByText("Admins only")).toBeNull();
    expect(screen.getAllByRole("separator")).toHaveLength(1);
  });

  it("links the server's CSV and Excel files in the UI's language", () => {
    renderMenu("/agencies/1/routes", {
      csv: null,
      fileLinks: {
        csv: "/api/1/reports/route_table?from=x&format=csv",
        xlsx: "/api/1/reports/route_table?from=x&format=xlsx",
      },
    });
    openMenu();
    const download = within(screen.getByRole("group", { name: "Download" })).getAllByRole("menuitem");
    expect(names(download)).toEqual(["CSV (.csv)", "Excel workbook (.xlsx)"]);
    expect(download[0]).toHaveAttribute("href", expect.stringMatching(/^\/api\/1\/reports\/route_table\?from=x&format=csv&lang=(ja|en)$/));
    expect(download[1]).toHaveAttribute("href", expect.stringMatching(/^\/api\/1\/reports\/route_table\?from=x&format=xlsx&lang=(ja|en)$/));
    expect(download[0]).toHaveAttribute("download");
    fireEvent.click(download[0]);
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("keeps a CSV that is not ready reachable but inert", () => {
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    renderMenu("/agencies/1/routes", { csv: { filenameBase: "t", rows: [], columns, disabled: true } });
    openMenu();
    const item = screen.getByRole("menuitem", { name: "CSV (.csv)" });
    expect(item).toHaveAttribute("aria-disabled", "true");
    expect(item).toHaveFocus();
    fireEvent.click(item);
    expect(clickSpy).not.toHaveBeenCalled();
    expect(screen.getByRole("menu")).toBeInTheDocument();
    fireEvent.keyDown(item, { key: "ArrowDown" });
    expect(screen.getByRole("menuitem", { name: "Create share link" })).toHaveFocus();
  });

  it("lists a screen's own downloads after the built-in ones and closes once one is made", async () => {
    const json = vi.fn();
    renderMenu("/agencies/1/ask", {
      csv: null,
      items: [{ id: "json", label: "JSON (includes the conversation)", onSelect: json }],
    });
    openMenu();
    const download = within(screen.getByRole("group", { name: "Download" })).getAllByRole("menuitem");
    expect(names(download)).toEqual(["JSON (includes the conversation)"]);
    fireEvent.click(download[0]);
    await vi.waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
    expect(json).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("says a screen's own download failed and keeps the menu open to retry", async () => {
    const failing = vi.fn().mockRejectedValue(new Error("canvas"));
    renderMenu("/agencies/1/ask", {
      csv: null,
      items: [{ id: "png", label: "PNG image", onSelect: failing }],
    });
    openMenu();
    fireEvent.click(screen.getByRole("menuitem", { name: "PNG image" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Could not create the file");
    expect(screen.getByRole("menu")).toBeInTheDocument();
  });

  it("leaves out the share link, print and the separator before them when a screen has no link to share", () => {
    renderMenu("/agencies/1/ask", {
      csv: null,
      showShareLink: false,
      showPrint: false,
      items: [{ id: "json", label: "JSON", onSelect: () => {} }],
    });
    openMenu();
    expect(names(screen.getAllByRole("menuitem"))).toEqual(["JSON"]);
    expect(screen.queryByRole("separator")).toBeNull();
  });

  it("names the menu 書き出し in Japanese and Export in English", () => {
    expect(i18n.getFixedT("ja", "design")("exportMenu")).toBe("書き出し");
    expect(i18n.getFixedT("en", "design")("exportMenu")).toBe("Export");
  });
});
