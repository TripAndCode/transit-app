"""The council report's layout in a workbook and a slide deck: which sheets
and slides there are, what each row and column holds, and the words heading
them in Japanese or English.

This module is the one place that maps the report onto an office file's
cells, so a council's own layout (様式) changes here and nowhere else. It
writes no file: :mod:`api.office_files` turns a :class:`CouncilDocument` into
xlsx or pptx bytes.

Everything is read from the council report's JSON response
(``api.routers.reports.ReportResponse`` dumped in JSON mode), which is also
what a snapshot freezes, so a live export and a snapshot's export are laid out
by the same code from the same shape. The headline and the caveats come from
the response's ``text``, split as the screen splits it: a snapshot keeps the
freshness, filter and quality caveats only there.

A figure is a number or None. None is a figure that is unknown or withheld,
which a file writes as an empty cell, never as 0.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from pipeline.query.formatter import (
    CORRIDOR_OBSERVED_AVG_DELAY,
    CORRIDOR_OBSERVED_COVERAGE,
    CORRIDOR_OBSERVED_DEPARTURES,
    CORRIDOR_OBSERVED_NAME,
    CORRIDOR_OBSERVED_ON_TIME,
    CORRIDOR_OBSERVED_PLACE,
    council_comparison_lines,
    council_comparison_reason,
    council_corridor_tables,
)
from pipeline.reports.definition import (
    METHODOLOGY_URLS,
    DefinitionMeta,
    duration_text,
    preset_name,
    value_basis_text,
)
from pipeline.reports.rankings import _round1

_JST = ZoneInfo("Asia/Tokyo")

#: A text line the server marks as a footnote (``formatter._footnote``).
_FOOTNOTE = re.compile(r"^(※|\* )")


class Trusted(str):
    """Text the server mints itself (a method version, a snapshot id), which
    a file writes exactly as it is: the formula rule for feed and admin text
    would quote an id that happens to start with "-"."""


Cell = str | int | float | None

# The words of the layout, keyed by (key, locale) like the other server-side
# template tables, so a missing language fails tests/unit/test_locale_table_parity.py.
_LABELS: dict[tuple[str, str], str] = {
    ("title", "ja"): "協議会向け報告",
    ("title", "en"): "Council report",
    ("document", "ja"): "資料",
    ("document", "en"): "Document",
    ("agency", "ja"): "事業者",
    ("agency", "en"): "Operator",
    ("period", "ja"): "対象期間",
    ("period", "en"): "Period",
    ("period_value", "ja"): "{from_date} 〜 {to_date}",
    ("period_value", "en"): "{from_date} to {to_date}",
    ("scope", "ja"): "絞り込み",
    ("scope", "en"): "Filter",
    ("scope_none", "ja"): "なし",
    ("scope_none", "en"): "none",
    ("method_version", "ja"): "算出方法",
    ("method_version", "en"): "Method version",
    ("snapshot_id", "ja"): "スナップショットID",
    ("snapshot_id", "en"): "Snapshot ID",
    ("snapshot_created", "ja"): "スナップショット作成日時",
    ("snapshot_created", "en"): "Snapshot taken",
    ("rendered_at", "ja"): "集計結果の作成日時",
    ("rendered_at", "en"): "Figures computed",
    ("credit", "ja"): "データ出典",
    ("credit", "en"): "Data source",
    ("headline", "ja"): "概要",
    ("headline", "en"): "Summary",
    ("figure", "ja"): "指標",
    ("figure", "en"): "Figure",
    ("value", "ja"): "値",
    ("value", "en"): "Value",
    ("unit", "ja"): "単位",
    ("unit", "en"): "Unit",
    ("notes", "ja"): "注記",
    ("notes", "en"): "Notes",
    ("blank_is_unknown", "ja"): "空欄は不明または非表示の値で、0ではありません。",
    ("blank_is_unknown", "en"): "A blank cell is a figure that is unknown or withheld, not zero.",
    ("on_time", "ja"): "定時率",
    ("on_time", "en"): "On time",
    ("early", "ja"): "早発率（{early}を超える早発）",
    ("early", "en"): "Early departures (more than {early} early)",
    ("avg_delay", "ja"): "平均遅延",
    ("avg_delay", "en"): "Mean delay",
    ("observations", "ja"): "観測数",
    ("observations", "en"): "Observations",
    ("planned", "ja"): "計画便数",
    ("planned", "en"): "Planned trips",
    ("executed", "ja"): "運行便数",
    ("executed", "en"): "Trips run",
    ("delivered", "ja"): "運行率",
    ("delivered", "en"): "Service delivered",
    ("covered_days", "ja"): "計画のある日数",
    ("covered_days", "en"): "Days with a plan",
    ("window_days", "ja"): "期間の日数",
    ("window_days", "en"): "Days in the period",
    ("comparable", "ja"): "他事業者と比較できる",
    ("comparable", "en"): "Comparable with other operators",
    ("unit_pct", "ja"): "%",
    ("unit_pct", "en"): "%",
    ("unit_min", "ja"): "分",
    ("unit_min", "en"): "min",
    ("unit_count", "ja"): "件",
    ("unit_count", "en"): "count",
    ("unit_trips", "ja"): "便",
    ("unit_trips", "en"): "trips",
    ("unit_days", "ja"): "日",
    ("unit_days", "en"): "days",
    ("unit_sec", "ja"): "秒",
    ("unit_sec", "en"): "s",
    ("yes", "ja"): "はい",
    ("yes", "en"): "yes",
    ("no", "ja"): "いいえ",
    ("no", "en"): "no",
    ("corridors_title", "ja"): "路線軸",
    ("corridors_title", "en"): "Corridors",
    ("corridors_absent", "ja"): "この報告には路線軸の節がありません。",
    ("corridors_absent", "en"): "This report has no corridor section.",
    ("definitions_title", "ja"): "定義",
    ("definitions_title", "en"): "Definitions",
    ("source", "ja"): "集計元",
    ("source", "en"): "Computed from",
    ("source_aggregates", "ja"): "集計表",
    ("source_aggregates", "en"): "aggregates",
    ("source_live", "ja"): "観測データの直接集計",
    ("source_live", "en"): "a live scan of the observations",
    ("built_at", "ja"): "集計日時",
    ("built_at", "en"): "Aggregates built",
    ("built_live", "ja"): "対象外（ライブ集計）",
    ("built_live", "en"): "not applicable (live scan)",
    ("built_unknown", "ja"): "不明",
    ("built_unknown", "en"): "unknown",
    ("value_basis", "ja"): "値の根拠",
    ("value_basis", "en"): "Value basis",
    ("preset", "ja"): "定時の基準",
    ("preset", "en"): "On-time preset",
    ("early_tolerance", "ja"): "早着許容",
    ("early_tolerance", "en"): "Early tolerance",
    ("early_any", "ja"): "制限なし（早発も定時）",
    ("early_any", "en"): "no limit (early departures count as on time)",
    ("late_tolerance", "ja"): "遅延許容",
    ("late_tolerance", "en"): "Late tolerance",
    ("early_departure", "ja"): "早発率の基準",
    ("early_departure", "en"): "Early-departure threshold",
    ("exclusion", "ja"): "除外基準（遅延の絶対値がこれを超える観測を除外）",
    ("exclusion", "en"): "Exclusion threshold (observations with a larger absolute delay are left out)",
    ("methodology", "ja"): "算出方法の説明",
    ("methodology", "en"): "Methodology",
    ("timetables", "ja"): "時刻表",
    ("timetables", "en"): "Timetables",
    ("timetables_unknown", "ja"): "時刻表の記録を読めませんでした。",
    ("timetables_unknown", "en"): "The timetables in force were not recorded.",
    ("agency_id", "ja"): "事業者ID",
    ("agency_id", "en"): "Operator ID",
    ("timetable_name", "ja"): "時刻表",
    ("timetable_name", "en"): "Timetable",
    ("timetable_none", "ja"): "記録なし",
    ("timetable_none", "en"): "none recorded",
    ("fetched_on", "ja"): "取得日",
    ("fetched_on", "en"): "Fetched",
    ("days", "ja"): "日数",
    ("days", "en"): "Days",
    ("content_hash", "ja"): "内容ハッシュ",
    ("content_hash", "en"): "Content hash",
    ("source_mix", "ja"): "観測データの取得元",
    ("source_mix", "en"): "Where the observations came from",
    ("archive_days", "ja"): "アーカイブの日数",
    ("archive_days", "en"): "Archive days",
    ("live_days", "ja"): "ライブの日数",
    ("live_days", "en"): "Live days",
    ("none_days", "ja"): "記録なしの日数",
    ("none_days", "en"): "Days with none recorded",
    ("pre_floor", "ja"): "保存期間を過ぎた日の算出方法",
    ("pre_floor", "en"): "Method of the dates past retention",
    ("from", "ja"): "開始日",
    ("from", "en"): "From",
    ("to", "ja"): "終了日",
    ("to", "en"): "To",
    ("comparability_title", "ja"): "他事業者との比較可能性",
    ("comparability_title", "en"): "Comparability with other operators",
    ("comparability_none", "ja"): "事業者一覧がこの期間の判定をまだ持たないため、判定はありません。",
    ("comparability_none", "en"): "No verdict: the operators board holds none for this period yet.",
    ("reason_code", "ja"): "比較できない理由（コード）",
    ("reason_code", "en"): "Why not comparable (code)",
    ("reason", "ja"): "比較できない理由",
    ("reason", "en"): "Why not comparable",
    ("coverage_pct", "ja"): "観測カバー率",
    ("coverage_pct", "en"): "Observation coverage",
    ("observed_trips", "ja"): "観測した便数",
    ("observed_trips", "en"): "Trips observed",
    ("coverage_planned_trips", "ja"): "カバー率の分母となる計画便数",
    ("coverage_planned_trips", "en"): "Planned trips the coverage is measured against",
    ("ci_low", "ja"): "定時率95%信頼区間下限",
    ("ci_low", "en"): "On time, 95% interval low",
    ("ci_high", "ja"): "定時率95%信頼区間上限",
    ("ci_high", "en"): "On time, 95% interval high",
    ("clamp_pct", "ja"): "異常値として除外した割合",
    ("clamp_pct", "en"): "Readings excluded as implausible",
    ("delivered_missing", "ja"): "運行率がない理由（コード）",
    ("delivered_missing", "en"): "Why there is no service-delivered rate (code)",
    ("min_coverage", "ja"): "判定の基準: 観測カバー率の下限",
    ("min_coverage", "en"): "Threshold: minimum observation coverage",
    ("max_ci", "ja"): "判定の基準: 信頼区間の半幅の上限",
    ("max_ci", "en"): "Threshold: maximum interval half-width",
    ("max_clamp", "ja"): "判定の基準: 除外割合の上限",
    ("max_clamp", "en"): "Threshold: maximum share excluded",
    ("unit_pt", "ja"): "ポイント",
    ("unit_pt", "en"): "points",
    ("rows_capped", "ja"): "{total}行のうち先頭{shown}行を載せています。",
    ("rows_capped", "en"): "The first {shown} of {total} rows are shown.",
    ("slide_corridors", "ja"): "路線軸ごとのこの事業者の実績",
    ("slide_corridors", "en"): "This operator's figures along each corridor",
    ("slide_definitions", "ja"): "定義と注意事項",
    ("slide_definitions", "en"): "Definitions and caveats",
    ("slide_lines_capped", "ja"): "ほか{rest}件の注記はExcel版の summary シートにあります。",
    ("slide_lines_capped", "en"): "{rest} more notes are on the Excel version's summary sheet.",
    ("slide_corridor_lines_capped", "ja"): "ほか{rest}行はExcel版の corridors シートにあります。",
    ("slide_corridor_lines_capped", "en"): "{rest} more lines are on the Excel version's corridors sheet.",
    ("agency_wide", "ja"): "{label}（事業者全体）",
    ("agency_wide", "en"): "{label} (whole agency)",
    ("comparison", "ja"): "他事業者との比較",
    ("comparison", "en"): "Comparison with other operators",
    ("comparable_tile", "ja"): "比較できます",
    ("comparable_tile", "en"): "Comparable",
    ("not_comparable_tile", "ja"): "比較できません",
    ("not_comparable_tile", "en"): "Not comparable",
    ("preset_code", "ja"): "定時の基準（コード）",
    ("preset_code", "en"): "On-time preset (code)",
    ("footer_separator", "ja"): "　|　",
    ("footer_separator", "en"): "  |  ",
}

#: How many corridor rows the slide's table holds, and how many caveat lines
#: the definitions slide holds; the workbook keeps them all.
SLIDE_TABLE_ROWS = 10
#: The longest text a slide table's cell keeps before it is shortened.
SLIDE_CELL_CHARS = 14
SLIDE_NOTE_LINES = 14
#: The most rows a workbook table holds. Well above any council report's
#: corridor section; reaching it means a section no screen shows.
MAX_TABLE_ROWS = 5000

#: The corridor slide's columns, of formatter.council_corridor_tables's
#: observed table.
SLIDE_CORRIDOR_COLUMNS = (
    CORRIDOR_OBSERVED_NAME,
    CORRIDOR_OBSERVED_PLACE,
    CORRIDOR_OBSERVED_DEPARTURES,
    CORRIDOR_OBSERVED_ON_TIME,
    CORRIDOR_OBSERVED_AVG_DELAY,
    CORRIDOR_OBSERVED_COVERAGE,
)


def label(key: str, locale: str, **values: Any) -> str:
    """The layout's words for *key* in *locale* ("en", else Japanese)."""
    text = _LABELS[(key, "en" if locale == "en" else "ja")]
    return text.format(**values) if values else text


