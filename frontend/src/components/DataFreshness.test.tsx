import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../test/renderWithProviders";
import { DataFreshness } from "./DataFreshness";
import * as client from "../api/client";
import * as hooks from "../api/hooks";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("DataFreshness", () => {
  it("states the latest reading in JST in its panel, the zone the chip names", async () => {
    vi.spyOn(hooks, "useTodayRouteSummary").mockReturnValue({
      data: { latest_captured_at: "2026-09-29T00:59:00Z", date: "2026-09-29", routes: [], raw_samples: 10, clamp_count: 0 },
    } as never);
    renderWithProviders(<DataFreshness agencyId={1} through="2026-09-28" />);
    await userEvent.click(screen.getByRole("button"));
    const panel = screen.getByRole("region", { name: "How fresh the data is" });
    expect(panel.textContent?.replace(/\s/g, " ")).toContain("Sep 29, 2026, 9:59 AM JST");
  });

  it("says the figures already leave out what was set aside, whenever anything was, however little", async () => {
    vi.spyOn(hooks, "useTodayRouteSummary").mockReturnValue({
      data: { latest_captured_at: "2026-10-23T14:59:00Z", date: "2026-10-23", routes: [], raw_samples: 19_345_155, clamp_count: 112 },
    } as never);
    renderWithProviders(<DataFreshness agencyId={8} through="2026-10-23" />);
    await userEvent.click(screen.getByRole("button"));
    const panel = screen.getByRole("region", { name: "How fresh the data is" });
    expect(panel).toHaveTextContent("Set aside as implausible112");
    expect(panel).toHaveTextContent("The figures shown already exclude them.");
  });

  it("says nothing about exclusions when nothing was set aside", async () => {
    vi.spyOn(hooks, "useTodayRouteSummary").mockReturnValue({
      data: { latest_captured_at: "2026-10-23T14:59:00Z", date: "2026-10-23", routes: [], raw_samples: 397_693, clamp_count: 0 },
    } as never);
    renderWithProviders(<DataFreshness agencyId={1} through="2026-10-23" />);
    await userEvent.click(screen.getByRole("button"));
    const panel = screen.getByRole("region", { name: "How fresh the data is" });
    expect(panel).not.toHaveTextContent("already exclude");
  });
});

const NOW = new Date("2026-09-30T12:00:00Z");

function hoursBeforeNow(hours: number): string {
  return new Date(NOW.getTime() - hours * 60 * 60 * 1000).toISOString();
}

function mockReading(latest_captured_at: string | null) {
  vi.spyOn(hooks, "useTodayRouteSummary").mockReturnValue({
    data: { latest_captured_at, date: null, routes: [], raw_samples: 10, clamp_count: 0 },
  } as never);
}

