import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen } from "@testing-library/react";
import i18n from "../i18n";
import { renderWithProviders } from "../test/renderWithProviders";
import { COMMAND_PALETTE_OPEN_EVENT } from "./commandPaletteEvents";
import { RailSearch } from "./RailSearch";

const PLACEHOLDER = "Search routes, reports and screens";

describe("RailSearch", () => {
  afterEach(() => vi.restoreAllMocks());

  it("opens the command palette from the expanded rail's pill", () => {
    const opened = vi.fn();
    window.addEventListener(COMMAND_PALETTE_OPEN_EVENT, opened);
    renderWithProviders(<RailSearch collapsed={false} />);
    const pill = screen.getByRole("button", { name: PLACEHOLDER });
    expect(pill).toHaveTextContent(/^Search/);
    expect(pill).toHaveAttribute("aria-keyshortcuts", "Meta+K Control+K");
    fireEvent.click(pill);
    window.removeEventListener(COMMAND_PALETTE_OPEN_EVENT, opened);
    expect(opened).toHaveBeenCalledTimes(1);
  });

  it.each(["en", "ja"])("keeps the pill's short label inside its accessible name in %s", (lng) => {
    const t = i18n.getFixedT(lng);
    expect(t("topbar.ask_placeholder")).toContain(t("nav.search"));
  });

  it("shows the shortcut as its own key group", () => {
    renderWithProviders(<RailSearch collapsed={false} />);
    expect(screen.getByText("K").parentElement?.classList.contains("rail-search__kbd-group")).toBe(true);
  });

  it.each([
    ["MacIntel", "⌘"],
    ["Win32", "Ctrl"],
  ])("names the modifier for the platform %s as %s", (platform, label) => {
    vi.spyOn(navigator, "platform", "get").mockReturnValue(platform);
    renderWithProviders(<RailSearch collapsed={false} />);
    expect(screen.getByText(label)).toBeTruthy();
  });

  it("leaves the shortcut off on a touch screen", () => {
    vi.spyOn(window, "matchMedia").mockImplementation(
      (query: string) =>
        ({
          matches: query === "(pointer: coarse)",
          media: query,
          onchange: null,
          addListener: () => {},
          removeListener: () => {},
          addEventListener: () => {},
          removeEventListener: () => {},
          dispatchEvent: () => false,
        }) as unknown as MediaQueryList,
    );
    renderWithProviders(<RailSearch collapsed={false} />);
    expect(screen.queryByText("K")).toBeNull();
  });

  it("shrinks to an icon in the collapsed rail, named and tipped by the placeholder", async () => {
    const opened = vi.fn();
    window.addEventListener(COMMAND_PALETTE_OPEN_EVENT, opened);
    renderWithProviders(<RailSearch collapsed />);
    const icon = screen.getByRole("button", { name: PLACEHOLDER });
    expect(icon).not.toHaveTextContent(PLACEHOLDER);
    expect(icon).toHaveAttribute("aria-keyshortcuts", "Meta+K Control+K");
    fireEvent.focus(icon);
    expect((await screen.findByRole("tooltip")).textContent).toBe(PLACEHOLDER);
    fireEvent.click(icon);
    window.removeEventListener(COMMAND_PALETTE_OPEN_EVENT, opened);
    expect(opened).toHaveBeenCalledTimes(1);
  });
});