@dataclass(frozen=True)
class Table:
    """A block of cells: an optional title row, a column header, its rows,
    and the notes printed under it. ``formats`` names a column's number
    format (:data:`pipeline.reports.columns.NUMBER_FORMAT`); a column with
    None, or a table with none, keeps the workbook's own."""

    header: list[str]
    rows: list[list[Cell]]
    title: str | None = None
    notes: list[str] = field(default_factory=list)
    formats: list[str | None] | None = None


@dataclass(frozen=True)
class Sheet:
    """One worksheet: its tab name and its blocks, top to bottom, after the
    header block every sheet starts with."""

    name: str
    blocks: list[Table | list[str]]


#: The headline figures the first slide shows as tiles, by their key in
#: :func:`_figures`; the screen's tiles, less the plan counts, then the
#: comparison verdict.
_TILES = ("on_time", "early", "avg_delay", "delivered", "observations")
#: The figures that always cover the whole agency, whatever narrows the
#: on-time figures (pipeline.reports.council.DELIVERED_HONOURS).
_AGENCY_WIDE = ("planned", "executed", "delivered", "covered_days")


def display_figure(value: Cell, unit: str = "") -> str:
    """*value* as the report's text prints it: a count grouped, any other
    number to a tenth rounded half away from zero, an unknown as a dash."""
    if value is None:
        return "—"
    if isinstance(value, str):
        return value
    number = f"{value:,}" if isinstance(value, int) else f"{_round1(value):.1f}"
    if not unit:
        return number
    return f"{number}{unit}" if unit == "%" else f"{number} {unit}"


