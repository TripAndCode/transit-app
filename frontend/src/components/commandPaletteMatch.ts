/**
 * Pure scoring/filtering for the command palette's search box. No fuzzy
 * library dependency: a prefix match ranks highest, a plain substring next,
 * and an in-order (but not contiguous) subsequence match last — enough to
 * find "42" in "42 金沢港〜夕日寺" or "reports" in "分析" via a `sublabel`
 * of "analysis/ranking", without pulling in a scoring library for a single
 * search box.
 */

import { searchKey } from "../utils/searchText";

export type Searchable = {
  label: string;
  sublabel?: string;
  /** Search-only aliases, never shown. A keyword match ranks below any label
   *  or sublabel that contains the query, and above one that only holds its
   *  letters scattered. */
  keywords?: readonly string[];
};

const KEYWORD_PENALTY = 150;

/**
 * Score `target` against `query` (already trimmed, expected non-empty), or
 * `null` if `query` is not a subsequence of `target` at all. Higher is
 * better; a shorter target wins ties within the same match tier so a
 * precise, short label outranks a long one that merely contains the query.
 */
export function scoreMatch(query: string, target: string): number | null {
  return scoreKey(searchKey(query), target);
}

/** {@link scoreMatch} without the subsequence tier: `query` has to appear in
 *  `target` whole. For fields a query should not hit by scattered letters,
 *  such as a place name, where 「観光」 must not find 観音寺光町. */
export function scoreContains(query: string, target: string): number | null {
  return containsKey(searchKey(query), searchKey(target));
}

function containsKey(q: string, t: string): number | null {
  if (t.startsWith(q)) return 300 - t.length;
  const idx = t.indexOf(q);
  return idx >= 0 ? 200 - idx - t.length * 0.01 : null;
}

/** {@link scoreMatch} for a query already through `searchKey`. */
function scoreKey(q: string, target: string): number | null {
  const t = searchKey(target);
  const contained = containsKey(q, t);
  if (contained != null) return contained;

  let qi = 0;
  for (let ti = 0; ti < t.length && qi < q.length; ti++) {
    if (t[ti] === q[qi]) qi++;
  }
  if (qi < q.length) return null;
  return 100 - t.length;
}

/** Best score for an item across its label and optional sublabel. */
function bestScore(item: Searchable, queryKey: string): number | null {
  const labelScore = scoreKey(queryKey, item.label);
  const subScore = item.sublabel ? scoreKey(queryKey, item.sublabel) : null;
  let best = labelScore == null ? subScore : subScore == null ? labelScore : Math.max(labelScore, subScore);
  for (const keyword of item.keywords ?? []) {
    const s = scoreKey(queryKey, keyword);
    if (s != null && (best == null || s - KEYWORD_PENALTY > best)) best = s - KEYWORD_PENALTY;
  }
  return best;
}

/**
 * Filter and rank `items` by `query`. An empty (or whitespace-only) query
 * returns `items` unchanged, in their original order — the palette's
 * "browse everything" view before the user types anything.
 */
export function filterItems<T extends Searchable>(items: readonly T[], query: string): T[] {
  const q = searchKey(query);
  if (!q) return [...items];
  const scored: { item: T; score: number }[] = [];
  for (const item of items) {
    const score = bestScore(item, q);
    if (score != null) scored.push({ item, score });
  }
  scored.sort((a, b) => b.score - a.score);
  return scored.map((s) => s.item);
}
