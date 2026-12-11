import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { screen, fireEvent, act, within } from "@testing-library/react";
import { MemoryRouter, Routes, Route, useParams } from "react-router-dom";
import { renderWithProviders } from "../test/renderWithProviders";
import { OnboardingGate } from "./OnboardingGate";
import * as hooks from "../api/hooks";
import * as config from "../api/config";
import * as auth from "../api/auth";
import type { Agency, AgencyTotalsRow } from "../api/types";
import i18n from "../i18n";
import { dedupSentence, exclusionSentence } from "./definitionSentences";

const HIROSHIMA_FEED = "https://ajt-mobusta-gtfs.mcapps.jp/realtime/9/trip_updates.bin";
const AOMORI_FEED = "https://aomoricitybus.com/TripUpdate.pb";

function agency(over: Partial<Agency>): Agency {
  return { agency_id: 1, agency_name: "Agency", feed_url: "", static_url: null, latest_data_date: null, capability_tier: "full", ...over };
}

/** A signed-out guest on a deployment with sign-in available, unless
 *  `visitor` says otherwise; `session: undefined` is a session still loading
 *  and `configPending` a config not yet loaded. */
function mockVisitor(visitor: { auth_enabled?: boolean; configPending?: boolean; session?: object | null } = {}) {
  const { auth_enabled = true, configPending = false } = visitor;
  vi.spyOn(config, "useConfig").mockReturnValue({
    data: configPending ? undefined : { auth_enabled, local_admin_enabled: false },
  } as never);
  vi.spyOn(auth, "useSession").mockReturnValue({ data: "session" in visitor ? visitor.session : null } as never);
}

function LandingProbe() {
  const { agencyId } = useParams();
  return <div>landed:{agencyId}:pulse</div>;
}

function renderGate() {
  return renderWithProviders(
    <MemoryRouter initialEntries={["/"]}>
      <Routes>
        <Route path="/" element={<OnboardingGate />} />
        <Route path="/agencies/:agencyId/pulse" element={<LandingProbe />} />
      </Routes>
    </MemoryRouter>,
  );
}

function mockAgencies(
  data: Agency[] | undefined,
  isLoading = false,
  over: { isError?: boolean; error?: unknown; refetch?: () => void } = {},
) {
  vi.spyOn(hooks, "useAgencies").mockReturnValue({
    data,
    isLoading,
    isError: over.isError ?? false,
    error: over.error ?? null,
    refetch: over.refetch ?? vi.fn(),
  } as never);
}

const TOTALS_DEFINITION = {
  preset: null,
  early_tolerance_sec: null,
  late_tolerance_sec: null,
  early_departure_sec: null,
  exclusion_threshold_sec: 7200,
  measurement_point: "departure",
  dedup_rule: "latest_observation_per_stop_event",
  method_version: "1",
  source: "aggregates",
  built_at: null,
  value_basis: "feed_prediction",
  timetable_versions: null,
  source_mix: null,
};

function mockTotals(totals: AgencyTotalsRow[] | "pending" | "failed") {
  vi.spyOn(hooks, "useAgencyTotals").mockReturnValue(
    (totals === "pending"
      ? { data: undefined, isPending: true, isError: false }
      : totals === "failed"
        ? { data: undefined, isPending: false, isError: true }
        : { data: { definition: TOTALS_DEFINITION, agencies: totals }, isPending: false, isError: false }) as never,
  );
}