@dataclass(frozen=True)
class Tile:
    """A headline figure on the first slide, and its value as printed."""

    label: str
    display: str


@dataclass(frozen=True)
class CouncilDocument:
    """The council report laid out for a workbook and a slide deck.

    ``header`` is the block of (label, value) rows every sheet starts with;
    ``notes`` the definitions slide's lines, the verdict first, within
    :data:`SLIDE_NOTE_LINES`; ``footer`` the lines every slide ends with: the stamp, then the data
    credit whole, since its licence must be named. Both carry the method
    version and, from a snapshot, its id."""

    locale: str
    title: str
    header: list[tuple[str, Cell]]
    headline: list[str]
    tiles: list[Tile]
    notes: list[str]
    sheets: list[Sheet]
    corridor_slide: Table | list[str]
    footer: list[str]
    file_stem: str


@dataclass(frozen=True)
class SnapshotStamp:
    snapshot_id: str
    created_at: datetime


def jst_text(moment: datetime | str | None) -> str | None:
    if moment is None:
        return None
    if isinstance(moment, str):
        moment = datetime.fromisoformat(moment)
    return moment.astimezone(_JST).strftime("%Y-%m-%d %H:%M JST")


def _text_parts(text: str) -> tuple[list[str], list[str], list[str], list[str]]:
    """``text``'s prose and footnotes before its only blank line, and the
    corridor section's after it (``formatter.format_council_summary_text``)."""
    head, _, tail = text.partition("\n\n")

    def split(part: str) -> tuple[list[str], list[str]]:
        lines = [line for line in part.split("\n") if line.strip()]
        return [line for line in lines if not _FOOTNOTE.match(line)], [line for line in lines if _FOOTNOTE.match(line)]

    prose, notes = split(head)
    section, section_notes = split(tail)
    return prose, notes, section, section_notes


