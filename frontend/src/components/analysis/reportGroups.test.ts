import { describe, it, expect } from "vitest";
import { reportLabel, reportDescriptionKey } from "./reportGroups";
import { REPORT_TYPE_IDS } from "../../tabs/reportTypes";
import en from "../../i18n/locales/en.json";
import ja from "../../i18n/locales/ja.json";

describe("labels and descriptions", () => {
  const t = ((key: string) => key) as unknown as Parameters<typeof reportLabel>[0];

  it("falls back to the raw report type when there is no label for it", () => {
    expect(reportLabel(t, "ranking")).toBe("reports.type.ranking");
    expect(reportLabel(((k: string, o?: { defaultValue?: string }) => o?.defaultValue ?? k) as never, "mystery")).toBe(
      "mystery",
    );
  });

  it("has a one-line description in both languages for every known report type", () => {
    for (const type of REPORT_TYPE_IDS) {
      const key = reportDescriptionKey(type).replace("reports.desc.", "");
      expect(en.reports.desc, `en ${type}`).toHaveProperty(key);
      expect(ja.reports.desc, `ja ${type}`).toHaveProperty(key);
    }
  });
});