describe("OnboardingGate", () => {
  beforeEach(() => {
    localStorage.clear();
    mockVisitor();
    mockTotals("pending");
  });
  afterEach(() => vi.restoreAllMocks());

  it("shows the loading placeholder while agencies load", () => {
    mockAgencies(undefined, true);
    renderGate();
    expect(screen.getByText("Loading agencies...")).toBeTruthy();
    expect(screen.queryByText(/^landed:/)).toBeNull();
  });

  it("shows an error banner with retry when the agencies fetch fails", () => {
    const refetch = vi.fn();
    mockAgencies(undefined, false, { isError: true, error: new Error("network down"), refetch });
    renderGate();
    expect(screen.getByRole("alert")).toBeTruthy();
    fireEvent.click(screen.getByText("Retry"));
    expect(refetch).toHaveBeenCalledOnce();
  });

  it("shows a distinct empty-state message when zero agencies are configured", () => {
    mockAgencies([]);
    renderGate();
    expect(screen.getByText("No agencies are configured yet.")).toBeTruthy();
    expect(screen.queryByText(/^landed:/)).toBeNull();
  });

  it("navigates immediately for a single agency, no overlay", () => {
    mockAgencies([agency({ agency_id: 5, agency_name: "Solo" })]);
    renderGate();
    expect(screen.getByText("landed:5:pulse")).toBeTruthy();
    expect(screen.queryByText("Solo")).toBeNull();
  });

  it("shows the overlay for multiple agencies with no stored preference", () => {
    mockAgencies([agency({ agency_id: 1, agency_name: "First" }), agency({ agency_id: 2, agency_name: "Second" })]);
    renderGate();
    expect(screen.queryByText(/^landed:/)).toBeNull();
    expect(screen.getByText("First")).toBeTruthy();
    expect(screen.getByText("Second")).toBeTruthy();
  });

  it("navigates immediately when a valid preference is stored", () => {
    localStorage.setItem("transit.lastAgency", "2");
    mockAgencies([agency({ agency_id: 1, agency_name: "First" }), agency({ agency_id: 2, agency_name: "Second" })]);
    renderGate();
    expect(screen.getByText("landed:2:pulse")).toBeTruthy();
  });

  it.each([
    ["a remembered agency is listed", "2", [1, 2], false],
    ["there is one agency", null, [1], false],
    ["the visitor has a choice to make", null, [1, 2], true],
    ["the remembered agency is gone", "999", [1, 2], true],
  ] as const)("asks for the totals only when the picker shows: %s", (_case, stored, ids, asked) => {
    vi.mocked(hooks.useAgencyTotals).mockRestore();
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockReturnValue(new Promise(() => {}));
    if (stored) localStorage.setItem("transit.lastAgency", stored);
    mockAgencies(ids.map((id) => agency({ agency_id: id, agency_name: `Agency ${id}` })));
    renderGate();
    const urls = fetchSpy.mock.calls.map(([url]) => String(url));
    expect(urls.some((url) => url.includes("/api/network/agency-totals"))).toBe(asked);
  });

  it("falls through to the overlay when the stored preference no longer exists", () => {
    localStorage.setItem("transit.lastAgency", "999");
    mockAgencies([agency({ agency_id: 1, agency_name: "First" }), agency({ agency_id: 2, agency_name: "Second" })]);
    renderGate();
    expect(screen.queryByText(/^landed:/)).toBeNull();
    expect(screen.getByText("First")).toBeTruthy();
  });

  it("clicking a card persists the choice and navigates", () => {
    vi.useFakeTimers();
    mockAgencies([agency({ agency_id: 1, agency_name: "First" }), agency({ agency_id: 2, agency_name: "Second" })]);
    renderGate();
    fireEvent.click(screen.getByText("Second"));
    expect(localStorage.getItem("transit.lastAgency")).toBe("2");
    expect(screen.queryByText("landed:2:pulse")).toBeNull();
    act(() => {
      vi.advanceTimersByTime(250);
    });
    expect(screen.getByText("landed:2:pulse")).toBeTruthy();
    vi.useRealTimers();
  });

  it("shows the checkmark badge only on the clicked card, only after the click", () => {
    vi.useFakeTimers();
    mockAgencies([agency({ agency_id: 1, agency_name: "First" }), agency({ agency_id: 2, agency_name: "Second" })]);
    renderGate();
    expect(screen.queryByTestId("agency-check-badge")).toBeNull();

    fireEvent.click(screen.getByText("Second"));

    const badges = screen.getAllByTestId("agency-check-badge");
    expect(badges).toHaveLength(1);
    const secondCard = screen.getByText("Second").closest("button");
    expect(secondCard).not.toBeNull();
    expect(within(secondCard as HTMLElement).getByTestId("agency-check-badge")).toBeTruthy();

    act(() => {
      vi.advanceTimersByTime(250);
    });
    vi.useRealTimers();
  });

  it("leaves a fresh signed-out browser on the picker rather than sending it to /welcome", () => {
    localStorage.clear();
    mockAgencies([agency({ agency_id: 1, agency_name: "First" }), agency({ agency_id: 2, agency_name: "Second" })]);
    renderGate();
    expect(screen.getByText("First")).toBeTruthy();
    expect(screen.queryByText("landed:welcome")).toBeNull();
  });

  it("names the newest data day once, above the cards, instead of on each card", () => {
    mockAgencies([
      agency({ agency_id: 1, agency_name: "First", latest_data_date: "2026-10-23", capability_tier: "full" }),
      agency({ agency_id: 2, agency_name: "Second", latest_data_date: "2026-10-22", capability_tier: "full" }),
    ]);
    renderGate();
    expect(screen.getAllByText(/Data through/)).toHaveLength(1);
    expect(screen.getByText(/Data through/)).toHaveTextContent("Data through Oct 23");
    expect(screen.getByRole("button", { name: /^First/ })).not.toHaveTextContent(/Data through|No updates/);
  });

  it("notes only the agency whose data stopped well behind the others", () => {
    mockAgencies([
      agency({ agency_id: 1, agency_name: "Stopped", latest_data_date: "2026-10-14", capability_tier: "full" }),
      agency({ agency_id: 2, agency_name: "Current", latest_data_date: "2026-10-23", capability_tier: "full" }),
      agency({ agency_id: 3, agency_name: "A day late", latest_data_date: "2026-10-22", capability_tier: "full" }),
    ]);
    renderGate();
    expect(screen.getByRole("button", { name: /^Stopped/ })).toHaveTextContent("No updates after Oct 14");
    // toHaveTextContent folds a non-breaking space into a plain one; the exact
    // text pins the one that keeps "Oct 14" on one line in a narrow card.
    expect(screen.getByText(/^No updates after/).textContent).toBe("No updates after Oct\u00a014");
    expect(screen.getByRole("button", { name: /^Current/ })).not.toHaveTextContent("No updates");
    expect(screen.getByRole("button", { name: /^A day late/ })).not.toHaveTextContent("No updates");
  });

  it("keeps the stopped note when a search leaves only that agency", () => {
    mockAgencies([
      agency({ agency_id: 1, agency_name: "Stopped", latest_data_date: "2026-10-14", capability_tier: "full" }),
      ...Array.from({ length: 8 }, (_, i) =>
        agency({ agency_id: i + 2, agency_name: `Agency ${i + 2}`, latest_data_date: "2026-10-23", capability_tier: "full" }),
      ),
    ]);
    renderGate();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "stopped" } });
    expect(screen.getByRole("button", { name: /^Stopped/ })).toHaveTextContent("No updates after Oct 14");
  });

  it("groups the agencies by prefecture, with how many each holds", () => {
    mockAgencies([
      agency({ agency_id: 1, agency_name: "Aomori City Bus", feed_url: AOMORI_FEED, latest_data_date: "2026-10-23", capability_tier: "full" }),
      agency({ agency_id: 8, agency_name: "Hiroden", feed_url: HIROSHIMA_FEED, latest_data_date: "2026-10-23", capability_tier: "full" }),
      agency({ agency_id: 9, agency_name: "Hiroshima Bus", feed_url: HIROSHIMA_FEED, latest_data_date: "2026-10-23", capability_tier: "full" }),
    ]);
    renderGate();
    const groups = screen.getAllByRole("heading", { level: 2 });
    expect(groups.map((h) => h.textContent)).toEqual(["Hiroshima 2 agencies", "Aomori 1 agency"]);
    const hiroshima = groups[0].closest("section") as HTMLElement;
    expect(within(hiroshima).getAllByRole("button").map((b) => b.textContent)).toEqual(["Hiroden", "Hiroshima Bus"]);
  });

  it("lists an agency from an unknown source under Other", () => {
    mockAgencies([
      agency({ agency_id: 9, agency_name: "Hiroshima Bus", feed_url: HIROSHIMA_FEED }),
      agency({ agency_id: 70, agency_name: "Newcomer", feed_url: "https://example.com/rt.pb" }),
    ]);
    renderGate();
    const other = screen.getByRole("heading", { level: 2, name: /^Other/ }).closest("section") as HTMLElement;
    expect(within(other).getByRole("button", { name: /^Newcomer/ })).toBeInTheDocument();
  });

  it("lists the agencies with data first, then by name", () => {
    mockAgencies([
      agency({ agency_id: 1, agency_name: "Empty one" }),
      agency({ agency_id: 2, agency_name: "Full two", latest_data_date: "2026-10-03", capability_tier: "full" }),
      agency({ agency_id: 3, agency_name: "Full one", latest_data_date: "2026-10-03", capability_tier: "full" }),
    ]);
    renderGate();
    const names = screen
      .getAllByRole("button", { hidden: true })
      .map((b) => b.textContent ?? "")
      .filter((n) => /one|two/.test(n));
    expect(names).toEqual(["Full one", "Full two", "Empty one"]);
  });

  it("explains the app, and offers help, about and the admin sign-in to a signed-out guest", () => {
    mockAgencies([agency({ agency_id: 1, agency_name: "A" }), agency({ agency_id: 2, agency_name: "B" })]);
    renderGate();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Choose an agency");
    expect(screen.getByText(/Look up bus delays/)).toHaveTextContent("No sign-in needed.");
    expect(screen.getByRole("link", { name: "Help" })).toHaveAttribute("href", "/help");
    expect(screen.getByRole("link", { name: "About this app" })).toHaveAttribute("href", "/welcome");
    expect(screen.getByRole("link", { name: "Admin sign-in" })).toHaveAttribute("href", "/login");
  });

  it("tells a signed-out guest login is unneeded before the config has loaded", () => {
    mockVisitor({ configPending: true });
    mockAgencies([agency({ agency_id: 1, agency_name: "A" }), agency({ agency_id: 2, agency_name: "B" })]);
    renderGate();
    expect(screen.getByText(/Look up bus delays/)).toHaveTextContent("No sign-in needed.");
    expect(screen.queryByRole("link", { name: "Admin sign-in" })).toBeNull();
  });

  it.each([
    ["a signed-in user", { session: { user_id: 1 } }],
    ["a deployment without sign-in", { auth_enabled: false }],
  ])("offers no login link to %s", (_, visitor) => {
    mockVisitor(visitor);
    mockAgencies([agency({ agency_id: 1, agency_name: "A" }), agency({ agency_id: 2, agency_name: "B" })]);
    renderGate();
    expect(screen.queryByRole("link", { name: "Admin sign-in" })).toBeNull();
    expect(screen.getByRole("link", { name: "Help" })).toBeInTheDocument();
  });

  it.each([
    ["a signed-in user", { session: { user_id: 1 } }],
    ["a session still loading", { session: undefined }],
  ])("does not say login is unneeded to %s", (_, visitor) => {
    mockVisitor(visitor);
    mockAgencies([agency({ agency_id: 1, agency_name: "A" }), agency({ agency_id: 2, agency_name: "B" })]);
    renderGate();
    expect(screen.queryByText(/No sign-in needed/)).toBeNull();
  });

  it("offers a search once the list is long, and none for a short one", () => {
    mockAgencies(Array.from({ length: 9 }, (_, i) => agency({ agency_id: i + 1, agency_name: `Agency ${i + 1}` })));
    renderGate();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "agency 9" } });
    expect(screen.getAllByRole("button", { name: /^Agency/ })).toHaveLength(1);
  });

  it("says when a search matches no agency", () => {
    mockAgencies(Array.from({ length: 9 }, (_, i) => agency({ agency_id: i + 1, agency_name: `Agency ${i + 1}` })));
    renderGate();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "zzz" } });
    expect(screen.getByRole("status")).toHaveTextContent("No agency matches. Try another name.");
  });

  it("has no search for a short list", () => {
    mockAgencies([agency({ agency_id: 1, agency_name: "A" }), agency({ agency_id: 2, agency_name: "B" })]);
    renderGate();
    expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
  });

  // jsdom has no layout, so this pins the inline styles that make the page:
  // the layer is the scroll container, and the column inside it sits at the
  // top, centred only horizontally, so the heading opens the page at any
  // screen height and a long list continues below the fold.
  it("scrolls as one page whose content starts at the top", () => {
    mockAgencies([agency({ agency_id: 1, agency_name: "A" }), agency({ agency_id: 2, agency_name: "B" })]);
    renderGate();
    const page = screen.getByTestId("agency-directory");
    const column = screen.getByRole("heading", { level: 1 }).parentElement!;
    expect(column.parentElement).toBe(page);
    expect(page.style.overflowY).toBe("auto");
    expect(column.style.marginTop).toBe("0px");
    expect(column.style.marginLeft).toBe("auto");
    expect(column.style.marginRight).toBe("auto");
  });

  it("lets a visitor switch language before choosing", () => {
    mockAgencies([agency({ agency_id: 1, agency_name: "A" }), agency({ agency_id: 2, agency_name: "B" })]);
    renderGate();
    expect(screen.getByRole("group", { name: "Language" })).toBeInTheDocument();
  });

  it("folds the agencies with no data into one closed row below the cards", () => {
    vi.useFakeTimers();
    mockAgencies([
      agency({ agency_id: 1, agency_name: "Alpha", latest_data_date: "2026-10-23" }),
      agency({ agency_id: 2, agency_name: "Beta", latest_data_date: "2026-10-23" }),
      agency({ agency_id: 3, agency_name: "Gamma", latest_data_date: "2026-10-22" }),
      agency({ agency_id: 4, agency_name: "Zeta empty" }),
      agency({ agency_id: 5, agency_name: "Eta empty" }),
    ]);
    renderGate();
    const fold = screen.getByText("No data yet (2)").closest("details") as HTMLDetailsElement;
    expect(fold.open).toBe(false);
    expect(within(fold).getAllByRole("button", { hidden: true }).map((b) => b.textContent)).toEqual(["Eta empty", "Zeta empty"]);
    const sections = document.querySelectorAll("section");
    expect(sections.length).toBeGreaterThan(0);
    for (const section of sections) expect(section).not.toHaveTextContent(/empty/);
    expect(screen.queryByText("No data collected yet")).toBeNull();
    expect(screen.getAllByRole("button", { name: /^(Alpha|Beta|Gamma)/ })).toHaveLength(3);

    fireEvent.click(within(fold).getByRole("button", { name: "Eta empty", hidden: true }));
    expect(localStorage.getItem("transit.lastAgency")).toBe("5");
    act(() => {
      vi.advanceTimersByTime(250);
    });
    expect(screen.getByText("landed:5:pulse")).toBeTruthy();
    vi.useRealTimers();
  });

  it.each([
    ["a card", "Beta"],
    ["a folded agency", "Eta empty"],
  ])("highlights %s once chosen and dims and holds every other agency, card or folded", (_, chosen) => {
    vi.useFakeTimers();
    mockAgencies([
      agency({ agency_id: 1, agency_name: "Alpha", latest_data_date: "2026-10-23" }),
      agency({ agency_id: 2, agency_name: "Beta", latest_data_date: "2026-10-23" }),
      agency({ agency_id: 3, agency_name: "Gamma", latest_data_date: "2026-10-22" }),
      agency({ agency_id: 4, agency_name: "Zeta empty" }),
      agency({ agency_id: 5, agency_name: "Eta empty" }),
    ]);
    renderGate();
    const button = (name: string) => screen.getByRole("button", { name: new RegExp(`^${name}`), hidden: true });
    const names = ["Alpha", "Beta", "Gamma", "Eta empty", "Zeta empty"];
    for (const name of names) expect(button(name).style.opacity).toBe("1");

    fireEvent.click(button(chosen));

    for (const name of names) {
      expect(button(name)).toBeDisabled();
      expect(button(name).style.opacity).toBe(name === chosen ? "1" : "0.25");
      expect(button(name).style.background).toBe(name === chosen ? "var(--accent-soft)" : "var(--bg-surface)");
    }
    act(() => {
      vi.advanceTimersByTime(250);
    });
    vi.useRealTimers();
  });

  it("keeps every agency a card when none has data yet", () => {
    mockAgencies([agency({ agency_id: 1, agency_name: "A" }), agency({ agency_id: 2, agency_name: "B" })]);
    renderGate();
    expect(screen.queryByText(/^No data yet \(/)).toBeNull();
    expect(screen.getByRole("button", { name: /^A/ })).toHaveTextContent("No data collected yet");
  });

  it("shows a searched-for agency as a card even when it has no data", () => {
    mockAgencies([
      ...Array.from({ length: 6 }, (_, i) =>
        agency({ agency_id: i + 1, agency_name: `Live ${i + 1}`, latest_data_date: "2026-10-23" }),
      ),
      ...Array.from({ length: 8 }, (_, i) => agency({ agency_id: i + 7, agency_name: `Quiet ${i + 7}` })),
    ]);
    renderGate();
    expect(screen.getByText("No data yet (8)")).toBeInTheDocument();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "quiet 9" } });
    expect(screen.getByRole("button", { name: /^Quiet 9/ })).toHaveTextContent("No data collected yet");
    expect(screen.queryByText(/^No data yet \(/)).toBeNull();
  });

  it("gives a card that says it has no data no period or count, even when totals name one", () => {
    mockAgencies([
      ...Array.from({ length: 8 }, (_, i) =>
        agency({ agency_id: i + 1, agency_name: `Live ${i + 1}`, latest_data_date: "2026-10-23" }),
      ),
      agency({ agency_id: 9, agency_name: "Quiet" }),
    ]);
    mockTotals([{ agency_id: 9, data_from: "2026-04-01", data_to: "2026-04-02", samples: 5 }]);
    renderGate();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "quiet" } });
    const card = screen.getByRole("button", { name: /^Quiet/ });
    expect(card).toHaveTextContent("No data collected yet");
    expect(card).not.toHaveTextContent(/observation/);
  });

  it("gives each card its period and observation count, naming the end only when it is not already shown", () => {
    mockAgencies([
      agency({ agency_id: 1, agency_name: "Current", latest_data_date: "2026-10-23" }),
      agency({ agency_id: 2, agency_name: "A day late", latest_data_date: "2026-10-22" }),
    ]);
    mockTotals([
      { agency_id: 1, data_from: "2026-04-01", data_to: "2026-10-23", samples: 123456 },
      { agency_id: 2, data_from: "2025-12-20", data_to: "2026-10-22", samples: 1 },
    ]);
    renderGate();
    expect(screen.getByRole("button", { name: /^Current/ })).toHaveTextContent("Since Apr 1 · 123,456 observations");
    expect(screen.getByRole("button", { name: /^A day late/ })).toHaveTextContent(
      /Dec 20, 2025 – Oct 22, 2026 · 1 observation$/,
    );
  });

  it.each(["pending", "failed"] as const)("leaves out the count and its definition while totals are %s", (state) => {
    mockAgencies([
      agency({ agency_id: 1, agency_name: "Alpha", latest_data_date: "2026-10-23" }),
      agency({ agency_id: 2, agency_name: "Beta", latest_data_date: "2026-10-23" }),
    ]);
    mockTotals(state);
    renderGate();
    expect(screen.getByRole("button", { name: /^Alpha/ })).not.toHaveTextContent(/observation/);
    expect(screen.queryByText("How this is calculated")).toBeNull();
  });

  it("puts the count's definition in a closed disclosure beside the newest day", () => {
    mockAgencies([
      agency({ agency_id: 1, agency_name: "Alpha", latest_data_date: "2026-10-23" }),
      agency({ agency_id: 2, agency_name: "Beta", latest_data_date: "2026-10-23" }),
    ]);
    mockTotals([{ agency_id: 1, data_from: "2026-04-01", data_to: "2026-10-23", samples: 10 }]);
    renderGate();
    const disclosure = screen.getByText("How this is calculated").closest("details") as HTMLDetailsElement;
    expect(disclosure.open).toBe(false);
    const t = i18n.t.bind(i18n);
    expect(disclosure).toHaveTextContent(i18n.t("network.col_samples"));
    expect(disclosure).toHaveTextContent(dedupSentence(TOTALS_DEFINITION, t));
    expect(disclosure).toHaveTextContent(exclusionSentence(TOTALS_DEFINITION, t));
  });

  it("leaves out the count on a card whose agency has no totals row yet", () => {
    mockAgencies([
      agency({ agency_id: 1, agency_name: "Alpha", latest_data_date: "2026-10-23" }),
      agency({ agency_id: 2, agency_name: "Beta", latest_data_date: "2026-10-23" }),
    ]);
    mockTotals([{ agency_id: 1, data_from: "2026-04-01", data_to: "2026-10-23", samples: 10 }]);
    renderGate();
    expect(screen.getByRole("button", { name: /^Alpha/ })).toHaveTextContent("10 observations");
    expect(screen.getByRole("button", { name: /^Beta/ })).not.toHaveTextContent(/observation/);
  });

  it("widens the column and the cards, and keeps the intro at a readable measure", () => {
    mockAgencies([agency({ agency_id: 1, agency_name: "A" }), agency({ agency_id: 2, agency_name: "B" })]);
    renderGate();
    const column = screen.getByRole("heading", { level: 1 }).parentElement!;
    expect(column.style.maxWidth).toBe("1240px");
    const grid = screen.getByRole("button", { name: /^A/ }).parentElement!;
    // A screen narrower than one column plus the page padding gets a full-width card, not a sideways scroll.
    expect(grid.style.gridTemplateColumns).toContain("minmax(min(300px, 100%), 1fr)");
    expect((screen.getByText(/Look up bus delays/) as HTMLElement).style.maxWidth).toBe("60ch");
  });
});
