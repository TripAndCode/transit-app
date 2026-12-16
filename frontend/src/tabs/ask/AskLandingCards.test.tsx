import { describe, it, expect, vi, afterEach } from "vitest";
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import i18n from "../../i18n";
import { renderWithProviders } from "../../test/renderWithProviders";
import * as hooks from "../../api/hooks";
import { AskLandingCards } from "./AskLandingCards";
import { buildCardTemplates, needsRoute } from "../../components/askCardTemplates";

const templates = buildCardTemplates();
const routeName = (code: string) => `Route ${code}`;

const J20 = { route_id: "1", route_code: "J20", route_short_name: "中筒井線", route_long_name: null, trip_headsigns: [] };
const K01 = { route_id: "2", route_code: "K01", route_short_name: "東山線", route_long_name: null, trip_headsigns: [] };

function mockRoutes(routes = [J20]) {
  vi.spyOn(hooks, "useRoutes").mockReturnValue({ data: routes, isLoading: false } as never);
}

function setup(overrides: { busy?: boolean; scopeRoutes?: string[]; routes?: (typeof J20)[] } = {}) {
  const { routes, ...props } = overrides;
  mockRoutes(routes);
  const onSubmit = vi.fn();
  renderWithProviders(
    <AskLandingCards templates={templates} agencyId={1} onSubmit={onSubmit} routeName={routeName} scopeRoutes={[]} {...props} />,
  );
  return { onSubmit };
}

const instantSection = () => screen.getByRole("region", { name: "Run at once" });
const routeSection = () => screen.getByRole("region", { name: "Analyses for one route" });

async function pickRoute(user: ReturnType<typeof userEvent.setup>) {
  await user.click(within(routeSection()).getByRole("button", { name: "Route" }));
  await user.click(screen.getByRole("option"));
}

