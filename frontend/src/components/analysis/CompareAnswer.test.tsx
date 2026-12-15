import { screen, within } from "@testing-library/react";
import { describe, it, expect } from "vitest";
import { renderWithProviders } from "../../test/renderWithProviders";
import type { CompareSummary } from "../../api/types";
import { CompareAnswerHeading, CompareBreakdown } from "./CompareAnswer";

const SUMMARY: CompareSummary = {
  weekday_avg_min: 2.04,
  weekend_avg_min: 2.36,
  weekday_samples: 12400,
  weekend_samples: 3100,
  weekday_days: 20,
  weekend_days: 1,
  routes: 12,
  weekday_later: 3,
  weekend_later: 8,
  even: 1,
};
// Printed gaps (weekday minus weekend): "3" +0.7, "2" -1.3.
const ROWS = [["3", 3.4, 2.7, 0.7, 0.7, 120, 80], ["2", 2.2, 3.5, 1.3, 1.3, 90, 400]];

describe("CompareAnswerHeading", () => {
  it("answers with the later day type over the listed routes, both means and what they rest on", () => {
    renderWithProviders(<CompareAnswerHeading summary={SUMMARY} />);
    const answer = screen.getByTestId("compare-answer");
    expect(within(answer).getByRole("heading", { level: 2, name: "Average delay, weekday vs weekend/holiday" })).toBeInTheDocument();
    expect(answer).toHaveTextContent("Weekend/Holiday: 0.4 min later on average");
    expect(answer).toHaveTextContent("Weekday 2.0 min / Weekend/Holiday 2.4 min");
    expect(answer).toHaveTextContent(
      "Average over the 12 listed routes observed enough on both day types, each weighted by its observations on both, the same on each side (Weekday: 20 days, 12,400 observations; Weekend/Holiday: one day, 3,100 observations).",
    );
  });

  it("names the weekday when the weekday runs later", () => {
    renderWithProviders(<CompareAnswerHeading summary={{ ...SUMMARY, weekday_avg_min: 3.15, weekend_avg_min: 2.1 }} />);
    expect(screen.getByTestId("compare-answer")).toHaveTextContent("Weekday: 1.1 min later on average");
  });

  it("states no gap when the two means print the same", () => {
    renderWithProviders(<CompareAnswerHeading summary={{ ...SUMMARY, weekday_avg_min: 1.12, weekend_avg_min: 1.08, routes: 1 }} />);
    const answer = screen.getByTestId("compare-answer");
    expect(answer).toHaveTextContent("No gap in average delay");
    expect(answer).toHaveTextContent("Average over the one listed route observed enough on both day types (");
  });
});

describe("CompareBreakdown", () => {
  it("counts the routes on each side and those with no gap, as plain text", () => {
    renderWithProviders(<CompareBreakdown summary={SUMMARY} rows={ROWS} />);
    const breakdown = screen.getByTestId("compare-breakdown");
    expect(within(breakdown).getByRole("heading", { level: 3, name: "Route by route (12 routes)" })).toBeInTheDocument();
    const items = within(breakdown).getAllByRole("listitem").map((li) => li.textContent);
    expect(items).toEqual(["Weekday later 3 routes", "Weekend/Holiday later 8 routes", "No gap 1 route"]);
    expect(within(breakdown).queryByRole("button")).toBeNull();
  });

  it("bridges to the route list when some route's gap is larger than the overall one", () => {
    renderWithProviders(<CompareBreakdown summary={SUMMARY} rows={ROWS} />);
    expect(screen.getByTestId("compare-breakdown")).toHaveTextContent("The overall gap is 0.4 min, but it reaches 1.3 min on some routes.");
  });

  it("says the overall gap is none when it prints as none, and still bridges", () => {
    renderWithProviders(<CompareBreakdown summary={{ ...SUMMARY, weekday_avg_min: 1.12, weekend_avg_min: 1.08 }} rows={ROWS} />);
    expect(screen.getByTestId("compare-breakdown")).toHaveTextContent("Overall there is no gap, but it reaches 1.3 min on some routes.");
  });

  it("has no bridge when no route's gap exceeds the overall one", () => {
    renderWithProviders(<CompareBreakdown summary={{ ...SUMMARY, weekday_avg_min: 3.6, weekend_avg_min: 2.3 }} rows={ROWS} />);
    expect(screen.getByTestId("compare-breakdown")).not.toHaveTextContent(/reaches/);
  });
});
