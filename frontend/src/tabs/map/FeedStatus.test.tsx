import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "../../test/renderWithProviders";
import { FeedStatus } from "./FeedStatus";

const CLOCK = Date.parse("2026-09-29T03:00:00Z");
const TWO_DAYS_AGO = "2026-09-27T03:00:00Z";
const HOURS = { first_departure_at: "2026-09-28T20:30:00Z", last_arrival_at: "2026-09-29T14:10:00Z" };

function renderStatus(props: Partial<Parameters<typeof FeedStatus>[0]> = {}) {
  const onRefresh = vi.fn();
  const view = renderWithProviders(
    <FeedStatus
      latestReport={TWO_DAYS_AGO}
      clock={CLOCK}
      quiet="stale"
      hours={HOURS}
      refreshing={false}
      refreshDisabled={false}
      refreshMessage={null}
      onRefresh={onRefresh}
      {...props}
    />,
  );
  return { ...view, onRefresh };
}

describe("FeedStatus while nothing is reporting", () => {
  it("heads the panel with when the feed last reported and how long it has been quiet", () => {
    renderStatus();
    const heading = screen.getByRole("heading", { level: 2 });
    expect(heading.textContent).toMatch(/^No new reports since .+ \(2 days\)$/);
    expect(screen.getByRole("region", { name: heading.textContent! })).toBeTruthy();
  });

  it("gives one line of likely causes under the heading", () => {
    renderStatus();
    expect(screen.getByText("Either the operator's feed has stopped or our collection is behind.")).toBeTruthy();
  });

  it("does not repeat the quiet spell in a receipt line once the heading has stated it", () => {
    const { container } = renderStatus();
    expect(container.querySelector(".feed-status__line")).toBeNull();
    expect(screen.queryByText(/No reports for/)).toBeNull();
  });

  it("states today's timetable and what the panel shows once trips report", () => {
    renderStatus();
    expect(screen.getByText(/^Today's timetable: first departure .+ JST, last arrival .+ JST$/)).toBeTruthy();
    expect(screen.getByText("Once trips report, this panel lists the late trips, the on-time share and each trip's progress.")).toBeTruthy();
  });

  it("leaves the timetable out when there are no hours for today", () => {
    renderStatus({ hours: null });
    expect(screen.queryByText(/Today's timetable/)).toBeNull();
  });

  it("offers refreshing as its one primary action, named by its visible text", async () => {
    const { onRefresh } = renderStatus();
    const refresh = screen.getByRole("button", { name: "Refresh now" });
    expect(refresh.classList.contains("btn--primary")).toBe(true);
    expect(refresh.getAttribute("aria-label")).toBeNull();
    await userEvent.click(refresh);
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });

  it("offers the last reported positions as a quieter second action, only when there are some", async () => {
    const onShowLastReported = vi.fn();
    renderStatus({ onShowLastReported });
    const show = screen.getByRole("button", { name: "Show last reported positions" });
    expect(show.classList.contains("btn--ghost")).toBe(true);
    await userEvent.click(show);
    expect(onShowLastReported).toHaveBeenCalledTimes(1);
  });

  it("offers no last reported positions when there are none to show", () => {
    renderStatus();
    expect(screen.queryByRole("button", { name: "Show last reported positions" })).toBeNull();
  });

  it("before any report has arrived says so once, with no receipt line", () => {
    const { container } = renderStatus({ latestReport: null, quiet: "none" });
    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe("No live reports received yet");
    expect(container.querySelector(".feed-status__line")).toBeNull();
    expect(screen.queryByText("No update received")).toBeNull();
  });

  it("after the day's last arrival names it in the heading, not again in a timetable line", () => {
    const { container } = renderStatus({ latestReport: "2026-09-28T13:55:00Z", clock: Date.parse("2026-09-28T15:00:00Z"), quiet: "ended", hours: { first_departure_at: "2026-09-27T20:30:00Z", last_arrival_at: "2026-09-28T14:10:00Z" } });
    expect(screen.getByRole("heading", { level: 2 }).textContent).toMatch(/^Today's service has ended \(last trip arrived .+ JST\)$/);
    expect(screen.queryByText(/Today's timetable/)).toBeNull();
    const line = container.querySelector(".feed-status__line");
    expect(line?.classList.contains("feed-status__line--stale")).toBe(true);
    expect(line?.textContent).toMatch(/^No reports for 1 h · last report .+ JST$/);
  });

  it("before the day's first departure names it in the heading, not again in a timetable line", () => {
    renderStatus({ latestReport: "2026-09-28T14:00:00Z", clock: Date.parse("2026-09-28T19:30:00Z"), quiet: "before_first", hours: HOURS });
    expect(screen.getByRole("heading", { level: 2 }).textContent).toMatch(/^The first trip leaves at .+ JST$/);
    expect(screen.queryByText(/Today's timetable/)).toBeNull();
  });

  it("on a current feed with nothing on the routes shown keeps the receipt line, judged fresh", () => {
    const { container } = renderStatus({ latestReport: "2026-09-29T02:59:30Z", quiet: "quiet" });
    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe("No vehicles are reporting right now");
    const line = container.querySelector(".feed-status__line");
    expect(line?.classList.contains("feed-status__line--normal")).toBe(true);
    expect(line?.textContent).toBe("Last updated just now");
  });
});

describe("FeedStatus while trips are reporting", () => {
  it("is a receipt line with no heading of its own", () => {
    const { container } = renderStatus({ latestReport: "2026-09-29T02:59:30Z", quiet: null });
    expect(screen.queryByRole("heading")).toBeNull();
    expect(container.querySelector(".feed-status__line--normal")?.textContent).toBe("Last updated just now");
  });

  it("marks a report a few minutes old as delayed, not stale", () => {
    const { container } = renderStatus({ latestReport: "2026-09-29T02:55:00Z", quiet: null });
    expect(container.querySelector(".feed-status__line--delayed")?.textContent).toBe("Last updated 5 minutes ago");
  });

  it("judges a report from ahead of the clock as unknown rather than fresh", () => {
    const { container } = renderStatus({ latestReport: "2026-09-29T03:05:00Z", quiet: null });
    expect(container.querySelector(".feed-status__line--unknown")).not.toBeNull();
  });

  it("says no update has arrived while there is no report time to read", () => {
    const { container } = renderStatus({ latestReport: null, quiet: null });
    expect(container.querySelector(".feed-status__line--unknown")?.textContent).toBe("No update received");
  });

  it("keeps the timetable but drops the note about what appears once trips report", () => {
    renderStatus({ latestReport: "2026-09-29T02:59:30Z", quiet: null });
    expect(screen.getByText(/^Today's timetable:/)).toBeTruthy();
    expect(screen.queryByText(/Once trips report/)).toBeNull();
  });

  it("makes refreshing a secondary action beside the trips it would update", () => {
    renderStatus({ latestReport: "2026-09-29T02:59:30Z", quiet: null });
    expect(screen.getByRole("button", { name: "Refresh now" }).classList.contains("btn--secondary")).toBe(true);
  });
});

describe("FeedStatus refresh", () => {
  it("keeps its name while it works and says it is busy", () => {
    renderStatus({ refreshing: true, refreshDisabled: true });
    const refresh = screen.getByRole("button", { name: "Refresh now" });
    expect(refresh.getAttribute("aria-busy")).toBe("true");
    expect((refresh as HTMLButtonElement).disabled).toBe(true);
  });

  it("announces the outcome in a polite live region that is there before any outcome", () => {
    const { container, rerender } = renderStatus();
    const region = container.querySelector("[aria-live='polite']");
    expect(region?.textContent).toBe("");
    rerender(
      <FeedStatus latestReport={TWO_DAYS_AGO} clock={CLOCK} quiet="stale" hours={HOURS} refreshing={false} refreshDisabled={false} refreshMessage="Fetched the latest reading." onRefresh={vi.fn()} />,
    );
    expect(within(container).getByText("Fetched the latest reading.").getAttribute("aria-live")).toBe("polite");
  });

  it.each([
    ["the first trips arrive", "stale", null],
    ["the feed falls quiet", null, "stale"],
  ] as const)("keeps the same live region when a refresh means %s, so its outcome is still announced", (_, before, after) => {
    const props = { latestReport: TWO_DAYS_AGO, clock: CLOCK, hours: HOURS, refreshing: false, refreshDisabled: false, onRefresh: vi.fn() };
    const { container, rerender } = renderWithProviders(<FeedStatus {...props} quiet={before} refreshMessage={null} />);
    const region = container.querySelector("[aria-live='polite']");
    rerender(<FeedStatus {...props} quiet={after} refreshMessage="Fetched the latest reading." />);
    expect(container.querySelector("[aria-live='polite']")).toBe(region);
    expect(region?.textContent).toBe("Fetched the latest reading.");
  });
});
