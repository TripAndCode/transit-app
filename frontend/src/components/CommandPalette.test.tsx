import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { screen, fireEvent, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { renderWithProviders } from "../test/renderWithProviders";
import { CommandPalette } from "./CommandPalette";
import * as paletteRoutes from "./paletteRoutes";
import * as hooks from "../api/hooks";
import type { Agency, Route as ApiRoute } from "../api/types";
import { rememberScreenScope } from "../api/screenScope";
import { blockStorage } from "../test/blockStorage";

const agencies: Agency[] = [
  { agency_id: 1, agency_name: "Hokuriku Transit", feed_url: "", static_url: null, latest_data_date: null, capability_tier: "full" },
  { agency_id: 2, agency_name: "Kaga Bay Bus", feed_url: "", static_url: null, latest_data_date: null, capability_tier: "full" },
];

const routes: ApiRoute[] = [
  { route_id: "r42", route_short_name: "42", route_long_name: "Port Line", route_code: "42", trip_headsigns: [] },
];

function Probe() {
  const location = useLocation();
  return (
    <div>
      <div data-testid="pathname">{location.pathname}</div>
      <div data-testid="search">{location.search}</div>
    </div>
  );
}

const twelveRoutes: ApiRoute[] = [
  { route_id: "111", route_short_name: "12", route_long_name: "12号線", route_code: "111", trip_headsigns: [] },
  { route_id: "222", route_short_name: "12", route_long_name: "12号線", route_code: "222", trip_headsigns: [] },
  { route_id: "333", route_short_name: "70-3", route_long_name: "あさひが丘線", route_code: "333", trip_headsigns: [], origin_name: "広島バスセンター", destination_name: "あさひが丘下" },
];

const GROUP_ORDER = ["Recent", "Go to", "Agencies", "Routes", "Reports", "Time bands", "Actions"];

function renderPalette(initialPath = "/agencies/1/overview", extra?: React.ReactNode, routeData: ApiRoute[] = routes) {
  vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: agencies, isPending: false } as never);
  vi.spyOn(hooks, "useRoutes").mockReturnValue({ data: routeData, isPending: false } as never);
  return renderWithProviders(
    <MemoryRouter initialEntries={[initialPath]}>
      <CommandPalette />
      <Probe />
      {extra}
    </MemoryRouter>,
  );
}

