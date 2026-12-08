"""The Routes screen's table (``route_table``) laid out for a workbook: its
header block, its columns, and the words heading them in Japanese or English.

Everything is read from the report's JSON response
(``api.routers.reports.ReportResponse`` dumped in JSON mode), so the workbook
and the screen state the same figures. A figure is a number or None; None is
unknown or withheld, which a file writes as an empty cell, never as 0. A
route's reference rate that is withheld is the reason in words, never a
number.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from pipeline.reports.columns import Column, FieldFn, Layout, columns_table, default_layout
from pipeline.reports.council_layout import (
    Cell,
    Sheet,
    Trusted,
    capped,
    definitions_sheet,
    jst_text,
    scope_text,
)
from pipeline.reports.council_layout import label as council_label
from pipeline.reports.definition import DefinitionMeta

_LABELS: dict[tuple[str, str], str] = {
    ("title", "ja"): "系統別の遅延と定時率",
    ("title", "en"): "Delay and on-time rate by route",
    ("sheet_routes", "ja"): "系統",
    ("sheet_routes", "en"): "routes",
    ("sort", "ja"): "並び順",
    ("sort", "en"): "Sorted by",
    ("sort_value", "ja"): "{figure}（{order}）",
    ("sort_value", "en"): "{figure} ({order})",
    ("sort_avg", "ja"): "平均遅延",
    ("sort_avg", "en"): "average delay",
    ("sort_on_time", "ja"): "定時率",
    ("sort_on_time", "en"): "on-time rate",
    ("sort_late5_share", "ja"): "5分超の割合",
    ("sort_late5_share", "en"): "share over 5 min late",
    ("sort_late5_count", "ja"): "5分超回数",
    ("sort_late5_count", "en"): "departures over 5 min late",
    ("order_worst", "ja"): "注意が必要な系統から",
    ("order_worst", "en"): "routes needing attention first",
    ("order_best", "ja"): "良い系統から",
    ("order_best", "en"): "best routes first",
    ("floor", "ja"): "一覧に載せる系統",
    ("floor", "en"): "Routes listed",
    ("floor_value", "ja"): "観測{min_samples}回以上の系統",
    ("floor_value", "en"): "routes with at least {min_samples} observations",
    ("rows", "ja"): "載せた系統数",
    ("rows", "en"): "Routes in this file",
    ("rows_value", "ja"): "{shown}系統（条件に合う{total}系統のうち）",
    ("rows_value", "en"): "{shown} of the {total} routes the filter selects",
    ("retired", "ja"): "除いた系統（現在の時刻表にない）",
    ("retired", "en"): "Routes left out (not in the current timetable)",
    ("zero_delay", "ja"): "除いた系統（遅延がすべて0秒）",
    ("zero_delay", "en"): "Routes left out (every delay reads 0 s)",
    ("retired_kept", "ja"): "含めた系統（現在の時刻表にない）",
    ("retired_kept", "en"): "Routes included though not in the current timetable",
    ("zero_delay_kept", "ja"): "含めた系統（遅延がすべて0秒）",
    ("zero_delay_kept", "en"): "Routes included though every delay reads 0 s",
    ("reference", "ja"): "参照期間",
    ("reference", "en"): "Reference period",
    ("reference_value", "ja"): "{window_from} 〜 {window_to}（{days}日間）",
    ("reference_value", "en"): "{window_from} to {window_to} ({days} days)",
    ("route_code", "ja"): "系統コード",
    ("route_code", "en"): "Route code",
    ("avg_delay_min", "ja"): "平均遅延(分)",
    ("avg_delay_min", "en"): "Average delay (min)",
    ("on_time_pct", "ja"): "定時率(%)",
    ("on_time_pct", "en"): "On-time rate (%)",
    ("late5_pct", "ja"): "5分超の割合(%)",
    ("late5_pct", "en"): "Share over 5 min late (%)",
    ("late5_count", "ja"): "5分超回数",
    ("late5_count", "en"): "Departures over 5 min late",
    ("observations", "ja"): "観測数",
    ("observations", "en"): "Observations",
    ("early_pct", "ja"): "早発率(%)",
    ("early_pct", "en"): "Early-departure rate (%)",
    ("low_confidence", "ja"): "誤差大",
    ("low_confidence", "en"): "Wide interval",
    ("margin_pp", "ja"): "誤差(±ポイント)",
    ("margin_pp", "en"): "Margin (± points)",
    ("reference_on_time_pct", "ja"): "参照期間の定時率(%)",
    ("reference_on_time_pct", "en"): "Reference on-time rate (%)",
    ("reference_avg_delay_min", "ja"): "参照期間の平均遅延(分)",
    ("reference_avg_delay_min", "en"): "Reference average delay (min)",
    ("reference_reason", "ja"): "参照期間の値を示さない理由",
    ("reference_reason", "en"): "Why no reference figure",
    ("mark_low_confidence", "ja"): "誤差大",
    ("mark_low_confidence", "en"): "wide interval",
    ("reason_no_data", "ja"): "観測なし",
    ("reason_no_data", "en"): "no observations",
    ("reason_insufficient_days", "ja"): "データのある日が{days_collected}日で、必要な{min_days}日に満たない",
    ("reason_insufficient_days", "en"): "data on {days_collected} days, under the {min_days} needed",
    ("reason_insufficient_samples", "ja"): "観測が{samples}回で、必要な{min_samples}回に満たない",
    ("reason_insufficient_samples", "en"): "{samples} observations, under the {min_samples} needed",
    ("reason_not_aggregated", "ja"): "集計のない条件のため比べない",
    ("reason_not_aggregated", "en"): "not compared: no aggregate answers this filter",
    ("note_low_confidence", "ja"): (
        "誤差大は、定時率の95%信頼区間が広く、割合をそのまま比べられない系統です。誤差はその区間の半分の幅です。"
    ),
    ("note_low_confidence", "en"): (
        "A wide interval marks a route whose on-time rate has a 95% interval too wide to compare as it is; "
        "the margin is half that interval's width."
    ),
    ("note_reference", "ja"): (
        "参照期間の値は、対象期間の直前の期間の同じ条件・同じ定時の基準での値です。示さない系統は、その理由を載せています。"
    ),
    ("note_reference", "en"): (
        "A reference figure is the route's figure over the days before the period, under the same filter and "
        "on-time window. A route without one states why."
    ),
}


def label(key: str, locale: str, **values: Any) -> str:
    text = _LABELS[(key, "en" if locale == "en" else "ja")]
    return text.format(**values) if values else text


def _number(value: Any) -> int | float | None:
    """A figure of the JSON response as a number: a Decimal arrives as its
    text."""
    if value is None or isinstance(value, int | float):
        return value
    if isinstance(value, str | Decimal):
        return float(value)
    raise TypeError(f"not a figure: {value!r}")


@dataclass(frozen=True)
class RouteRow:
    """One route's row of the response and its reference entry, None when the
    response carries no reference."""

    cells: Sequence[Any]
    reference: dict[str, Any] | None
    window: dict[str, Any] | None


def _reference_reason(row: RouteRow, locale: str) -> Cell:
    if row.reference is None or row.window is None or row.reference["reason"] is None:
        return None
    return label(
        f"reason_{row.reference['reason']}",
        locale,
        days_collected=row.window["days_collected"],
        min_days=row.window["min_days"],
        samples=row.reference["samples"],
        min_samples=row.window["min_samples"],
    )


def _reference_figure(name: str):
    def cell(row: RouteRow, _locale: str) -> Cell:
        if row.reference is None or row.reference["reason"] is not None:
            return None
        return _number(row.reference[name])

    return cell


def _column(index: int) -> FieldFn:
    return lambda row, _loc: _number(row.cells[index])


#: Every field a route table's column can name, from one route's row
#: (:class:`RouteRow`): the response row's
#: ``(route_code, avg_min, on_time_pct, late5_pct, late5_count, samples,
#: early_pct, low_confidence, margin_pp)`` and its reference.
FIELDS: dict[str, FieldFn] = {
    "route_code": lambda row, _loc: row.cells[0],
    "avg_delay_min": _column(1),
    "on_time_pct": _column(2),
    "late5_pct": _column(3),
    "late5_count": _column(4),
    "observations": _column(5),
    "early_pct": _column(6),
    "low_confidence": lambda row, loc: label("mark_low_confidence", loc) if row.cells[7] else None,
    "margin_pp": _column(8),
    "reference_on_time_pct": _reference_figure("on_time_pct"),
    "reference_avg_delay_min": _reference_figure("avg_min"),
    "reference_reason": _reference_reason,
}

#: The table's own columns: the screen's, then each route's reference.
DEFAULT_LAYOUT: Layout = default_layout("routes", (Column(key, label(key, "ja"), label(key, "en")) for key in FIELDS))


@dataclass(frozen=True)
class RouteTableDocument:
    header: list[tuple[str, Cell]]
    sheets: list[Sheet]
    file_stem: str


def route_table_document(
    report: dict[str, Any],
    *,
    agency_name: str,
    credit: str | None,
    min_samples: int,
    include_retired: bool,
    include_zero_delay: bool,
    locale: str,
    layout: Layout = DEFAULT_LAYOUT,
) -> RouteTableDocument:
    """The route table *report* (its JSON response) laid out in *locale* in
    *layout*'s columns; *min_samples* is the observation floor its rows were
    listed under, and *include_retired* / *include_zero_delay* whether the
    routes those reasons hold were kept in the list rather than left out."""
    locale = "en" if locale == "en" else "ja"
    definition = DefinitionMeta.model_validate(report["definition"])
    ctx = report.get("ctx") or {}
    window = report.get("reference")
    header: list[tuple[str, Cell]] = [
        (council_label("document", locale), label("title", locale)),
        (council_label("agency", locale), agency_name),
        (
            council_label("period", locale),
            council_label("period_value", locale, from_date=ctx.get("from"), to_date=ctx.get("to")),
        ),
        (council_label("scope", locale), scope_text(ctx, report.get("scope_applied") or {}, locale)),
        (
            label("sort", locale),
            label(
                "sort_value",
                locale,
                figure=label(f"sort_{report['sort']}", locale),
                order=label(f"order_{report['order']}", locale),
            ),
        ),
        (label("floor", locale), label("floor_value", locale, min_samples=min_samples)),
        (
            label("rows", locale),
            label("rows_value", locale, shown=len(report["rows"]), total=report.get("rows_total")),
        ),
        (label("retired_kept" if include_retired else "retired", locale), report.get("retired_rows")),
        (label("zero_delay_kept" if include_zero_delay else "zero_delay", locale), report.get("zero_delay_rows")),
    ]
    if window is not None:
        header.append((label("reference", locale), label("reference_value", locale, **window)))
    header += [
        (council_label("method_version", locale), Trusted(definition.method_version)),
        (council_label("rendered_at", locale), jst_text(report.get("rendered_at"))),
    ]
    if credit is not None:
        header.append((council_label("credit", locale), credit))
    header += layout.header_rows(locale)

    routes = window["routes"] if window is not None else {}
    rows = [RouteRow(cells, routes.get(cells[0]), window) for cells in report["rows"]]
    notes = [council_label("blank_is_unknown", locale), label("note_low_confidence", locale)]
    if window is not None:
        notes.append(label("note_reference", locale))
    notes += layout.notes(locale)
    table = capped(columns_table(layout, FIELDS, rows, locale, notes=notes), locale)
    return RouteTableDocument(
        header=header,
        sheets=[Sheet(label("sheet_routes", locale), [table]), definitions_sheet(definition, locale)],
        file_stem=layout.stem(f"route_table_{ctx.get('from')}_{ctx.get('to')}"),
    )