def scope_text(ctx: dict[str, Any], applied: dict[str, bool], locale: str) -> str:
    """The filter fields the report was asked with and applied
    (``scope_applied``), by their parameter names and values, or a word
    saying there was none: a field the report does not honour shaped no
    figure, so the file does not name it."""
    parts = []
    for key in ("dow", "time_band", "service", "routes", "hour", "stop", "dir"):
        value = ctx.get(key)
        if not applied.get(key) or value in (None, "all", [], ""):
            continue
        parts.append(f"{key}={','.join(map(str, value)) if isinstance(value, list) else value}")
    return "; ".join(parts) if parts else label("scope_none", locale)


def _yes_no(value: bool | None, locale: str) -> str | None:
    return None if value is None else label("yes" if value else "no", locale)


def capped(table: Table, locale: str) -> Table:
    if len(table.rows) <= MAX_TABLE_ROWS:
        return table
    note = label("rows_capped", locale, shown=MAX_TABLE_ROWS, total=len(table.rows))
    return replace(table, rows=table.rows[:MAX_TABLE_ROWS], notes=[*table.notes, note])


def _agency_wide(report: dict[str, Any]) -> bool:
    """Whether the report's filter narrowed its on-time figures by a field
    its planned and delivered figures do not honour, so those read as the
    whole agency's: the screen's ``plannedIsWider``."""
    ctx = report.get("ctx") or {}
    applied = report.get("scope_applied") or {}
    delivered = report.get("delivered_scope_applied") or {}
    if not applied or not delivered:
        return False
    narrows = {
        "dow": ctx.get("dow", "all") != "all",
        "time_band": ctx.get("time_band", "all") != "all",
        "service": (ctx.get("service") or "all") != "all",
        "routes": bool(ctx.get("routes")),
    }
    return any(on and applied.get(field) and not delivered.get(field) for field, on in narrows.items())