function openWithCtrlK() {
  fireEvent.keyDown(document, { key: "k", ctrlKey: true });
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("CommandPalette", () => {
  it("renders nothing until opened", () => {
    renderPalette();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("opens on Ctrl+K / Cmd+K", () => {
    renderPalette();
    openWithCtrlK();
    expect(screen.getByRole("dialog", { name: "Command palette" })).toBeInTheDocument();
  });

  it("renders through the shared overlay base", () => {
    renderPalette();
    openWithCtrlK();
    expect(screen.getByRole("dialog")).toHaveClass("ui-overlay-panel", "cmdp-palette");
    expect(screen.getByRole("presentation")).toHaveClass("ui-overlay-scrim", "cmdp-overlay");
  });

  it("ignores Ctrl+K while focus is in a text input elsewhere on the page", () => {
    renderPalette("/agencies/1/overview", <input data-testid="outside-input" />);
    const outside = screen.getByTestId("outside-input");
    fireEvent.keyDown(outside, { key: "k", ctrlKey: true });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("filters the list as the user types and navigates on Enter", async () => {
    const user = userEvent.setup();
    renderPalette();
    openWithCtrlK();
    const input = screen.getByRole("combobox");
    await user.type(input, "Pulse");
    expect(screen.getByText("Pulse")).toBeInTheDocument();
    expect(screen.queryByText("Live")).toBeNull();
    fireEvent.keyDown(input, { key: "Enter" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByTestId("pathname").textContent).toBe("/agencies/1/pulse");
  });

  it("still finds the notebook by its former name, typed as 'ask'", async () => {
    const user = userEvent.setup();
    renderPalette();
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "ask");
    expect(screen.getByText("Notebook")).toBeInTheDocument();
  });

  it("shows no-results copy when nothing matches", async () => {
    const user = userEvent.setup();
    renderPalette();
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "zzzznomatch");
    expect(screen.getByText("No matching items")).toBeInTheDocument();
  });

  it("closes on Escape and restores focus to whatever was focused before opening", () => {
    renderPalette("/agencies/1/overview", <button>trigger</button>);
    const trigger = screen.getByText("trigger");
    trigger.focus();
    expect(document.activeElement).toBe(trigger);

    openWithCtrlK();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(document.activeElement).toBe(screen.getByRole("combobox"));

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });

  describe("go-to chords", () => {
    it("opens the destination with its own filters, not the current screen's", () => {
      rememberScreenScope("1", "time", "dow=sat,sun");
      renderPalette("/agencies/1/live?from=2026-06-01&to=2026-06-07");
      fireEvent.keyDown(document, { key: "g" });
      fireEvent.keyDown(document, { key: "t" });
      expect(screen.getByTestId("pathname").textContent).toBe("/agencies/1/time");
      expect(screen.getByTestId("search").textContent).toBe("?dow=sat,sun");
    });

    it("navigates to live on g then l when nothing is focused in a text field", () => {
      renderPalette();
      fireEvent.keyDown(document, { key: "g" });
      fireEvent.keyDown(document, { key: "l" });
      expect(screen.getByTestId("pathname").textContent).toBe("/agencies/1/live");
    });

    it.each([
      ["p", "pulse"],
      ["r", "routes"],
      ["t", "time"],
      ["w", "why"],
      ["c", "compare"],
      ["e", "reports"],
      ["q", "ask"],
    ])("navigates on g then %s to %s", (key, dest) => {
      renderPalette();
      fireEvent.keyDown(document, { key: "g" });
      fireEvent.keyDown(document, { key });
      expect(screen.getByTestId("pathname").textContent).toBe(`/agencies/1/${dest}`);
    });

    it("ignores the chord while focus is in a text input", () => {
      renderPalette("/agencies/1/overview", <input data-testid="outside-input" />);
      const outside = screen.getByTestId("outside-input");
      fireEvent.keyDown(outside, { key: "g" });
      fireEvent.keyDown(outside, { key: "l" });
      expect(screen.getByTestId("pathname").textContent).toBe("/agencies/1/overview");
    });

    it("does not fire on a bare 'l' without a preceding 'g'", () => {
      renderPalette();
      fireEvent.keyDown(document, { key: "l" });
      expect(screen.getByTestId("pathname").textContent).toBe("/agencies/1/overview");
      expect(screen.queryByRole("dialog")).toBeNull();
    });
  });

  it("opens the shortcut sheet on '?' and lists the go-to chords for every destination plus Notebook", () => {
    renderPalette();
    fireEvent.keyDown(document, { key: "?" });
    const dialog = screen.getByRole("dialog", { name: "Keyboard shortcuts" });
    for (const name of ["Pulse", "Routes", "Time", "Why", "Day types & agencies", "Live", "Reports", "Notebook"]) {
      expect(within(dialog).getByText(`Go to ${name}`)).toBeInTheDocument();
    }
    expect(within(dialog).getByText("Show this shortcut list")).toBeInTheDocument();
  });

  it("closes the shortcut sheet on Escape", () => {
    renderPalette();
    fireEvent.keyDown(document, { key: "?" });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("shows one row per route name, and opens the Routes list on its variants over the screen's remembered filters", async () => {
    rememberScreenScope("1", "routes", "routes=7&dow=weekend");
    const user = userEvent.setup();
    renderPalette("/agencies/1/live?from=2026-06-01&to=2026-06-07", undefined, twelveRoutes);
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "号線");
    const rows = screen.getAllByRole("option", { name: /^12号線/ });
    expect(rows).toHaveLength(1);
    expect(rows[0]).toHaveTextContent("2 variants");
    await user.click(rows[0]);
    expect(screen.getByTestId("pathname").textContent).toBe("/agencies/1/routes");
    const search = new URLSearchParams(screen.getByTestId("search").textContent ?? "");
    expect(search.get("routes")).toBe("111,222");
    expect(search.get("dow")).toBe("weekend");
    expect(search.has("from")).toBe(false);
    expect(JSON.parse(localStorage.getItem("transit.commandPaletteRecents") ?? "[]")).toContain("routes:111,222");
  });

  it("names a single-variant route with where it runs", async () => {
    const user = userEvent.setup();
    renderPalette("/agencies/1/overview", undefined, twelveRoutes);
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "70-3");
    expect(screen.getByRole("option", { name: /70-3 あさひが丘線.*広島バスセンター → あさひが丘下/ })).toBeInTheDocument();
  });

  it("finds a route by its destination and says the destination matched", async () => {
    const user = userEvent.setup();
    renderPalette("/agencies/1/overview", undefined, twelveRoutes);
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "丘下");
    expect(screen.getByRole("option", { name: /70-3 あさひが丘線.*Destination: あさひが丘下/ })).toBeInTheDocument();
  });

  it("selecting a route opens its dossier with the Routes screen's own filters, not the current screen's", async () => {
    rememberScreenScope("1", "routes", "routes=7&dow=weekend");
    const user = userEvent.setup();
    renderPalette("/agencies/1/live?from=2026-06-01&to=2026-06-07");
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "42");
    await user.click(screen.getByRole("option", { name: /^42/ }));
    expect(screen.getByTestId("pathname").textContent).toBe("/agencies/1/routes/42");
    const search = new URLSearchParams(screen.getByTestId("search").textContent ?? "");
    expect(search.get("dow")).toBe("weekend");
    expect(search.has("from")).toBe(false);
    expect(search.has("routes")).toBe(false);
  });

  it("names the screen a report opens on", async () => {
    const user = userEvent.setup();
    renderPalette();
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "Dwell");
    const option = screen.getByText("Dwell/running time").closest('[role="option"]') as HTMLElement;
    expect(within(option).getByText("Why")).toBeInTheDocument();
    expect(option.textContent).not.toContain("analysis/");
  });

  it("selecting a report opens the screen that hosts it", async () => {
    const user = userEvent.setup();
    renderPalette("/agencies/1/live?from=2026-06-01&to=2026-06-07");
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "Dwell");
    await user.click(screen.getByText("Dwell/running time"));
    expect(screen.getByTestId("pathname").textContent).toBe("/agencies/1/why");
    const search = new URLSearchParams(screen.getByTestId("search").textContent ?? "");
    expect(search.has("report")).toBe(false);
    expect(search.has("from")).toBe(false);
  });

  it("applying a time band keeps the screen's own URL state (sub tab, map style, focus)", async () => {
    const user = userEvent.setup();
    renderPalette("/agencies/1/map?style=satellite&route_focus=42&trip=T9&sub_tab=hotspots&dow=weekday");
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "Evening");
    await user.click(screen.getByText(/^Evening/));
    const params = new URLSearchParams(screen.getByTestId("search").textContent ?? "");
    expect(screen.getByTestId("pathname").textContent).toBe("/agencies/1/map");
    expect(params.get("time_band")).toBe("evening");
    expect(params.get("style")).toBe("satellite");
    expect(params.get("route_focus")).toBe("42");
    expect(params.get("trip")).toBe("T9");
    expect(params.get("sub_tab")).toBe("hotspots");
    expect(params.get("dow")).toBe("weekday");
  });

  it("applying a time band replaces an hour filter, which would otherwise win over it", async () => {
    const user = userEvent.setup();
    renderPalette("/agencies/1/overview?hour=8");
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "Evening");
    await user.click(screen.getByText(/^Evening/));
    const params = new URLSearchParams(screen.getByTestId("search").textContent ?? "");
    expect(params.get("time_band")).toBe("evening");
    expect(params.has("hour")).toBe(false);
  });

  it("selecting a time band updates the current page's query string", async () => {
    const user = userEvent.setup();
    renderPalette();
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "Morning");
    await user.click(screen.getByText("Morning (05–09)"));
    expect(screen.getByTestId("pathname").textContent).toBe("/agencies/1/overview");
    expect(screen.getByTestId("search").textContent).toContain("time_band=morning");
  });

  it("switching agencies keeps the current destination and the active range context", async () => {
    const user = userEvent.setup();
    renderPalette("/agencies/1/time?from=2026-06-01&to=2026-06-07");
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "Kaga Bay Bus");
    await user.click(screen.getByText("Kaga Bay Bus"));
    expect(screen.getByTestId("pathname").textContent).toBe("/agencies/2/time");
    expect(screen.getByTestId("search").textContent).toBe("?from=2026-06-01&to=2026-06-07");
  });

  it("switching agencies carries no period the URL does not name", async () => {
    const user = userEvent.setup();
    renderPalette("/agencies/1/time");
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "Kaga Bay Bus");
    await user.click(screen.getByText("Kaga Bay Bus"));
    expect(screen.getByTestId("pathname").textContent).toBe("/agencies/2/time");
    expect(screen.getByTestId("search").textContent).toBe("");
  });

  it("switching agencies on the agencies board stays on the board", async () => {
    const user = userEvent.setup();
    renderPalette("/agencies/1/compare?by=agencies&from=2026-06-01&to=2026-06-07");
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "Kaga Bay Bus");
    await user.click(screen.getByText("Kaga Bay Bus"));
    expect(screen.getByTestId("pathname").textContent).toBe("/agencies/2/compare");
    const search = new URLSearchParams(screen.getByTestId("search").textContent ?? "");
    expect(search.get("by")).toBe("agencies");
    expect(search.get("from")).toBe("2026-06-01");
  });

  it("switching agencies from a route dossier lands on the Routes list with the active range context", async () => {
    const user = userEvent.setup();
    renderPalette("/agencies/1/routes/42?routes=42&from=2026-06-01&to=2026-06-07");
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "Kaga Bay Bus");
    await user.click(screen.getByText("Kaga Bay Bus"));
    expect(screen.getByTestId("pathname").textContent).toBe("/agencies/2/routes");
    const search = new URLSearchParams(screen.getByTestId("search").textContent ?? "");
    expect(search.get("from")).toBe("2026-06-01");
    expect(search.has("routes")).toBe(false);
  });

  it("switching agencies falls back to Pulse, with the active range context, when there is no current tab", async () => {
    const user = userEvent.setup();
    renderPalette("/agencies/1?from=2026-06-01&to=2026-06-07");
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "Kaga Bay Bus");
    await user.click(screen.getByText("Kaga Bay Bus"));
    expect(screen.getByTestId("pathname").textContent).toBe("/agencies/2/pulse");
    expect(screen.getByTestId("search").textContent).toBe("?from=2026-06-01&to=2026-06-07");
  });

  it("records a run item in localStorage and shows it under Recent next time", async () => {
    const user = userEvent.setup();
    renderPalette();
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "Pulse");
    await user.click(screen.getByText("Pulse"));

    const stored = JSON.parse(localStorage.getItem("transit.commandPaletteRecents") ?? "[]");
    expect(stored).toContain("nav:pulse");

    openWithCtrlK();
    expect(screen.getByText("Recent")).toBeInTheDocument();
  });

  it("caps recents at 8 entries, dropping the oldest", async () => {
    const user = userEvent.setup();
    localStorage.setItem(
      "transit.commandPaletteRecents",
      JSON.stringify(["timeband:morning", "timeband:forenoon", "timeband:noon", "timeband:afternoon", "timeband:evening", "timeband:night", "timeband:late_night", "action:theme"]),
    );
    renderPalette();
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "Pulse");
    await user.click(screen.getByText("Pulse"));

    const stored: string[] = JSON.parse(localStorage.getItem("transit.commandPaletteRecents") ?? "[]");
    expect(stored.length).toBe(8);
    expect(stored[0]).toBe("nav:pulse");
    expect(stored).not.toContain("action:theme");
  });

  it("opens and runs a command where site data is blocked", async () => {
    const user = userEvent.setup();
    blockStorage("localStorage");
    blockStorage("sessionStorage");
    renderPalette();
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "Pulse");
    await user.click(screen.getByText("Pulse"));
    expect(screen.getByTestId("pathname").textContent).toBe("/agencies/1/pulse");
  });

  it("does not crash when localStorage throws (private browsing / quota)", async () => {
    const user = userEvent.setup();
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("blocked");
    });
    renderPalette();
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "Pulse");
    await expect(user.click(screen.getByText("Pulse"))).resolves.not.toThrow();
  });

  it("exposes each option's id via aria-activedescendant on the input, tracking arrow-key navigation", () => {
    renderPalette();
    openWithCtrlK();
    const input = screen.getByRole("combobox");
    const options = screen.getAllByRole("option");
    expect(options.length).toBeGreaterThan(1);
    expect(options[0]).toHaveAttribute("id");
    expect(input).toHaveAttribute("aria-activedescendant", options[0].id);

    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(input).toHaveAttribute("aria-activedescendant", options[1].id);
  });

  it("moves the selection without searching the routes again", async () => {
    const user = userEvent.setup();
    renderPalette("/agencies/1/overview", undefined, twelveRoutes);
    openWithCtrlK();
    const input = screen.getByRole("combobox");
    await user.type(input, "線");
    const search = vi.spyOn(paletteRoutes, "routeRows");
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(input).toHaveAttribute("aria-activedescendant", screen.getAllByRole("option")[1].id);
    expect(search).not.toHaveBeenCalled();
  });

  it("marks the input as a list-autocomplete combobox", () => {
    renderPalette();
    openWithCtrlK();
    expect(screen.getByRole("combobox")).toHaveAttribute("aria-autocomplete", "list");
  });

  it("groups options under labelled ARIA groups instead of a plain heading", () => {
    renderPalette();
    openWithCtrlK();
    const groups = screen.getAllByRole("group");
    expect(groups.length).toBeGreaterThan(0);
    for (const group of groups) {
      expect(group).toHaveAttribute("aria-label");
    }
  });

  it("toggles the theme via the action group without navigating", async () => {
    const user = userEvent.setup();
    renderPalette();
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "Toggle theme");
    await user.click(screen.getByText("Toggle theme"));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByTestId("pathname").textContent).toBe("/agencies/1/overview");
  });

  describe("before a name is typed", () => {
    it("lists screens and actions only, and says where the rest appear", () => {
      renderPalette();
      openWithCtrlK();
      const labels = screen.getAllByRole("group").map((g) => g.getAttribute("aria-label"));
      expect(labels).toEqual(["Go to", "Actions"]);
      expect(screen.queryByRole("option", { name: /Port Line/ })).toBeNull();
      expect(screen.queryByRole("option", { name: /Kaga Bay Bus/ })).toBeNull();
      expect(screen.getByText("Agencies, routes, reports and time bands appear once you type a name.")).toBeInTheDocument();
    });

    it("lists the agencies where no agency is open, since there are no screens to go to", () => {
      renderPalette("/");
      openWithCtrlK();
      expect(screen.getByRole("option", { name: /Kaga Bay Bus/ })).toBeInTheDocument();
    });

    it("shows no result count", () => {
      renderPalette();
      openWithCtrlK();
      expect(screen.queryByText(/\d+ results?$/)).toBeNull();
    });
  });

  it("counts the options a typed query finds", async () => {
    const user = userEvent.setup();
    renderPalette();
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "e");
    const count = screen.getAllByRole("option").length;
    expect(count).toBeGreaterThan(1);
    expect(screen.getByText(`${count} results`)).toBeInTheDocument();
  });

  it("names each group once, in a fixed order, however the matches rank", async () => {
    const user = userEvent.setup();
    renderPalette("/agencies/1/overview", undefined, [
      ...routes,
      { route_id: "r9", route_short_name: "9", route_long_name: "Evening Loop", route_code: "9", trip_headsigns: [] },
    ]);
    openWithCtrlK();
    await user.type(screen.getByRole("combobox"), "e");
    const labels = screen.getAllByRole("group").map((g) => g.getAttribute("aria-label") ?? "");
    expect(new Set(labels).size).toBe(labels.length);
    expect(labels).toEqual(GROUP_ORDER.filter((label) => labels.includes(label)));
    expect(labels).toEqual(expect.arrayContaining(["Go to", "Routes", "Reports", "Time bands"]));
  });

  it("names the g chord in the footer", () => {
    renderPalette();
    openWithCtrlK();
    expect(screen.getByText("g then a letter jumps straight to a screen")).toBeInTheDocument();
  });

  describe("when nothing matches", () => {
    it("says what the box searches and offers the stop search", async () => {
      const user = userEvent.setup();
      renderPalette();
      openWithCtrlK();
      await user.type(screen.getByRole("combobox"), "zzzznomatch");
      expect(screen.getByText("0 results")).toBeInTheDocument();
      expect(screen.getByText(/routes by name, destination, start, via point or route code\. Stop names are searched on the Places screen\./)).toBeInTheDocument();
      expect(screen.getByRole("option", { name: "Find a stop" })).toBeInTheDocument();
      const footer = document.querySelector(".cmdp-footer") as HTMLElement;
      expect(within(footer).getByText(/Find a stop/)).toBeInTheDocument();
      expect(within(footer).queryByText(/Select/)).toBeNull();
    });

    it("says only agencies and actions are searched while no agency is open", async () => {
      const user = userEvent.setup();
      renderPalette("/");
      openWithCtrlK();
      await user.type(screen.getByRole("combobox"), "zzzznomatch");
      expect(screen.getByText(/^With no agency open, this box searches agency and action names\. Open an agency/)).toBeInTheDocument();
      expect(screen.queryByText(/routes by name/)).toBeNull();
    });

    it("opens the stop search with the trimmed query on Enter, without recording it", async () => {
      const user = userEvent.setup();
      renderPalette();
      openWithCtrlK();
      const input = screen.getByRole("combobox");
      await user.type(input, "  zzzznomatch ");
      expect(input).toHaveAttribute("aria-activedescendant", screen.getByRole("option", { name: "Find a stop" }).id);
      fireEvent.keyDown(input, { key: "Enter" });
      expect(screen.getByTestId("pathname").textContent).toBe("/places");
      expect(new URLSearchParams(screen.getByTestId("search").textContent ?? "").get("q")).toBe("zzzznomatch");
      expect(localStorage.getItem("transit.commandPaletteRecents")).toBeNull();
    });
  });

  describe("a remembered route row", () => {
    it("replays the variants it was picked with", async () => {
      const user = userEvent.setup();
      localStorage.setItem("transit.commandPaletteRecents", JSON.stringify(["routes:111,222"]));
      renderPalette("/agencies/1/overview", undefined, twelveRoutes);
      openWithCtrlK();
      const recent = screen.getByRole("group", { name: "Recent" });
      await user.click(within(recent).getByRole("option", { name: /^12号線/ }));
      expect(screen.getByTestId("pathname").textContent).toBe("/agencies/1/routes");
      expect(new URLSearchParams(screen.getByTestId("search").textContent ?? "").get("routes")).toBe("111,222");
    });

    it("keeps the variants still in the feed when one has left it", async () => {
      const user = userEvent.setup();
      localStorage.setItem("transit.commandPaletteRecents", JSON.stringify(["routes:111,999"]));
      renderPalette("/agencies/1/overview", undefined, twelveRoutes);
      openWithCtrlK();
      const recent = screen.getByRole("group", { name: "Recent" });
      await user.click(within(recent).getByRole("option", { name: /^12号線/ }));
      expect(screen.getByTestId("pathname").textContent).toBe("/agencies/1/routes/111");
    });

    it("shows once when two remembered ids resolve to the same variants", () => {
      localStorage.setItem("transit.commandPaletteRecents", JSON.stringify(["routes:111,999", "route:111"]));
      renderPalette("/agencies/1/overview", undefined, twelveRoutes);
      openWithCtrlK();
      const recent = screen.getByRole("group", { name: "Recent" });
      expect(within(recent).getAllByRole("option", { name: /^12号線/ })).toHaveLength(1);
    });

    it("is dropped when none of its variants are in the feed", () => {
      localStorage.setItem("transit.commandPaletteRecents", JSON.stringify(["routes:998,999"]));
      renderPalette("/agencies/1/overview", undefined, twelveRoutes);
      openWithCtrlK();
      expect(screen.queryByRole("group", { name: "Recent" })).toBeNull();
    });
  });
});
