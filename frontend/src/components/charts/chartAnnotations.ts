import { useSyncExternalStore } from "react";
import type { TFunction } from "i18next";
import type { Annotation, AnnotationKind } from "../../api/types";
import { readStorage, writeStorage } from "../../utils/safeStorage";
import { formatDateRange } from "../../utils/format";

/** Display order, and the tie-break when two annotations explain a day
 *  equally: a typed note says the most. The backend's `KIND_ORDER`, held
 *  equal by tests/unit/test_annotation_rules.py. */
export const ANNOTATION_KINDS: readonly AnnotationKind[] = [
  "note",
  "service_alert",
  "timetable_version",
  "holiday",
  "weather_extreme",
  "feed_outage",
  "live_sampled_day",
];

const DAY_MS = 86_400_000;

function dayNumber(iso: string): number {
  return Math.floor(Date.parse(`${iso.slice(0, 10)}T00:00:00Z`) / DAY_MS);
}

/** How many days of [from, to] the annotation covers, both ends inclusive; 0
 *  when it misses the window. */
export function overlapDays(a: Annotation, from: string, to: string): number {
  const lo = Math.max(dayNumber(a.start_date), dayNumber(from));
  const hi = Math.min(dayNumber(a.end_date), dayNumber(to));
  return hi >= lo ? hi - lo + 1 : 0;
}

/**
 * The annotations that overlap [from, to], most explanatory first: a route's
 * note or alert before the agency's, then the one covering more of the window, then
 * the narrower one (a one-day event says more about a day than a month-long
 * period), then by kind and start date. Deterministic: the same annotations
 * always name the same way.
 */
export function explainingAnnotations(annotations: readonly Annotation[], from: string, to: string): Annotation[] {
  const span = (a: Annotation) => dayNumber(a.end_date) - dayNumber(a.start_date);
  return annotations
    .map((a) => ({ a, overlap: overlapDays(a, from, to) }))
    .filter(({ overlap }) => overlap > 0)
    .sort(
      (x, y) =>
        (x.a.scope === "route" ? 0 : 1) - (y.a.scope === "route" ? 0 : 1) ||
        y.overlap - x.overlap ||
        span(x.a) - span(y.a) ||
        ANNOTATION_KINDS.indexOf(x.a.kind) - ANNOTATION_KINDS.indexOf(y.a.kind) ||
        x.a.start_date.localeCompare(y.a.start_date) ||
        (x.a.title ?? "").localeCompare(y.a.title ?? ""),
    )
    .map(({ a }) => a);
}

/** A GTFS-RT Cause or Effect enum name as words; a value this build has no
 *  label for reads as unknown. */
function alertEnumLabel(group: "cause" | "effect", value: string | null, t: TFunction): string {
  const fallback = group === "cause" ? "UNKNOWN_CAUSE" : "UNKNOWN_EFFECT";
  return t(`annotations.alert_${group}.${value ?? fallback}`, {
    defaultValue: t(`annotations.alert_${group}.${fallback}`),
  });
}

/** How much of an alert's description a name carries, and how much its hover
 *  shows: a name sits inside a sentence, a hover line beside the chart. */
const ALERT_NAME_CHARS = 60;
const ALERT_BODY_CHARS = 120;

/** The user-perceived characters of *text*, so a cut never splits a
 *  surrogate pair (𠮷) or separates a letter from its combining mark (か and a
 *  combining dakuten). Code points where Intl.Segmenter is missing. */
function graphemes(text: string): string[] {
  if (typeof Intl.Segmenter !== "function") return Array.from(text);
  return Array.from(new Intl.Segmenter(undefined, { granularity: "grapheme" }).segment(text), (s) => s.segment);
}

function cut(text: string, chars: number): string {
  const parts = graphemes(text);
  return parts.length <= chars ? text : `${parts.slice(0, chars - 1).join("")}…`;
}

/** Whether a cause or effect says nothing about what happened. */
function unstated(value: string | null): boolean {
  return value == null || value.startsWith("UNKNOWN_") || value.startsWith("OTHER_");
}

/** An alert's header, or what its effect is when it has none. */
function alertHeader(a: Annotation, t: TFunction): string {
  return a.title ?? alertEnumLabel("effect", a.effect, t);
}

/** An alert's name. Its header, unless the header is missing, or the alert
 *  states neither cause nor effect: then the header is a category label
 *  (お知らせ, "Notice") that every alert of the feed shares, and only the
 *  description says what happened, so the description names it. */
