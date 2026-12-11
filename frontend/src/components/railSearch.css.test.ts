import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { decl, ruleBody } from "../test/cssRules";

const css = readFileSync(resolve(__dirname, "./railSearch.css"), "utf8");

describe("railSearch.css", () => {
  it("draws the search as a pill that lifts on hover", () => {
    const pill = ruleBody(css, ".rail-search__pill {");
    expect(decl(pill, "border-radius")).toBe("999px");
    expect(decl(pill, "transition")).toBe("box-shadow var(--transition)");
    expect(decl(ruleBody(css, ".rail-search__pill:hover {"), "box-shadow")).toBe("var(--el-1)");
  });
});
