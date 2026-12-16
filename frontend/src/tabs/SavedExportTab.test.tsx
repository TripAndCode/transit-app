import { use } from "react";
import { createPortal } from "react-dom";
import { describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { renderWithProviders } from "../test/renderWithProviders";
import i18n from "../i18n";
import { ReportsActionsSlotContext } from "../components/reportsActionsSlot";
import { SavedExportTab } from "./SavedExportTab";

function ReportsHome() {
  const slot = use(ReportsActionsSlotContext);
  return <div>reports-home{slot && createPortal(<button>summary-export</button>, slot)}</div>;
}

vi.mock("../routes/lazyTabs", () => ({
  loadReportsHomeTab: () => Promise.resolve({ default: ReportsHome }),
  loadRevisionsView: () => Promise.resolve({ default: () => <div>revisions-view</div> }),
  loadAnalysisTab: () =>
    Promise.resolve({
      default: ({ reportTypes, defaultReport }: { reportTypes: readonly string[]; defaultReport?: string }) => (
        <div>
          analysis-tab:{reportTypes.join(",")} default:{defaultReport ?? "none"}
        </div>
      ),
    }),
}));

function open(path: string) {
  const router = createMemoryRouter([{ path: "agencies/:agencyId/reports", element: <SavedExportTab /> }], {
    initialEntries: [path],
  });
  renderWithProviders(<RouterProvider router={router} />);
  return router;
}

const href = (name: string) =>
  new URLSearchParams(screen.getByRole("link", { name }).getAttribute("href")!.split("?")[1] ?? "");

describe("SavedExportTab", () => {
  it("shows the printable period summary by default", async () => {
    open("/agencies/9/reports");
    expect(await screen.findByText("reports-home")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Period summary" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Saved analyses" })).not.toHaveAttribute("aria-current");
    expect(screen.getByRole("link", { name: "Council report & delay record" })).not.toHaveAttribute("aria-current");
  });

  it("keeps the shared scope on every document link, but not another document's report", async () => {
    open("/agencies/9/reports?report=council_summary&from=2026-08-01&to=2026-08-31");
    await screen.findByText(/^analysis-tab:council_summary,delay_certificate/);
    expect(screen.getByRole("link", { name: "Saved analyses" }).getAttribute("href")).toMatch(/^\/agencies\/9\/reports\?/);
    expect(href("Saved analyses").get("from")).toBe("2026-08-01");
    expect(href("Saved analyses").get("doc")).toBe("saved");
    expect(href("Council report & delay record").get("doc")).toBe("council");
    expect(href("Period summary").get("to")).toBe("2026-08-31");
    expect(href("Period summary").has("doc")).toBe(false);
    expect(href("Period summary").has("report")).toBe(false);
  });

  it.each([
    ["?doc=council", "council_summary"],
    ["?doc=certificate", "delay_certificate"],
    ["?report=delay_certificate", "council_summary"],
  ])("opens the export documents for %s", async (search, defaultReport) => {
    open(`/agencies/9/reports${search}`);
    expect(await screen.findByText(`analysis-tab:council_summary,delay_certificate default:${defaultReport}`)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Council report & delay record" })).toHaveAttribute("aria-current", "page");
  });

  it("shows the saved analyses for doc=saved", async () => {
    open("/agencies/9/reports?doc=saved");
    await screen.findByText("reports-home");
    expect(screen.getByRole("link", { name: "Saved analyses" })).toHaveAttribute("aria-current", "page");
  });

  it("shows the timetable revisions for doc=revisions", async () => {
    open("/agencies/9/reports?doc=revisions");
    expect(await screen.findByText("revisions-view")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Timetable revisions" })).toHaveAttribute("aria-current", "page");
    expect(href("Timetable revisions").get("doc")).toBe("revisions");
  });

  it("replaces a legacy view param with its document", async () => {
    const router = open("/agencies/9/reports?view=saved&from=2026-09-01");
    await screen.findByText("reports-home");
    expect(router.state.historyAction).toBe("REPLACE");
    const params = new URLSearchParams(router.state.location.search);
    expect(params.get("doc")).toBe("saved");
    expect(params.has("view")).toBe(false);
    expect(params.get("from")).toBe("2026-09-01");
  });

  it.each(["", "?doc=saved", "?doc=council", "?doc=revisions"])(
    "heads every document with Reports once, under one line that stays put as the documents change (%s)",
    async (search) => {
      open(`/agencies/9/reports${search}`);
      expect(await screen.findByRole("heading", { level: 1, name: "Reports" })).toBeInTheDocument();
      expect(
        screen.getByText("This period on one page you can hand to someone, with saved analyses and timetable revisions to look back on."),
      ).toBeInTheDocument();
    },
  );

  it("puts the period summary's actions beside the Reports title", async () => {
    open("/agencies/9/reports");
    const action = await screen.findByRole("button", { name: "summary-export" });
    expect(action.closest("header")).toBe(screen.getByRole("heading", { level: 1, name: "Reports" }).closest("header"));
  });

  it("gives the saved analyses no place for actions beside the title", async () => {
    open("/agencies/9/reports?doc=saved");
    await screen.findByText("reports-home");
    expect(screen.queryByRole("button", { name: "summary-export" })).toBeNull();
  });

  it("names the council document one way wherever it appears", () => {
    const ja = i18n.getFixedT("ja");
    const en = i18n.getFixedT("en");
    for (const key of ["saved.view_reports", "reports.type.council_summary"]) {
      expect(ja(key)).toContain("協議会向け報告");
      expect(en(key)).toMatch(/council report/i);
    }
    for (const key of ["saved.view_reports", "reports.type.council_summary", "reports.desc.council_summary"]) {
      expect(ja(key)).not.toMatch(/役員会|取締役会|協議会向けまとめ/);
      expect(en(key)).not.toMatch(/board/);
    }
  });
});
