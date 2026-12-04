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
 * note before the agency's, then the one covering more of the window, then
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

/** The annotation's own name: a note's title, an alert's header, a holiday's
 *  name, or what an automatic kind marks with the figure it was judged on. */
function annotationName(a: Annotation, t: TFunction): string {
  switch (a.kind) {
    case "service_alert":
      return a.title ?? alertEnumLabel("effect", a.effect, t);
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

/** Kind, name and date(s), as the chart's hover reads them; a service alert
 *  also says its cause and effect. */
export function annotationHover(a: Annotation, t: TFunction): string {
  if (a.kind === "service_alert") {
    return t("annotations.hover_alert", {
      kind: t("annotations.kind.service_alert"),
      name: annotationName(a, t),
      cause: alertEnumLabel("cause", a.cause, t),
      effect: alertEnumLabel("effect", a.effect, t),
      dates: formatDateRange(a.start_date, a.end_date, { year: false }),
    });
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
