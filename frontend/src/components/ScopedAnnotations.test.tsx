import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import { renderWithProviders } from "../test/renderWithProviders";
import i18n from "../i18n";
import * as annotationsApi from "../api/annotations";
import type { ScopedAnnotation, ScopedAnnotationsResponse } from "../api/types";
import { ScopedAnnotations } from "./ScopedAnnotations";

function mark(over: Partial<ScopedAnnotation>): ScopedAnnotation {
  return {
    kind: "note", start_date: "2026-08-05", end_date: "2026-08-05", scope: "agency", scope_id: null,
    title: "式典", body: null, value: null, id: 1, cause: null, effect: null, agency_ids: [], routes: [],
    ...over,
  };
}

function respond(over: Partial<ScopedAnnotationsResponse>, isError = false) {
  const data: ScopedAnnotationsResponse = {
    annotations: [], agencies: [{ agency_id: 1, name: "A交通" }, { agency_id: 2, name: "B電鉄" }],
    from_date: "2026-08-01", to_date: "2026-08-14", thresholds: { heavy_rain_mm: 20, feed_gap_share: 0.5 },
    weather_attribution: null, failed: [], ...over,
  };
  vi.spyOn(annotationsApi, "useScopedAnnotations").mockReturnValue(
    (isError ? { data: undefined, error: new Error("x") } : { data }) as unknown as ReturnType<
      typeof annotationsApi.useScopedAnnotations
    >,
  );
}

const view = () => renderWithProviders(<ScopedAnnotations kind="place" id="p1" from="2026-08-01" to="2026-08-14" />);

describe("ScopedAnnotations", () => {
  beforeEach(() => i18n.changeLanguage("en"));
  afterEach(() => vi.restoreAllMocks());

  it("names the operators of a mark that belongs to some of them, not to all or none", () => {
    respond({
      annotations: [
        mark({ title: "Some", agency_ids: [2] }),
        mark({ title: "Every", agency_ids: [1, 2], id: 2 }),
        mark({ kind: "holiday", title: "Mountain Day", agency_ids: [], id: null }),
      ],
    });
    view();
    const items = screen.getAllByRole("listitem");
    expect(items).toHaveLength(3);
    expect(items[0].textContent).toContain("Operator: B電鉄");
    expect(items[1].textContent).not.toContain("Operator:");
    expect(items[2].textContent).not.toContain("Operator:");
  });

  it("shows the routes a mark names", () => {
    respond({ annotations: [mark({ title: "Detour", scope: "route", scope_id: null, routes: ["R1", "R2"] })] });
    view();
    expect(screen.getByRole("listitem").textContent).toContain("Routes: R1, R2");
  });

  it("renders text from operators as text, never as markup", () => {
    respond({ annotations: [mark({ title: "<b>bold</b>" })] });
    view();
    expect(screen.getByRole("listitem").querySelector("b")).toBeNull();
    expect(screen.getByRole("listitem").textContent).toContain("<b>bold</b>");
  });

  it("says so when the period has no annotation", () => {
    respond({});
    view();
    expect(screen.getByText("No annotations fall in this period.")).toBeTruthy();
  });

  it("names the kinds missing per operator", () => {
    respond({ failed: [{ agency_id: 1, kind: "note" }, { agency_id: 1, kind: "service_alert" }] });
    view();
    const line = screen.getByTestId("scoped-annotations-failed").textContent;
    expect(line).toContain("A交通");
    expect(line).toContain("A交通 (Note, Operator alert)");
  });

  it("is calm when the read fails", () => {
    respond({}, true);
    view();
    expect(screen.getByText(/could not be read just now; the figures above are unaffected/)).toBeTruthy();
  });
});
