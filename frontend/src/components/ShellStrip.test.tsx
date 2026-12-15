import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { renderWithProviders } from "../test/renderWithProviders";
import * as hooks from "../api/hooks";
import type { Agency, RouteSummaryResponse } from "../api/types";
import { formatDateTime } from "../utils/format";
import { COMMAND_PALETTE_OPEN_EVENT } from "./commandPaletteEvents";
import { ShellStrip } from "./ShellStrip";

function agency(agency_id: number, latest_data_date: string | null): Agency {
  return { agency_id, agency_name: `Agency ${agency_id}`, feed_url: "", static_url: null, latest_data_date, capability_tier: "full" };
}

function summary(latest_captured_at: string | null): RouteSummaryResponse {
  return { latest_captured_at, date: null, routes: [], raw_samples: 436691, clamp_count: 0 };
}

function mountStrip(path = "/agencies/9/pulse", onSlot: (el: HTMLElement | null) => void = () => {}) {
  return renderWithProviders(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/agencies/:agencyId/*" element={<ShellStrip onSlot={onSlot} />} />
      </Routes>
    </MemoryRouter>,
  );
}

function renderStrip(path = "/agencies/9/pulse", latestCapturedAt: string | null = "2026-09-30T11:41:00Z") {
  vi.spyOn(hooks, "useAgencies").mockReturnValue({
    data: [agency(1, "2026-08-01"), agency(3, null), agency(9, "2026-09-29")],
    isLoading: false,
    isPending: false,
  } as never);
  vi.spyOn(hooks, "useTodayRouteSummary").mockReturnValue({ data: summary(latestCapturedAt) } as never);
  return mountStrip(path);
}

function onPhone() {
  vi.spyOn(window, "matchMedia").mockImplementation(
    (query: string) =>
      ({
        matches: query === "(max-width: 640px)",
        media: query,
        addEventListener: () => {},
        removeEventListener: () => {},
      }) as unknown as MediaQueryList,
  );
}

const SEARCH = "Search routes, reports and screens";

describe("ShellStrip", () => {
  afterEach(() => vi.restoreAllMocks());

  it("reads the agency, then the data's freshness, then the scope slot", () => {
    const { container } = renderStrip();
    const strip = container.querySelector(".shell-strip")!;
    const parts = [...strip.children].map((el) => el.className);
    expect(parts).toEqual([
      expect.stringContaining("shell-strip__agency"),
      "data-freshness",
      "shell-strip__slot",
    ]);
    expect(screen.getByRole("button", { name: /Agency 9/ })).toBeInTheDocument();
  });

  it("keeps the agency picker out of print, where it cannot be used", () => {
    const { container } = renderStrip();
    expect(container.querySelector(".shell-strip__agency")).toHaveClass("print-hide");
  });

  it("opens the agency menu with a width of its own, not the trigger's", async () => {
    renderStrip();
    await userEvent.click(screen.getByRole("button", { name: /Agency 9/ }));
    expect(screen.getByRole("listbox").parentElement).toHaveClass("shell-strip__agency-menu");
  });

  it("hands the slot element to the shell, for the scope bar to portal into", () => {
    const onSlot = vi.fn();
    vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: [agency(9, null)], isLoading: false, isPending: false } as never);
    vi.spyOn(hooks, "useTodayRouteSummary").mockReturnValue({ data: summary(null) } as never);
    const { container } = mountStrip("/agencies/9/pulse", onSlot);
    expect(onSlot).toHaveBeenCalledWith(container.querySelector(".shell-strip__slot"));
  });

  it("leaves search to the rail on a wide screen", () => {
    renderStrip();
    expect(screen.queryByRole("button", { name: SEARCH })).toBeNull();
  });

  describe("on a phone, which has no rail", () => {
    beforeEach(onPhone);

    it("starts with a search button that opens the command palette", async () => {
      const onOpen = vi.fn();
      window.addEventListener(COMMAND_PALETTE_OPEN_EVENT, onOpen);
      const { container } = renderStrip();
      const search = screen.getByRole("button", { name: SEARCH });
      expect(container.querySelector(".shell-strip")!.firstElementChild).toBe(search);
      expect(search).toHaveClass("print-hide");
      await userEvent.click(search);
      expect(onOpen).toHaveBeenCalledTimes(1);
      window.removeEventListener(COMMAND_PALETTE_OPEN_EVENT, onOpen);
    });

    it("leaves the agency picker to the More sheet", () => {
      const { container } = renderStrip();
      expect(container.querySelector(".shell-strip__agency")).toBeNull();
      expect(container.querySelector(".shell-strip__slot")).not.toBeNull();
    });
  });

  describe("data freshness", () => {
    beforeEach(() => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(new Date("2026-09-30T12:00:00Z")); // 21:00 JST
    });
    afterEach(() => vi.useRealTimers());

    it("says in one place how far the analysis runs and when the feed last reported", () => {
      renderStrip();
      const time = formatDateTime("2026-09-30T11:41:00Z", { timeStyle: "short", timeZone: "Asia/Tokyo" });
      expect(screen.getByRole("button", { name: `Analyzed through Tue, Sep 29 · live ${time} JST` })).toBeInTheDocument();
    });

    it("gives the age of the last reading when it did not arrive today", () => {
      renderStrip("/agencies/9/pulse", "2026-09-28T11:41:00Z");
      expect(screen.getByRole("button", { name: "Analyzed through Tue, Sep 29 · last reading 2 days ago" })).toBeInTheDocument();
    });

    it("shows the chip for an agency with readings but no analyzed day", () => {
      renderStrip("/agencies/3/pulse", "2026-09-28T11:41:00Z");
      expect(screen.getByRole("button", { name: "last reading 2 days ago" })).toBeInTheDocument();
    });

    it("leaves the live part to the Live screen, which states it in its own panel", () => {
      renderStrip("/agencies/9/live", "2026-09-28T11:41:00Z");
      const chip = screen.getByRole("button", { name: "Analyzed through Tue, Sep 29" });
      expect(chip.querySelector(".data-freshness__dot")).toBeNull();
    });

    it("leaves the live part out before any reading has arrived", () => {
      renderStrip("/agencies/9/pulse", null);
      expect(screen.getByRole("button", { name: "Analyzed through Tue, Sep 29" })).toBeInTheDocument();
    });

    it("spells it out in plain words on request, and closes on Escape", async () => {
      renderStrip();
      const chip = screen.getByRole("button", { name: /Analyzed through/ });
      await userEvent.click(chip);
      const panel = screen.getByRole("region", { name: "How fresh the data is" });
      expect(panel).toHaveTextContent("Service days through Tue, Sep 29, 2026");
      expect(panel).toHaveTextContent("436,691");
      expect(panel).toHaveTextContent("Days without observations are left out, not counted as on time.");
      await userEvent.keyboard("{Escape}");
      expect(screen.queryByRole("region", { name: "How fresh the data is" })).toBeNull();
      expect(chip).toHaveFocus();
    });

    it("says the live reading is unknown, not missing, when the status could not be fetched", async () => {
      renderStrip();
      vi.spyOn(hooks, "useTodayRouteSummary").mockReturnValue({ data: undefined, error: new Error("503") } as never);
      await userEvent.click(screen.getByRole("button", { name: /Analyzed through/ }));
      const panel = screen.getByRole("region", { name: "How fresh the data is" });
      expect(panel).not.toHaveTextContent("No readings received yet");
    });

    it("closes when the reader clicks elsewhere, leaving focus where the click put it", async () => {
      renderStrip();
      const chip = screen.getByRole("button", { name: /Analyzed through/ });
      await userEvent.click(chip);
      await userEvent.click(document.body);
      expect(screen.queryByRole("region", { name: "How fresh the data is" })).toBeNull();
      expect(chip).not.toHaveFocus();
    });

    it("closes from its own chip as a toggle", async () => {
      renderStrip();
      const chip = screen.getByRole("button", { name: /Analyzed through/ });
      await userEvent.click(chip);
      await userEvent.click(chip);
      expect(screen.queryByRole("region", { name: "How fresh the data is" })).toBeNull();
      expect(chip).toHaveAttribute("aria-expanded", "false");
    });

    it("states nothing about freshness while the agency has no data yet", () => {
      vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: [agency(9, null)], isLoading: false, isPending: false } as never);
      vi.spyOn(hooks, "useTodayRouteSummary").mockReturnValue({ data: summary(null) } as never);
      const { container } = mountStrip();
      expect(container.querySelector(".data-freshness")).toBeNull();
    });

    it("waits for the agency list, so the chip does not first show its live reading alone", () => {
      vi.spyOn(hooks, "useAgencies").mockReturnValue({ data: undefined, isLoading: true, isPending: true } as never);
      vi.spyOn(hooks, "useTodayRouteSummary").mockReturnValue({ data: summary("2026-09-28T11:41:00Z") } as never);
      const { container } = mountStrip();
      expect(container.querySelector(".data-freshness")).toBeNull();
    });

    it("still shows the live reading when the agency list could not be fetched", () => {
      vi.spyOn(hooks, "useAgencies").mockReturnValue({
        data: undefined,
        isLoading: false,
        isPending: false,
        error: new Error("503"),
      } as never);
      vi.spyOn(hooks, "useTodayRouteSummary").mockReturnValue({ data: summary("2026-09-28T11:41:00Z") } as never);
      mountStrip();
      expect(screen.getByRole("button", { name: "last reading 2 days ago" })).toBeInTheDocument();
    });
  });
});
