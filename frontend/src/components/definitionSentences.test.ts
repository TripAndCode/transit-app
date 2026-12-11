import { describe, it, expect } from "vitest";
import i18n from "../i18n";
import { dedupSentence, exclusionSentence } from "./definitionSentences";
import { formatDuration } from "../utils/format";

const t = i18n.t.bind(i18n);

describe("exclusionSentence", () => {
  it("states a whole-hour threshold in hours", () => {
    expect(exclusionSentence({ exclusion_threshold_sec: 7200 }, t)).toBe(
      t("definitionMeta.exclusion_hours", { count: 2 }),
    );
  });

  it("states any other threshold as a duration", () => {
    expect(exclusionSentence({ exclusion_threshold_sec: 5400 }, t)).toBe(
      t("definitionMeta.exclusion_limit", { limit: formatDuration(5400) }),
    );
  });
});

describe("dedupSentence", () => {
  it("words the rule the API names", () => {
    const sentence = dedupSentence({ dedup_rule: "latest_observation_per_stop_event" }, t);
    expect(sentence).toBe(t("definitionMeta.dedupRule.latest_observation_per_stop_event"));
    expect(sentence).not.toBe("latest_observation_per_stop_event");
  });

  it("shows a rule this build has no words for as the API sent it", () => {
    expect(dedupSentence({ dedup_rule: "some_future_rule" }, t)).toBe("some_future_rule");
  });
});
