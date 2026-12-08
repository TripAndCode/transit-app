"""An annotation in words, for a file the server writes: the same kind label,
name and hover sentence a chart gives it (``annotationHover`` in
``frontend/src/components/charts/chartAnnotations.ts``), read from the
frontend's ``annotations`` locale block, so a CSV and the chart beside it name
a day the same way.
"""

import math
import re
from typing import Any

from pipeline.frontend_locales import locale_block
from pipeline.reports.annotations import FEED_GAP_SHARE, HEAVY_RAIN_PRECIP_MM, Annotation, AnnotationKind
from pipeline.service_alerts import HEADER_MAX, plain_text

_TEXT: dict[str, dict[str, Any]] = locale_block("annotations")

#: How much of an alert's description a name carries, and how much its line
#: shows: the frontend's ALERT_NAME_CHARS and ALERT_BODY_CHARS.
ALERT_NAME_CHARS = 60
ALERT_BODY_CHARS = 120
#: Every stored title fits (an alert's header is cut to this at ingest, a
#: note's title is shorter), so a title passes through plain_text only to be
#: put on one line: a note's title may hold a line break.
_TITLE_CHARS = HEADER_MAX

_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


def _text(locale: str) -> dict[str, Any]:
    return _TEXT.get(locale, _TEXT["ja"])


def _fill(template: str, **values: str) -> str:
    """*template*'s i18next ``{{key}}`` placeholders filled from *values*."""
    return _PLACEHOLDER.sub(lambda m: values[m.group(1)], template)


def _number(value: float) -> str:
    """*value* as JavaScript prints a number: 20.0 as ``20``, 20.5 as ``20.5``."""
    value = float(value)
    return str(int(value)) if value.is_integer() else str(value)


def kind_label(kind: AnnotationKind, locale: str) -> str:
    return _text(locale)["kind"][kind]


def _enum_label(group: str, value: str | None, locale: str) -> str:
    """A GTFS-RT Cause or Effect enum name as words; a value without a label
    reads as unknown."""
    labels = _text(locale)[f"alert_{group}"]
    fallback = "UNKNOWN_CAUSE" if group == "cause" else "UNKNOWN_EFFECT"
    return labels.get(value or fallback, labels[fallback])


def _unstated(value: str | None) -> bool:
    return value is None or value.startswith(("UNKNOWN_", "OTHER_"))


def _alert_header(a: Annotation, locale: str) -> str:
    return plain_text(a.title, _TITLE_CHARS) if a.title else _enum_label("effect", a.effect, locale)


def annotation_name(a: Annotation, locale: str) -> str:
    """The annotation's own name, as the chart's ``annotationName`` gives it:
    a note's title, an alert's header or (when the header says nothing of its
    own) the start of its description, a holiday's name, or an automatic kind
    with the figure it was judged on."""
    text = _text(locale)
    match a.kind:
        case "service_alert":
            if a.body and (not a.title or (_unstated(a.cause) and _unstated(a.effect))):
                return plain_text(a.body, ALERT_NAME_CHARS)
            return _alert_header(a, locale)
        case "note" | "holiday":
            return plain_text(a.title, _TITLE_CHARS) if a.title else kind_label(a.kind, locale)
        case "timetable_version":
            return _fill(text["name"]["timetable_version"], version=a.title) if a.title else kind_label(a.kind, locale)
        case "weather_extreme":
            if a.value is None:
                return kind_label(a.kind, locale)
            return _fill(text["name"]["weather_extreme"], mm=_number(a.value))
        case "feed_outage":
            # Floored, so a day just under the threshold never prints as the threshold itself.
            if a.value is None:
                return kind_label(a.kind, locale)
            return _fill(text["name"]["feed_outage"], pct=str(math.floor(a.value)))
        case "live_sampled_day":
            return kind_label(a.kind, locale)


def annotation_line(a: Annotation, dates: str, locale: str) -> str:
    """Kind, name and *dates*, as the chart's hover reads them; a service
    alert also gives the start of its description and its cause and effect."""
    text = _text(locale)
    if a.kind == "service_alert":
        values = {
            "kind": kind_label(a.kind, locale),
            "name": _alert_header(a, locale),
            "cause": _enum_label("cause", a.cause, locale),
            "effect": _enum_label("effect", a.effect, locale),
            "dates": dates,
        }
        if a.body:
            return _fill(text["hover_alert"], **values, body=plain_text(a.body, ALERT_BODY_CHARS))
        return _fill(text["hover_alert_no_body"], **values)
    return _fill(text["hover"], kind=kind_label(a.kind, locale), name=annotation_name(a, locale), dates=dates)


def rule_text(kind: AnnotationKind, locale: str) -> str:
    """What makes a day an annotation of *kind*, the chart's legend wording."""
    rule = _text(locale)["rule"][kind]
    if kind == "weather_extreme":
        return _fill(rule, mm=_number(HEAVY_RAIN_PRECIP_MM))
    if kind == "feed_outage":
        return _fill(rule, pct=str(round(FEED_GAP_SHARE * 100)))
    return rule
