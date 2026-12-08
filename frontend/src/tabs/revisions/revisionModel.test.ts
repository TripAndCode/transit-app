import { describe, expect, it } from "vitest";
import type { TimetableRevision } from "../../api/types";
import { DEFAULT_REVISION_BAND, bandProblem, pickRevision, revisionWorkbookPath, serviceClock } from "./revisionModel";

function revision(first_day: string): TimetableRevision {
  const side = { version: "v", content: "abcd1234", first_day, last_day: first_day };
  return { first_day, before: side, after: side };
}

describe("serviceClock", () => {
  it("writes a departure after midnight past 24:00, as the timetable does", () => {
    expect(serviceClock(21 * 3600 + 10 * 60)).toBe("21:10");
    expect(serviceClock(24 * 3600 + 30 * 60)).toBe("24:30");
    expect(serviceClock(6 * 3600 + 5 * 60)).toBe("6:05");
  });

  it("shows a dash for a stop with no departure", () => {
    expect(serviceClock(null)).toBe("—");
  });
});

describe("pickRevision", () => {
  const list = [revision("2026-10-01"), revision("2026-04-01")];

  it("picks the revision `on` names", () => {
    expect(pickRevision(list, "2026-04-01")?.first_day).toBe("2026-04-01");
  });

  it("falls back to the newest for no `on` or one the list lacks", () => {
    expect(pickRevision(list, null)?.first_day).toBe("2026-10-01");
    expect(pickRevision(list, "2025-01-01")?.first_day).toBe("2026-10-01");
    expect(pickRevision([], null)).toBeNull();
  });
});

describe("revisionWorkbookPath", () => {
  it("asks for the workbook under the band the new gaps are read under", () => {
    expect(revisionWorkbookPath(9, "2026-04-01", { fromHour: 21, toHour: 23, gapMin: 90 })).toBe(
      "/api/9/timetable-revisions/diff?on=2026-04-01&format=xlsx&from_hour=21&to_hour=23&gap_min=90",
    );
  });

  it("leaves a band that asks nothing to the server's own", () => {
    expect(bandProblem({ fromHour: 10, toHour: 11, gapMin: 60 })).toBe("gap_too_long");
    expect(bandProblem({ fromHour: 16, toHour: 10, gapMin: 60 })).toBe("band_invalid");
    expect(bandProblem(DEFAULT_REVISION_BAND)).toBeNull();
    expect(revisionWorkbookPath(9, "2026-04-01", { fromHour: 10, toHour: 11, gapMin: 60 })).toBe(
      "/api/9/timetable-revisions/diff?on=2026-04-01&format=xlsx",
    );
  });
});
