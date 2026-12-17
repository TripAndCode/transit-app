import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, it, expect } from "vitest";

const css = readFileSync(resolve(__dirname, "./PublicTopBar.css"), "utf-8").replace(/\/\*[\s\S]*?\*\//g, "");

/** The declarations of the first top-level rule whose selector is exactly `selector`. */
function rule(selector: string): string {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = new RegExp(`(?:^|\\})\\s*${escaped}\\s*\\{([^}]*)\\}`).exec(css);
  if (match == null) throw new Error(`no rule for ${selector}`);
  return match[1];
}

describe("PublicTopBar.css", () => {
  it.each([".public-bar__brand", ".public-bar__nav a", ".public-bar .language-toggle__options button", ".public-bar__choose"])(
    "keeps %s at least 44px tall, the touch-target floor, whatever the shared control height",
    (selector) => {
      expect(rule(selector)).toMatch(/min-height:\s*44px;/);
    },
  );
});