def _wide(text: str, wide: bool, locale: str) -> str:
    return label("agency_wide", locale, label=text) if wide else text


def _figures(report: dict[str, Any], definition: DefinitionMeta, locale: str) -> list[tuple[str, str, Cell, str]]:
    """The headline figures as (key, label, value, unit), the agency-wide ones
    labelled so under a narrower filter. A plan that could not be read is
    unknown, not a plan of nothing."""
    row = list(report["rows"][0]) if report.get("rows") else []
    row += [None] * (7 - len(row))
    on_time, avg_delay, samples, planned, executed, delivered, early = row[:7]
    unreadable = report.get("delivered_missing") == "unreadable"
    covered = report.get("covered_days")
    pct = label("unit_pct", locale)
    figures: list[tuple[str, str, Cell, str]] = [("on_time", label("on_time", locale), on_time, pct)]
    if definition.early_departure_sec is not None:
        early_label = label("early", locale, early=duration_text(definition.early_departure_sec, locale))
        figures.append(("early", early_label, early, pct))
    trips, days = label("unit_trips", locale), label("unit_days", locale)
    figures += [
        ("avg_delay", label("avg_delay", locale), avg_delay, label("unit_min", locale)),
        ("observations", label("observations", locale), samples, label("unit_count", locale)),
        ("planned", label("planned", locale), None if unreadable else planned, trips),
        ("executed", label("executed", locale), executed, trips),
        ("delivered", label("delivered", locale), delivered, pct),
        ("covered_days", label("covered_days", locale), None if unreadable else covered, days),
        ("window_days", label("window_days", locale), report.get("window_days"), days),
    ]
    if _agency_wide(report):
        figures = [(k, _wide(n, k in _AGENCY_WIDE, locale), v, u) for k, n, v, u in figures]
    return figures