function alertName(a: Annotation, t: TFunction): string {
  if (a.body && (!a.title || (unstated(a.cause) && unstated(a.effect)))) return cut(a.body, ALERT_NAME_CHARS);
  return alertHeader(a, t);
}

/** The annotation's own name: a note's title, an alert's header or
 *  description (alertName), a holiday's name, or what an automatic kind marks
 *  with the figure it was judged on. */
function annotationName(a: Annotation, t: TFunction): string {
  switch (a.kind) {
    case "service_alert":
      return alertName(a, t);
    case "note":
    case "holiday":
      return a.title ?? t(`annotations.kind.${a.kind}`);
    case "timetable_version":
      return a.title ? t("annotations.name.timetable_version", { version: a.title }) : t("annotations.kind.timetable_version");
    case "weather_extreme":
      return a.value != null ? t("annotations.name.weather_extreme", { mm: a.value }) : t("annotations.kind.weather_extreme");
    case "feed_outage":
      // Floored, so a day just under the threshold never prints as the threshold itself.
      return a.value != null ? t("annotations.name.feed_outage", { pct: Math.floor(a.value) }) : t("annotations.kind.feed_outage");
    case "live_sampled_day":
      return t("annotations.kind.live_sampled_day");
  }
}

/** Kind, name and date(s), as the chart's hover reads them. A service alert
 *  gives its header, the start of its description, and its cause and effect,
 *  so two notices under one generic header read apart. */
export function annotationHover(a: Annotation, t: TFunction): string {
  if (a.kind === "service_alert") {
    const values = {
      kind: t("annotations.kind.service_alert"),
      name: alertHeader(a, t),
      cause: alertEnumLabel("cause", a.cause, t),
      effect: alertEnumLabel("effect", a.effect, t),
      dates: formatDateRange(a.start_date, a.end_date, { year: false }),
    };
    return a.body
      ? t("annotations.hover_alert", { ...values, body: cut(a.body, ALERT_BODY_CHARS) })
      : t("annotations.hover_alert_no_body", values);
  }
  return t("annotations.hover", {
    kind: t(`annotations.kind.${a.kind}`),
    name: annotationName(a, t),
    dates: formatDateRange(a.start_date, a.end_date, { year: false }),
  });
}

/** How many names a sentence lists before it stops: past two, a clause stops
 *  explaining the day and starts listing the calendar. */
const NAMED_MAX = 2;

/** The names of the annotations explaining [from, to], most explanatory
 *  first, joined for a sentence; null when none overlaps. */
export function explanationNames(
  annotations: readonly Annotation[],
  from: string,
  to: string,
  t: TFunction,
): string | null {
  const named = explainingAnnotations(annotations, from, to).slice(0, NAMED_MAX);
  if (named.length === 0) return null;
  return named.map((a) => annotationName(a, t)).join(t("common.list_separator"));
}

const HIDDEN_KEY = "transit.annotationKindsHidden";

const listeners = new Set<() => void>();
let cached: ReadonlySet<AnnotationKind> | null = null;

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function parseHidden(raw: string | null): ReadonlySet<AnnotationKind> {
  if (!raw) return new Set();
  return new Set(raw.split(",").filter((k): k is AnnotationKind => (ANNOTATION_KINDS as readonly string[]).includes(k)));
}

/** The kinds this browser has switched off; none until it switches one. A
 *  refused or unreadable store reads as none switched off. */
export function readHiddenKinds(): ReadonlySet<AnnotationKind> {
  cached ??= parseHidden(readStorage("localStorage", HIDDEN_KEY));
  return cached;
}

export function setKindHidden(kind: AnnotationKind, hidden: boolean): void {
  const next = new Set(readHiddenKinds());
  if (hidden) next.add(kind);
  else next.delete(kind);
  cached = next;
  writeStorage("localStorage", HIDDEN_KEY, ANNOTATION_KINDS.filter((k) => next.has(k)).join(","));
  for (const listener of listeners) listener();
}

const NONE_HIDDEN: ReadonlySet<AnnotationKind> = new Set();

/** The switched-off kinds, shared by every chart on the page. */
export function useHiddenAnnotationKinds(): [ReadonlySet<AnnotationKind>, (kind: AnnotationKind, hidden: boolean) => void] {
  return [useSyncExternalStore(subscribe, readHiddenKinds, () => NONE_HIDDEN), setKindHidden];
}

/** Test-only: forgets the cached setting, so the next read goes to storage. */
export function resetHiddenKindsForTests(): void {
  cached = null;
}