describe("DataFreshness, on the age of the newest reading", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
  });
  afterEach(() => vi.useRealTimers());

  it("gives the age of a reading that did not arrive today", () => {
    mockReading(hoursBeforeNow(48));
    renderWithProviders(<DataFreshness agencyId={1} through="2026-09-28" />);
    expect(screen.getByRole("button", { name: "Analyzed through Mon, Sep 28 · last reading 2 days ago" })).toBeInTheDocument();
  });

  it("marks the chip and says so in its panel once the newest reading is a day old", async () => {
    mockReading(hoursBeforeNow(24));
    renderWithProviders(<DataFreshness agencyId={1} through="2026-09-28" />);
    const chip = screen.getByRole("button");
    expect(chip.querySelector(".data-freshness__dot")).toHaveAttribute("aria-hidden", "true");
    await userEvent.click(chip);
    const panel = screen.getByRole("region", { name: "How fresh the data is" });
    expect(panel).toHaveTextContent("No new data has arrived; the last reading came 1 day ago.");
  });

  it("leaves a reading under a day old unmarked, even when it came yesterday", async () => {
    mockReading(hoursBeforeNow(23));
    renderWithProviders(<DataFreshness agencyId={1} through="2026-09-28" />);
    const chip = screen.getByRole("button", { name: /last reading 23 hours ago/ });
    expect(chip.querySelector(".data-freshness__dot")).toBeNull();
    await userEvent.click(chip);
    expect(screen.getByRole("region", { name: "How fresh the data is" })).not.toHaveTextContent("No new data");
  });

  it("does not call the data old when its status could not be fetched", () => {
    vi.spyOn(hooks, "useTodayRouteSummary").mockReturnValue({ data: undefined, error: new Error("503") } as never);
    renderWithProviders(<DataFreshness agencyId={1} through="2026-09-28" />);
    expect(screen.getByRole("button").querySelector(".data-freshness__dot")).toBeNull();
  });

  it("still tells the age of an agency's readings before any day has been analyzed", async () => {
    mockReading(hoursBeforeNow(48));
    renderWithProviders(<DataFreshness agencyId={1} through={null} />);
    const chip = screen.getByRole("button", { name: "last reading 2 days ago" });
    expect(chip.querySelector(".data-freshness__dot")).not.toBeNull();
    await userEvent.click(chip);
    expect(screen.getByRole("region", { name: "How fresh the data is" })).toHaveTextContent("Reports and charts—");
  });

  it("states nothing while the agency has neither an analyzed day nor a reading", () => {
    mockReading(null);
    const { container } = renderWithProviders(<DataFreshness agencyId={1} through={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  describe("on a screen that states the live reading itself", () => {
    it("names only the analyzed day, unmarked, however old the reading", () => {
      mockReading(hoursBeforeNow(48));
      renderWithProviders(<DataFreshness agencyId={1} through="2026-09-28" live={false} />);
      const chip = screen.getByRole("button", { name: "Analyzed through Mon, Sep 28" });
      expect(chip.querySelector(".data-freshness__dot")).toBeNull();
    });

    it("still gives the live reading in full in its panel", async () => {
      mockReading(hoursBeforeNow(48));
      renderWithProviders(<DataFreshness agencyId={1} through="2026-09-28" live={false} />);
      await userEvent.click(screen.getByRole("button"));
      const panel = screen.getByRole("region", { name: "How fresh the data is" });
      expect(panel).toHaveTextContent("No new data has arrived; the last reading came 2 days ago.");
    });

    it("states nothing before any day has been analyzed", () => {
      mockReading(hoursBeforeNow(48));
      const { container } = renderWithProviders(<DataFreshness agencyId={1} through={null} live={false} />);
      expect(container).toBeEmptyDOMElement();
    });
  });

  it("is hidden from the user manual's screenshots, which show whatever state their capture data is in", () => {
    mockReading(hoursBeforeNow(48));
    renderWithProviders(<DataFreshness agencyId={1} through="2026-09-28" />);
    const dot = screen.getByRole("button").querySelector("span[aria-hidden='true']");
    const script = readFileSync(resolve(__dirname, "../../../scripts/capture_user_manual_screenshots.py"), "utf-8");
    expect(script).toContain(`.${dot?.className}`);
  });
});

describe("DataFreshness on a page left open", () => {
  afterEach(() => vi.useRealTimers());

  it("marks the chip once the reading's age crosses a day, without a reload", () => {
    vi.useFakeTimers();
    vi.setSystemTime(NOW);
    mockReading(hoursBeforeNow(23.5));
    renderWithProviders(<DataFreshness agencyId={1} through="2026-09-28" />);
    expect(screen.getByRole("button").querySelector(".data-freshness__dot")).toBeNull();
    act(() => {
      vi.advanceTimersByTime(60 * 60 * 1000);
    });
    expect(screen.getByRole("button").querySelector(".data-freshness__dot")).not.toBeNull();
  });

  it("asks for the newest reading again every five minutes, so a feed that keeps arriving is not aged from the page's load", async () => {
    vi.useFakeTimers();
    const get = vi.spyOn(client, "apiGet").mockResolvedValue({
      latest_captured_at: new Date().toISOString(),
      date: null,
      routes: [],
      raw_samples: 1,
      clamp_count: 0,
    } as never);
    renderWithProviders(<DataFreshness agencyId={1} through="2026-09-28" />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(get).toHaveBeenCalledTimes(1);
    await act(() => vi.advanceTimersByTimeAsync(5 * 60 * 1000));
    expect(get).toHaveBeenCalledTimes(2);
  });

  it("gives a reading from today its time of day alone, in the minute after midnight its clock has not reached yet", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-09-30T14:59:30Z"));
    mockReading("2026-09-30T14:59:00Z");
    const { rerender } = renderWithProviders(<DataFreshness agencyId={1} through={null} />);
    vi.setSystemTime(new Date("2026-09-30T15:00:10Z"));
    mockReading("2026-09-30T14:59:20Z");
    rerender(<DataFreshness agencyId={1} through={null} />);
    expect(screen.getByRole("button")).toHaveTextContent(/^live 11:59 PM JST$/);
  });
});