def _comparability_sheet(report: dict[str, Any], locale: str) -> Sheet:
    gate = report.get("comparability")
    if not gate:
        return Sheet("comparability", [[label("comparability_title", locale)], [label("comparability_none", locale)]])
    pct, trips, pt = label("unit_pct", locale), label("unit_trips", locale), label("unit_pt", locale)
    thresholds = gate.get("thresholds") or {}
    unreadable = gate.get("delivered_missing") == "unreadable"
    rows: list[list[Cell]] = [
        [label("comparable", locale), _yes_no(gate["comparable"], locale), None],
        [label("reason_code", locale), gate.get("reason"), None],
        [label("reason", locale), None if gate["comparable"] else council_comparison_reason(gate, locale), None],
        [label("coverage_pct", locale), gate.get("coverage_pct"), pct],
        [label("observed_trips", locale), gate.get("observed_trips"), trips],
        [label("coverage_planned_trips", locale), gate.get("coverage_planned_trips"), trips],
        [label("ci_low", locale), gate.get("ci_low"), pct],
        [label("ci_high", locale), gate.get("ci_high"), pct],
        [label("clamp_pct", locale), gate.get("clamp_pct"), pct],
        # A failed plan read leaves 0 here, which is no plan of nothing.
        [label("planned", locale), None if unreadable else gate.get("planned_trips"), trips],
        [label("delivered_missing", locale), gate.get("delivered_missing"), None],
        [label("min_coverage", locale), thresholds.get("min_coverage_pct"), pct],
        [label("max_ci", locale), thresholds.get("max_ci_half_width_pp"), pt],
        [label("max_clamp", locale), thresholds.get("max_clamp_pct"), pct],
    ]
    header = [label("figure", locale), label("value", locale), label("unit", locale)]
    return Sheet(
        "comparability",
        [Table(header, rows, label("comparability_title", locale), [label("blank_is_unknown", locale)])],
    )


def definitions_sheet(definition: DefinitionMeta, locale: str) -> Sheet:
    sec = label("unit_sec", locale)
    if definition.source == "live":
        built: Cell = label("built_live", locale)
    else:
        built = jst_text(definition.built_at) or label("built_unknown", locale)
    early: Cell = definition.early_tolerance_sec
    if early is None and definition.late_tolerance_sec is not None:
        early = label("early_any", locale)
    rows: list[list[Cell]] = [
        [label("method_version", locale), Trusted(definition.method_version), None],
        [label("built_at", locale), built, None],
        [label("source", locale), label(f"source_{definition.source}", locale), None],
        [label("value_basis", locale), value_basis_text(definition.value_basis, locale), None],
        [label("preset", locale), preset_name(definition.preset, locale) or definition.preset, None],
        [label("preset_code", locale), None if definition.preset is None else Trusted(definition.preset), None],
        [label("early_tolerance", locale), early, sec],
        [label("late_tolerance", locale), definition.late_tolerance_sec, sec],
        [label("early_departure", locale), definition.early_departure_sec, sec],
        [label("exclusion", locale), definition.exclusion_threshold_sec, sec],
        [label("methodology", locale), METHODOLOGY_URLS["en" if locale == "en" else "ja"], None],
    ]
    header = [label("figure", locale), label("value", locale), label("unit", locale)]
    blocks: list[Table | list[str]] = [Table(header, rows, label("definitions_title", locale))]
    if definition.timetable_versions is None:
        blocks.append([label("timetables", locale), label("timetables_unknown", locale)])
    else:
        blocks.append(
            Table(
                [
                    label("agency_id", locale),
                    label("timetable_name", locale),
                    label("fetched_on", locale),
                    label("days", locale),
                    label("content_hash", locale),
                ],
                [
                    [
                        v.agency_id,
                        v.name if v.name is not None else label("timetable_none", locale),
                        None if v.fetched_on is None else v.fetched_on.isoformat(),
                        v.days,
                        v.content_hash,
                    ]
                    for v in definition.timetable_versions
                ],
                label("timetables", locale),
            )
        )
    if definition.source_mix is not None:
        blocks.append(
            Table(
                [
                    label("agency_id", locale),
                    label("archive_days", locale),
                    label("live_days", locale),
                    label("none_days", locale),
                ],
                [[m.agency_id, m.archive_days, m.live_days, m.none_days] for m in definition.source_mix],
                label("source_mix", locale),
            )
        )
    if definition.pre_floor_methods:
        blocks.append(
            Table(
                [
                    label("agency_id", locale),
                    label("from", locale),
                    label("to", locale),
                    label("method_version", locale),
                ],
                [
                    [
                        m.agency_id,
                        m.from_date.isoformat(),
                        m.to_date.isoformat(),
                        None if m.method_version is None else Trusted(m.method_version),
                    ]
                    for m in definition.pre_floor_methods
                ],
                label("pre_floor", locale),
            )
        )
    return Sheet("definitions", blocks)