describe("AskLandingCards", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("lists each analysis that needs no route with what it shows and its own Run button", () => {
    setup();
    const rows = within(instantSection()).getAllByRole("listitem");
    expect(rows).toHaveLength(templates.filter((tpl) => !needsRoute(tpl)).length);
    expect(within(rows[0]).getByText(/most delayed routes$/)).toBeInTheDocument();
    expect(within(rows[0]).getByText("Lists the routes with the highest average delay, worst first.")).toBeInTheDocument();
    expect(within(rows[1]).getByText(/least on-time routes$/)).toBeInTheDocument();
    expect(within(rows[1]).getByText("Lists the least on-time routes first, with each route's on-time rate.")).toBeInTheDocument();
    for (const row of rows) expect(within(row).getByRole("button", { name: "Run" })).toBeInTheDocument();
  });

  it("states what each ready analysis does, not an example of it", () => {
    for (const key of ["ask.card.top_delay.description", "ask.card.ontime_rank.description"]) {
      expect(i18n.t(key)).not.toMatch(/^e\.g\./);
      expect(i18n.getFixedT("ja")(key)).not.toMatch(/^例/);
      expect(i18n.getFixedT("ja")(key)).not.toMatch(/[A-Z]\d{2}/);
    }
  });

  it("runs a ready analysis with its default arguments and no day type of its own, so the scope's timetable applies", async () => {
    const user = userEvent.setup();
    const { onSubmit } = setup();
    const row = within(instantSection()).getAllByRole("listitem")[0];
    await user.click(within(row).getByRole("button", { name: "Run" }));
    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit.mock.calls[0][0]).toEqual({
      tool: "top_n",
      args: { metric: "avg_delay", k: 5 },
      user_summary: expect.stringMatching(/most delayed routes$/),
    });
  });

  it("offers the route analyses in one place, in the order a route is usually read", () => {
    setup();
    expect(within(routeSection()).getByText("These 5 run once you pick a route.")).toBeInTheDocument();
    const names = within(routeSection())
      .getAllByRole("button")
      .slice(1)
      .map((b) => b.textContent?.trim());
    expect(names).toEqual([
      "Route overview",
      "Route delay trend",
      "Weekday vs Weekend/Holiday",
      "Which stops have larger delays?",
      "Explore all stops by pattern",
    ]);
  });

  it("keeps the route analyses disabled until a route is picked", async () => {
    const user = userEvent.setup();
    const { onSubmit } = setup();
    const overview = within(routeSection()).getByRole("button", { name: "Route overview" });
    expect(overview).toBeDisabled();
    await user.click(overview);
    expect(onSubmit).not.toHaveBeenCalled();
    await pickRoute(user);
    expect(overview).toBeEnabled();
  });

  it("runs a route analysis with the picked route under the argument name its tool takes", async () => {
    const user = userEvent.setup();
    const { onSubmit } = setup();
    await pickRoute(user);
    await user.click(within(routeSection()).getByRole("button", { name: "Route delay trend" }));
    await user.click(within(routeSection()).getByRole("button", { name: "Which stops have larger delays?" }));
    expect(onSubmit.mock.calls[0][0]).toMatchObject({
      tool: "trend",
      args: { metric: "avg_delay", route_code: "J20", granularity: "week" },
      user_summary: expect.stringContaining("Route J20"),
    });
    expect(onSubmit.mock.calls[1][0]).toMatchObject({ tool: "segment_hotspots", args: { route: "J20" } });
  });

  it("offers only the routes the scope bar names, so every route analysis reads the same data", async () => {
    const user = userEvent.setup();
    setup({ routes: [J20, K01], scopeRoutes: ["J20", "X99"] });
    await user.click(within(routeSection()).getByRole("button", { name: "Route" }));
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual([
      expect.stringContaining("中筒井線"),
      expect.stringContaining("X99"),
    ]);
  });

  it("says which route the analyses run on when the scope names only one", () => {
    setup({ routes: [J20, K01], scopeRoutes: ["K01"] });
    const hint = routeSection().querySelector(".ask-landing-hint")!;
    expect(hint).toHaveTextContent("These 5 run on Route K01, the one route the scope bar names.");
    expect(hint).not.toHaveTextContent(/once you pick/);
  });

  it("runs on the scope's one route without a pick when the scope names only one", async () => {
    const user = userEvent.setup();
    const { onSubmit } = setup({ routes: [J20, K01], scopeRoutes: ["K01"] });
    const overview = within(routeSection()).getByRole("button", { name: "Route overview" });
    expect(overview).toBeEnabled();
    await user.click(overview);
    expect(onSubmit.mock.calls[0][0]).toMatchObject({ tool: "route_stats", args: { route_code: "K01" } });
  });

  it("sends the on-time ranking's order as a boolean, as the composer does", async () => {
    const user = userEvent.setup();
    const { onSubmit } = setup();
    const row = within(instantSection()).getAllByRole("listitem")[1];
    await user.click(within(row).getByRole("button", { name: "Run" }));
    expect(onSubmit.mock.calls[0][0]).toMatchObject({ tool: "on_time", args: { k: 5, best_first: false } });
  });

  it("disables every run while a dispatch is in flight", async () => {
    const user = userEvent.setup();
    const { onSubmit } = setup({ busy: true });
    for (const button of within(instantSection()).getAllByRole("button", { name: "Run" })) {
      expect(button).toBeDisabled();
      await user.click(button);
    }
    expect(onSubmit).not.toHaveBeenCalled();
    expect(within(routeSection()).getByRole("button", { name: "Route" })).toBeDisabled();
  });

  it("marks each analysis with a line icon, not an emoji", () => {
    setup();
    for (const button of within(routeSection()).getAllByRole("button").slice(1)) {
      expect(button.querySelector("svg")).not.toBeNull();
      expect(button.textContent).not.toMatch(/\p{Extended_Pictographic}|▥/u);
    }
  });
});
