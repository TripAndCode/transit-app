import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { I18nextProvider } from "react-i18next";
import { QueryClientProvider, QueryClient } from "@tanstack/react-query";
import i18n from "../i18n";
import * as client from "../api/client";
import { writeLastAgency, clearLastAgency } from "../api/lastAgency";
import type { Agency } from "../api/types";
import METHODOLOGY from "../components/methodology.json";
import { formatDate } from "../utils/format";
import { LandingPage } from "./LandingPage";

void i18n.changeLanguage("en");

const mockUseSession = vi.fn<() => { data: unknown; isLoading: boolean }>(() => ({ data: null, isLoading: false }));
vi.mock("../api/auth", () => ({ useSession: () => mockUseSession() }));

function agency(agency_id: number, feed_url: string, latest_data_date: string | null): Agency {
  return { agency_id, agency_name: `Agency ${agency_id}`, feed_url, static_url: null, latest_data_date, capability_tier: "full" };
}

const AGENCIES: Agency[] = [
  agency(1, "https://aomoricitybus.com/gtfs-rt", "2026-12-15"),
  agency(2, "https://ajt-mobusta-gtfs.mcapps.jp/rt", "2026-12-15"),
  agency(3, "https://ajt-mobusta-gtfs.mcapps.jp/rt2", "2026-12-10"),
  agency(4, "https://ajt-mobusta-gtfs.mcapps.jp/rt3", null),
  agency(5, "https://aomoricitybus.com/gtfs-rt2", "2026-12-14"),
];

const UNMAPPED = agency(6, "https://example.org/rt", "2026-12-15");

type Api = { agencies?: Agency[] | Error; config?: Record<string, unknown> };

function stubApi({ agencies = AGENCIES, config = { method_version: "2026.12" } }: Api = {}) {
  vi.spyOn(client, "apiGet").mockImplementation(async (path: string) => {
    if (path === "/api/agencies") {
      if (agencies instanceof Error) throw agencies;
      return agencies;
    }
    if (path === "/api/config") return config;
    throw new Error(`unexpected request ${path}`);
  });
}

function renderLanding() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  const view = render(
    <QueryClientProvider client={queryClient}>
      <I18nextProvider i18n={i18n}>
        <MemoryRouter initialEntries={["/welcome"]}>
          <Routes>
            <Route path="/welcome" element={<LandingPage />} />
          </Routes>
        </MemoryRouter>
      </I18nextProvider>
    </QueryClientProvider>,
  );
  /** Waits until the query under `key` has finished, whichever way. */
  const settled = (key: string) =>
    waitFor(() => expect(queryClient.getQueryState([key])?.status).toMatch(/^(success|error)$/));
  return { ...view, settled };
}

/** The value a fact list pairs with the term `label`. */
function fact(label: string): string | null | undefined {
  return screen.getByText(label).closest("dt")?.nextElementSibling?.textContent;
}

function region(name: string): HTMLElement {
  return screen.getByRole("region", { name });
}