def _short(value: Cell) -> Cell:
    """A slide table's text cell kept to one line, so its row keeps the
    height the notes below the table are placed by; the workbook keeps the
    whole name."""
    if isinstance(value, str) and len(value) > SLIDE_CELL_CHARS:
        return value[: SLIDE_CELL_CHARS - 1] + "…"
    return value


def _slide_lines(lines: list[str], key: str, locale: str) -> list[str]:
    """*lines* within :data:`SLIDE_NOTE_LINES`, the rest pointed to in the
    workbook by *key*'s words."""
    if len(lines) <= SLIDE_NOTE_LINES:
        return lines
    return [*lines[:SLIDE_NOTE_LINES], label(key, locale, rest=len(lines) - SLIDE_NOTE_LINES)]


def _corridors(
    report: dict[str, Any], section_lines: list[str], section_notes: list[str], locale: str
) -> tuple[Sheet | None, Table | list[str]]:
    """The corridors sheet, or None for a report taken before the section
    existed, and what the second slide shows: the operator's figures at each
    place under the section's notes, else the section's own words, its
    heading first."""
    section = report.get("corridors")
    if section is None:
        return None, [label("corridors_title", locale), label("corridors_absent", locale)]
    heading, *words = [*section_lines, *section_notes] or [label("corridors_title", locale)]
    words_slide = [heading, *_slide_lines(words, "slide_corridor_lines_capped", locale)]
    tables = council_corridor_tables(section, locale)
    if tables is None:
        return Sheet("corridors", [section_lines]), words_slide
    (planned_header, *planned), (observed_header, *observed) = tables
    notes = [label("blank_is_unknown", locale), *section_notes]
    sheet = Sheet(
        "corridors",
        [
            section_lines[:1],
            capped(Table(planned_header, planned), locale),
            capped(Table(observed_header, observed, notes=notes), locale),
        ],
    )
    if not observed:
        return sheet, words_slide
    columns = SLIDE_CORRIDOR_COLUMNS
    slide_rows = [[_short(row[i]) for i in columns] for row in observed[:SLIDE_TABLE_ROWS]]
    slide_notes = []
    if len(observed) > SLIDE_TABLE_ROWS:
        slide_notes.append(label("rows_capped", locale, shown=SLIDE_TABLE_ROWS, total=len(observed)))
    slide = Table(
        [observed_header[i] for i in columns],
        slide_rows,
        label("slide_corridors", locale),
        [*slide_notes, *section_notes],
    )
    return sheet, slide


def _verdict(report: dict[str, Any], definition: DefinitionMeta, locale: str) -> tuple[list[str], Tile | None]:
    """The agencies board's verdict as the report's footnotes word it, under
    the thresholds the report carries, and as a tile; nothing without one."""
    gate = report.get("comparability")
    if not gate:
        return [], None
    mark = "* " if locale == "en" else "※"
    lines = [f"{mark}{line}" for line in council_comparison_lines(definition, gate, locale)]
    name = _wide(label("comparison", locale), _agency_wide(report), locale)
    return lines, Tile(name, label("comparable_tile" if gate["comparable"] else "not_comparable_tile", locale))


def council_document(
    report: dict[str, Any],
    *,
    agency_name: str,
    credit: str | None,
    locale: str,
    snapshot: SnapshotStamp | None = None,
) -> CouncilDocument:
    """The council report *report* (its JSON response in *locale*) laid out
    for the office exports, stamped with *snapshot* when it is one's frozen
    payload."""
    locale = "en" if locale == "en" else "ja"
    definition = DefinitionMeta.model_validate(report["definition"])
    ctx = report.get("ctx") or {}
    prose, notes, section_lines, section_notes = _text_parts(report.get("text") or "")
    method = Trusted(definition.method_version)

    header: list[tuple[str, Cell]] = [
        (label("document", locale), label("title", locale)),
        (label("agency", locale), agency_name),
        (label("period", locale), label("period_value", locale, from_date=ctx.get("from"), to_date=ctx.get("to"))),
        (label("scope", locale), scope_text(ctx, report.get("scope_applied") or {}, locale)),
        (label("method_version", locale), method),
    ]
    if snapshot is not None:
        header += [
            (label("snapshot_id", locale), Trusted(snapshot.snapshot_id)),
            (label("snapshot_created", locale), jst_text(snapshot.created_at)),
        ]
    header.append((label("rendered_at", locale), jst_text(report.get("rendered_at"))))
    if credit is not None:
        header.append((label("credit", locale), credit))

    figures = _figures(report, definition, locale)
    gate = report.get("comparability")
    summary_rows: list[list[Cell]] = [[name, value, unit] for _key, name, value, unit in figures]
    if gate:
        comparable = _wide(label("comparable", locale), _agency_wide(report), locale)
        summary_rows.append([comparable, _yes_no(gate["comparable"], locale), None])
    headline = prose[1:]
    summary = Sheet(
        "summary",
        [
            [label("headline", locale), *headline],
            Table(
                [label("figure", locale), label("value", locale), label("unit", locale)],
                summary_rows,
                notes=[label("blank_is_unknown", locale)],
            ),
            [label("notes", locale), *notes],
        ],
    )
    corridor_sheet, corridor_slide = _corridors(report, section_lines, section_notes, locale)
    sheets = [summary]
    if corridor_sheet is not None:
        sheets.append(corridor_sheet)
    sheets += [definitions_sheet(definition, locale), _comparability_sheet(report, locale)]

    verdict_lines, verdict_tile = _verdict(report, definition, locale)
    tiles = [Tile(name, display_figure(value, unit)) for key, name, value, unit in figures if key in _TILES]
    if verdict_tile is not None:
        tiles.append(verdict_tile)
    # The verdict leads the definitions slide, so its cap never drops the
    # line that says not to rank the operator.
    slide_notes = [*verdict_lines, *(line for line in notes if line not in verdict_lines)]

    separator = label("footer_separator", locale)
    footer_parts = [f"{label('method_version', locale)}: {method}"]
    if snapshot is not None:
        footer_parts.append(f"{label('snapshot_id', locale)}: {snapshot.snapshot_id}")
    stem = f"council_summary_{ctx.get('from')}_{ctx.get('to')}"
    if snapshot is not None:
        stem += f"_snapshot_{snapshot.snapshot_id}"
    return CouncilDocument(
        locale=locale,
        title=f"{label('title', locale)}: {agency_name}",
        header=header,
        headline=headline,
        tiles=tiles,
        notes=_slide_lines(slide_notes, "slide_lines_capped", locale),
        sheets=sheets,
        corridor_slide=corridor_slide,
        footer=[separator.join(footer_parts), *([] if credit is None else [credit])],
        file_stem=stem,
    )