describe("LandingPage", () => {
  beforeEach(() => {
    mockUseSession.mockReturnValue({ data: null, isLoading: false });
    clearLastAgency();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    clearLastAgency();
  });

  it("carries the public bar, so a first-time reader can choose an agency from here", () => {
    stubApi();
    renderLanding();
    expect(screen.getByRole("banner")).toContainElement(screen.getByRole("link", { name: "Choose an agency" }));
    expect(within(screen.getByRole("navigation", { name: "Main" })).getByRole("link", { name: "About this app" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("is titled by what it is, with the question the app answers beneath", () => {
    stubApi();
    renderLanding();
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(screen.getByRole("heading", { level: 1, name: "About this app" })).toBeInTheDocument();
    expect(screen.getByText("Did that bus run to the timetable?")).toBeInTheDocument();
  });

  it("names itself in the tab, and follows a language switch there and in <html lang>", async () => {
    stubApi();
    renderLanding();
    expect(document.title).toBe("About this app · Delay Dashboard");
    try {
      await userEvent.click(screen.getByRole("button", { name: "日本語" }));
      await waitFor(() => expect(document.documentElement.lang).toBe("ja"));
      expect(document.title).toBe("このアプリについて · 遅延ダッシュボード");
    } finally {
      await i18n.changeLanguage("en");
    }
  });

  describe("the facts, read from the agency list rather than a sample", () => {
    it("counts the registered agencies with their prefectures, and those still updating as the agency picker judges it", async () => {
      stubApi();
      renderLanding();
      await screen.findByText("Registered agencies");
      expect(fact("Registered agencies")).toBe("5 (Aomori, Hiroshima)");
      expect(fact(`Agencies still updating (latest ${formatDate("2026-12-15")})`)).toBe("3");
    });

    it("says how many agencies the newest day leaves out, and on which day the list was read", async () => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(new Date("2026-12-16T03:00:00Z"));
      stubApi();
      renderLanding();
      expect(await screen.findByText(`Figures from the agency list as of ${formatDate("2026-12-16")}.`)).toBeInTheDocument();
      expect(screen.getByText("1 more agency has stopped updating.")).toBeInTheDocument();
      expect(screen.getByText("The remaining 1 agency has no observation day in this list.")).toBeInTheDocument();
    });

    it("leaves out a sentence about agencies that do not exist", async () => {
      stubApi({ agencies: [AGENCIES[0], AGENCIES[1]] });
      renderLanding();
      await screen.findByText("Registered agencies");
      expect(fact("Registered agencies")).toBe("2 (Aomori, Hiroshima)");
      expect(screen.queryByText(/stopped updating/)).toBeNull();
      expect(screen.queryByText(/no observation day/)).toBeNull();
    });

    it("gives the bare count when any agency's prefecture is unknown, so the list never reads as complete", async () => {
      stubApi({ agencies: [AGENCIES[0], UNMAPPED] });
      renderLanding();
      await screen.findByText("Registered agencies");
      expect(fact("Registered agencies")).toBe("2");
    });

    it("shows no figure at all when the list cannot be read, but still the on-time definition", async () => {
      stubApi({ agencies: new Error("boom") });
      const { settled } = renderLanding();
      await settled("agencies");
      expect(screen.queryByText("Registered agencies")).toBeNull();
      expect(screen.queryByText(/as of/)).toBeNull();
      expect(fact("On time (industry standard)")).toBe("Up to 5 min late, up to 1 min early");
      expect(screen.getByText("Any operator in Japan that publishes GTFS-RT can be added.")).toBeInTheDocument();
    });

    it("defines on-time by the app's default window, never a 90 second threshold", () => {
      stubApi();
      const { container } = renderLanding();
      expect(fact("On time (industry standard)")).toBe("Up to 5 min late, up to 1 min early");
      expect(container.textContent).not.toMatch(/90\s*(s|sec)/i);
    });
  });

  it("offers one way into the dashboard, worded for the visitor's session", () => {
    stubApi();
    const { unmount } = renderLanding();
    const guest = screen.getAllByRole("link", { name: "View the dashboard (no sign-in needed)" });
    expect(guest).toHaveLength(1);
    expect(guest[0]).toHaveAttribute("href", "/");
    unmount();

    mockUseSession.mockReturnValue({ data: { user_id: 1 }, isLoading: false });
    renderLanding();
    const member = screen.getAllByRole("link", { name: "Open the dashboard" });
    expect(member).toHaveLength(1);
    expect(member[0]).toHaveAttribute("href", "/");
  });

  describe("what each screen tells you", () => {
    const AGENCY_SCREENS = [
      ["Pulse", "pulse"],
      ["Routes", "routes"],
      ["Time", "time"],
      ["Why", "why"],
      ["Compare", "compare"],
      ["Live", "live"],
      ["Bus Town", "bus-town"],
    ] as const;

    it("opens each agency screen for the agency the reader last chose", async () => {
      writeLastAgency(2);
      stubApi();
      const { settled } = renderLanding();
      await settled("agencies");
      const list = region("What each screen tells you");
      for (const [name, slug] of AGENCY_SCREENS) {
        expect(within(list).getByRole("link", { name }), name).toHaveAttribute("href", `/agencies/2/${slug}`);
      }
    });

    it("opens each agency screen for the only agency there is, when the reader has chosen none", async () => {
      stubApi({ agencies: [AGENCIES[1]] });
      const { settled } = renderLanding();
      await settled("agencies");
      const list = region("What each screen tells you");
      for (const [name, slug] of AGENCY_SCREENS) {
        expect(within(list).getByRole("link", { name }), name).toHaveAttribute("href", `/agencies/2/${slug}`);
      }
    });

    it("sends a reader with no remembered agency, or one no longer listed, to the agency picker", async () => {
      writeLastAgency(99);
      stubApi();
      const { settled } = renderLanding();
      await settled("agencies");
      const list = region("What each screen tells you");
      for (const [name] of AGENCY_SCREENS) expect(within(list).getByRole("link", { name }), name).toHaveAttribute("href", "/");
    });

    it("opens the screens that span every agency directly, and names the snapshot without a link", () => {
      stubApi();
      renderLanding();
      const list = region("What each screen tells you");
      expect(within(list).getByRole("link", { name: "Places (every agency)" })).toHaveAttribute("href", "/places");
      expect(within(list).getByRole("link", { name: "Corridors (every agency)" })).toHaveAttribute("href", "/corridors");
      expect(within(list).getByText("Snapshots")).toBeInTheDocument();
      expect(within(list).queryByRole("link", { name: "Snapshots" })).toBeNull();
    });

    it("says once, in Japanese too, that those screens span every agency", async () => {
      stubApi();
      await i18n.changeLanguage("ja");
      try {
        renderLanding();
        const list = screen.getByRole("region", { name: "画面ごとにわかること" });
        expect(within(list).getByRole("link", { name: "停留所（全事業者）" })).toHaveAttribute("href", "/places");
        expect(within(list).getByRole("link", { name: "路線軸（全事業者）" })).toHaveAttribute("href", "/corridors");
      } finally {
        await i18n.changeLanguage("en");
      }
    });
  });

  describe("how the figures are made", () => {
    it("states the on-time definition and the current method version", async () => {
      stubApi();
      renderLanding();
      const method = region("How the figures are made");
      expect(within(method).getByText("On time (industry standard) = no more than 5 min late and no more than 1 min early.")).toBeInTheDocument();
      expect(await within(method).findByText("The current method version is 2026.12.")).toBeInTheDocument();
    });

    it("says nothing of a version the server does not name", async () => {
      stubApi({ config: {} });
      const { settled } = renderLanding();
      await settled("config");
      expect(within(region("How the figures are made")).queryByText(/method version/)).toBeNull();
    });

    it("points to the corrections policy, opened beside the page", () => {
      stubApi();
      renderLanding();
      const link = within(region("How the figures are made")).getByRole("link", { name: "Methodology and corrections policy" });
      expect(link).toHaveAttribute("href", METHODOLOGY.en);
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noreferrer");
    });
  });

  it("links to the terms of service and privacy policy", () => {
    stubApi();
    renderLanding();
    expect(screen.getByRole("link", { name: "Terms of Service" })).toHaveAttribute("href", "/terms");
    expect(screen.getByRole("link", { name: "Privacy Policy" })).toHaveAttribute("href", "/privacy");
  });

  it("credits the open-data sources in its footer", () => {
    stubApi();
    renderLanding();
    const credits = within(screen.getByRole("contentinfo")).getByRole("region", { name: "Data sources" });
    expect(within(credits).getByRole("link", { name: "Aomori City Bus information" })).toHaveAttribute(
      "href",
      "https://ckan.odpt.org/dataset/aomori_city_all_lines",
    );
    expect(within(credits).getByRole("link", { name: "Creative Commons CC0" })).toHaveAttribute(
      "href",
      "https://creativecommons.org/publicdomain/zero/1.0/deed.en",
    );
  });
});
