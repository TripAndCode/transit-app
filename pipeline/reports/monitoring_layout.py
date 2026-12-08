"""The places-to-monitor list (pipeline.reports.monitoring) laid out for a
workbook and a CSV: which sheets there are, which columns each holds, and the
words heading them in Japanese or English.

The ministry's 交通空白 listing survey publishes no column layout for a list
like this: it collects districts (地区) that municipalities judge for
themselves, with their status and population. This list is a screening of
planned supply that feeds such a judgement, laid out the app's own way until
the councils' walkthroughs settle a layout. Its columns live here and nowhere
else, so a council's own layout changes this module alone.

Everything is read from the list's JSON response, so the files and the
JSON response state the same figures. A figure is a number or None; None is
unknown, which a file writes as an empty cell, never as 0.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from pipeline.reports.columns import Column, FieldFn, Layout, columns_table, default_layout
from pipeline.reports.council_layout import Cell, Sheet, Table, Trusted, jst_text

_LABELS: dict[tuple[str, str], str] = {
    ("title", "ja"): "要モニタリング地点一覧（計画の運行本数から）",
    ("title", "en"): "Places to monitor (from planned departures)",
    ("document", "ja"): "資料",
    ("document", "en"): "Document",
    ("date", "ja"): "基準日",
    ("date", "en"): "Date",
    ("compare_date", "ja"): "比較日",
    ("compare_date", "en"): "Comparison date",
    ("day_type", "ja"): "曜日区分",
    ("day_type", "en"): "Day type",
    ("weekday", "ja"): "平日",
    ("weekday", "en"): "Weekday",
    ("saturday", "ja"): "土曜",
    ("saturday", "en"): "Saturday",
    ("sunday_holiday", "ja"): "日祝",
    ("sunday_holiday", "en"): "Sunday or holiday",
    ("band", "ja"): "時間帯",
    ("band", "en"): "Hours",
    ("band_value", "ja"): "{from_hour}:00〜{to_hour}:00",
    ("band_value", "en"): "{from_hour}:00 to {to_hour}:00",
    ("gap_threshold", "ja"): "最長間隔の基準",
    ("gap_threshold", "en"): "Gap threshold",
    ("gap_threshold_value", "ja"): "{minutes}分を超える",
    ("gap_threshold_value", "en"): "longer than {minutes} min",
    ("departures_threshold", "ja"): "発車本数の基準",
    ("departures_threshold", "en"): "Departures threshold",
    ("departures_threshold_value", "ja"): "1時間あたり{count}本未満",
    ("departures_threshold_value", "en"): "fewer than {count} an hour",
    ("method_version", "ja"): "算出方法",
    ("method_version", "en"): "Method version",
    ("rendered_at", "ja"): "作成日時",
    ("rendered_at", "en"): "Created",
    ("credit", "ja"): "データ出典",
    ("credit", "en"): "Data source",
    ("sheet_list", "ja"): "一覧",
    ("sheet_list", "en"): "places",
    ("sheet_operators", "ja"): "事業者別",
    ("sheet_operators", "en"): "by operator",
    ("sheet_timetables", "ja"): "時刻表",
    ("sheet_timetables", "en"): "timetables",
    ("place_id", "ja"): "場所ID",
    ("place_id", "en"): "Place ID",
    ("place_name", "ja"): "場所名",
    ("place_name", "en"): "Place",
    ("lat", "ja"): "緯度",
    ("lat", "en"): "Latitude",
    ("lon", "ja"): "経度",
    ("lon", "en"): "Longitude",
    ("operators", "ja"): "事業者",
    ("operators", "en"): "Operators",
    ("operator", "ja"): "事業者",
    ("operator", "en"): "Operator",
    ("status", "ja"): "判定",
    ("status", "en"): "Status",
    ("tripped", "ja"): "該当した基準",
    ("tripped", "en"): "Tests tripped",
    ("per_hour", "ja"): "1時間あたりの発車本数",
    ("per_hour", "en"): "Departures an hour",
    ("departures", "ja"): "時間帯の発車本数",
    ("departures", "en"): "Departures in the hours",
    ("longest_gap", "ja"): "最長間隔（分）",
    ("longest_gap", "en"): "Longest gap (min)",
    ("first", "ja"): "始発",
    ("first", "en"): "First departure",
    ("last", "ja"): "終発",
    ("last", "en"): "Last departure",
    ("excluded", "ja"): "除外した事業者",
    ("excluded", "en"): "Operators excluded",
    ("compare_prefix", "ja"): "比較日の{label}",
    ("compare_prefix", "en"): "{label} on the comparison date",
    ("change", "ja"): "変化",
    ("change", "en"): "Change",
    ("which_date", "ja"): "日付",
    ("which_date", "en"): "Date",
    ("state", "ja"): "時刻表の状態",
    ("state", "en"): "Timetable",
    ("version", "ja"): "時刻表の版",
    ("version", "en"): "Timetable version",
    ("typical_day", "ja"): "代表日",
    ("typical_day", "en"): "Typical day",
    ("status_listed", "ja"): "要モニタリング",
    ("status_listed", "en"): "To monitor",
    ("status_clear", "ja"): "該当なし",
    ("status_clear", "en"): "Clear",
    ("status_unknown", "ja"): "判定できない",
    ("status_unknown", "en"): "Cannot be judged",
    ("status_not_served", "ja"): "時刻表に発車なし",
    ("status_not_served", "en"): "No departure in the timetable",
    ("tripped_readable", "ja"): "読めた事業者だけで：{tests}",
    ("tripped_readable", "en"): "readable operators alone: {tests}",
    ("excluded_on", "ja"): "除外した事業者（{date}）",
    ("excluded_on", "en"): "Operator excluded ({date})",
    ("tripped_gap", "ja"): "最長間隔",
    ("tripped_gap", "en"): "gap",
    ("tripped_departures", "ja"): "発車本数",
    ("tripped_departures", "en"): "departures",
    ("ok", "ja"): "読めた",
    ("ok", "en"): "read",
    ("no_timetable", "ja"): "この日に有効な時刻表がない",
    ("no_timetable", "en"): "no timetable in force on the date",
    ("not_built", "ja"): "時刻表がまだ集計されていない",
    ("not_built", "en"): "timetable not built yet",
    ("unknown_day", "ja"): "時刻表から曜日区分を判断できない",
    ("unknown_day", "en"): "timetable cannot tell the day type",
    ("excluded_entry", "ja"): "{name}（{reason}）",
    ("excluded_entry", "en"): "{name} ({reason})",
    ("list_separator", "ja"): "、",
    ("list_separator", "en"): ", ",
    ("change_newly_listed", "ja"): "新たに該当",
    ("change_newly_listed", "en"): "newly listed",
    ("change_no_longer_listed", "ja"): "該当しなくなった",
    ("change_no_longer_listed", "en"): "no longer listed",
    ("change_gap_widened", "ja"): "引き続き該当（間隔が広がった）",
    ("change_gap_widened", "en"): "still listed, gap widened",
    ("change_gap_narrowed", "ja"): "引き続き該当（間隔が狭まった）",
    ("change_gap_narrowed", "en"): "still listed, gap narrowed",
    ("change_gap_unchanged", "ja"): "引き続き該当（間隔は同じ）",
    ("change_gap_unchanged", "en"): "still listed, gap unchanged",
    ("change_still_listed", "ja"): "引き続き該当",
    ("change_still_listed", "en"): "still listed",
    ("change_no_departures", "ja"): "発車がなくなった",
    ("change_no_departures", "en"): "no longer departed from",
    ("change_not_served_before", "ja"): "比較日は時刻表に発車なし",
    ("change_not_served_before", "en"): "no departure in the comparison date's timetable",
    ("change_unknown", "ja"): "判定できない",
    ("change_unknown", "en"): "cannot be judged",
    ("notes", "ja"): "注記",
    ("notes", "en"): "Notes",
    ("note_layout", "ja"): (
        "この一覧は計画の運行本数による抽出で、国の「交通空白」リストアップ調査の様式ではありません。"
        "列の構成は、協議会での確認を経て定まるまでの、このアプリ独自のものです。"
    ),
    ("note_layout", "en"): (
        "This list screens planned departures; it is not the ministry's 交通空白 listing survey form. "
        "Its columns are the app's own until the councils settle a layout."
    ),
    ("note_place", "ja"): (
        "場所は、同じ停留所に停まる各事業者の停留所をまとめたものです。"
        "本数・最長間隔・始発・終発は、読めた事業者の発車を合わせた値です。"
    ),
    ("note_place", "en"): (
        "A place is every operator's stop at one stop. Its departures, longest gap, first and last departure "
        "are every readable operator's departures together."
    ),
    ("note_blank", "ja"): "空欄は不明な値で、0ではありません。",
    ("note_blank", "en"): "A blank cell is a figure that is unknown, not zero.",
    ("note_gap_blank", "ja"): (
        "最長間隔の空欄は、1時間未満で、時ごとの集計からは分まで特定できないものです。"
        "最長間隔の基準は1時間以上なので、判定には影響しません。"
    ),
    ("note_gap_blank", "en"): (
        "A blank longest gap is under an hour and cannot be told to the minute from the hourly figures; "
        "the gap threshold is an hour or more, so it does not change the status."
    ),
    ("note_unknown", "ja"): (
        "時刻表を読めない事業者は、発車0本とは数えず除外します。"
        "読めた事業者だけで基準に該当する場所は、除外した事業者の発車で該当しなくなる可能性があるため「判定できない」とします。"
    ),
    ("note_unknown", "en"): (
        "An operator whose timetable cannot be read is excluded, never counted as no departures. "
        "A place its readable operators alone would list may be cleared by the excluded one's departures, "
        "so it reads as cannot be judged."
    ),
    ("note_municipality", "ja"): "市区町村は、このアプリが行政区域のデータを持たないため載せていません。",
    ("note_municipality", "en"): "No municipality is given: the app holds no administrative boundaries.",
    ("note_members", "ja"): (
        "場所に属する停留所は現在の時刻表のものです。"
        "比較日の時刻表が別の停留所IDで同じ停留所を持つ場合、比較日は「時刻表に発車なし」と読めます。"
    ),
    ("note_members", "en"): (
        "A place's stops are the current timetables'. A comparison date's timetable that knew a stop by "
        "another id reads as no departure there."
    ),
}


def label(key: str, locale: str, **values: Any) -> str:
    """The layout's words for *key* in *locale* ("en", else Japanese)."""
    text = _LABELS[(key, "en" if locale == "en" else "ja")]
    return text.format(**values) if values else text


def service_clock(sec: int | None) -> str | None:
    """Service-day seconds as H:MM, keeping an after-midnight departure past
    24 (24:40, not 0:40)."""
    if sec is None:
        return None
    minutes = sec // 60
    return f"{minutes // 60}:{minutes % 60:02d}"


def _names(names: Sequence[str], locale: str) -> str | None:
    return label("list_separator", locale).join(names) if names else None


def _excluded(entries: Sequence[dict[str, Any]], locale: str) -> str | None:
    return _names(
        [label("excluded_entry", locale, name=e["agency_name"], reason=label(e["reason"], locale)) for e in entries],
        locale,
    )


def _tripped(reading: dict[str, Any], locale: str) -> str | None:
    """The tests a reading trips. An unknown place's are its readable
    operators' alone, and say so: the place is not listed by them."""
    tests = _names([label(f"tripped_{t}", locale) for t in reading["tripped"]], locale)
    if tests is None or reading["status"] != "unknown":
        return tests
    return label("tripped_readable", locale, tests=tests)


#: A place's reading on one date, as the JSON response states it.
ReadingJson = dict[str, Any]

_READING_FIELDS: dict[str, FieldFn] = {
    "status": lambda r, loc: label(f"status_{r['status']}", loc),
    "tripped": lambda r, loc: _tripped(r, loc),
    "per_hour": lambda r, _loc: r["per_hour"],
    "departures": lambda r, _loc: r["departures"],
    "longest_gap": lambda r, _loc: r["longest_gap_min"],
    "first": lambda r, _loc: Trusted(t) if (t := service_clock(r["first_sec"])) else None,
    "last": lambda r, _loc: Trusted(t) if (t := service_clock(r["last_sec"])) else None,
    "excluded": lambda r, loc: _excluded(r["excluded"], loc),
}

_PLACE_FIELDS: dict[str, FieldFn] = {
    "place_id": lambda p, _loc: Trusted(p["place_id"]),
    "place_name": lambda p, _loc: p["name"],
    "lat": lambda p, _loc: p["lat"],
    "lon": lambda p, _loc: p["lon"],
    "operators": lambda p, loc: _names([o["agency_name"] for o in p["operators"]], loc),
}


def _on_compare(cell: FieldFn) -> FieldFn:
    return lambda p, loc: cell(p["compare"], loc)


#: The fields only a list with a comparison date has: the comparison date's
#: reading of each place, and the change between the two.
COMPARE_FIELDS: frozenset[str] = frozenset({*(f"compare_{key}" for key in _READING_FIELDS), "change"})

#: Every field a list's column can name, read from one place of the JSON
#: response.
FIELDS: dict[str, FieldFn] = {
    **_PLACE_FIELDS,
    **_READING_FIELDS,
    **{f"compare_{key}": _on_compare(cell) for key, cell in _READING_FIELDS.items()},
    "change": lambda p, loc: None if p["change"] is None else label(f"change_{p['change']}", loc),
}


def _default_column(key: str) -> Column:
    if key.startswith("compare_"):
        base = key.removeprefix("compare_")
        return Column(
            key,
            label("compare_prefix", "ja", label=label(base, "ja")),
            label("compare_prefix", "en", label=label(base, "en")),
        )
    return Column(key, label(key, "ja"), label(key, "en"))


#: The list's own columns: each place, its reading on the date, then on the
#: comparison date and the change.
DEFAULT_LAYOUT: Layout = default_layout("monitoring", (_default_column(key) for key in FIELDS))


def _keep(compare: bool):
    return lambda column: compare or column.field not in COMPARE_FIELDS


def list_columns(compare: bool, locale: str, layout: Layout = DEFAULT_LAYOUT) -> list[str]:
    """The list's column headings, the comparison date's only with one."""
    return [c.header(locale) for c in layout.columns if _keep(compare)(c)]


def _operator_rows(place: dict[str, Any], reading: ReadingJson, day: str, locale: str) -> list[list[Cell]]:
    head: list[Cell] = [Trusted(place["place_id"]), place["name"], Trusted(day)]
    rows = [
        [
            *head,
            o["agency_name"],
            label("ok", locale),
            o["per_hour"],
            o["departures"],
            o["longest_gap_min"],
            Trusted(t) if (t := service_clock(o["first_sec"])) else None,
            Trusted(t) if (t := service_clock(o["last_sec"])) else None,
        ]
        for o in reading["operators"]
    ]
    rows += [
        [*head, e["agency_name"], label(e["reason"], locale), None, None, None, None, None] for e in reading["excluded"]
    ]
    return rows


@dataclass(frozen=True)
class MonitoringDocument:
    """The list laid out for a workbook and a CSV: ``header`` is the block of
    (label, value) rows every sheet and the CSV start with; ``notes`` the
    lines under the list; ``by_operator`` each operator's figures at each
    place and ``timetables`` the timetables read, which the workbook gives a
    sheet each and a CSV, which has one sheet, sets after the list."""

    header: list[tuple[str, Cell]]
    notes: list[str]
    listing: Table
    by_operator: Table
    timetables: Table
    #: The sheets' names, the list's, the operators' and the timetables', and
    #: the heading over the notes.
    sheet_names: tuple[str, str, str]
    notes_heading: str
    file_stem: str

    @property
    def sheets(self) -> list[Sheet]:
        list_name, operators_name, timetables_name = self.sheet_names
        return [
            Sheet(list_name, [self.listing, [self.notes_heading, *self.notes]]),
            Sheet(operators_name, [self.by_operator]),
            Sheet(timetables_name, [self.timetables]),
        ]


def monitoring_document(
    payload: dict[str, Any], *, credits: Sequence[str], locale: str, layout: Layout = DEFAULT_LAYOUT
) -> MonitoringDocument:
    """The list *payload* (its JSON response) laid out in *locale* in
    *layout*'s columns, crediting every source of the timetables it read."""
    locale = "en" if locale == "en" else "ja"
    compare = payload["compare"]
    header: list[tuple[str, Cell]] = [
        (label("document", locale), label("title", locale)),
        (label("date", locale), Trusted(payload["date"])),
    ]
    if compare is not None:
        header.append((label("compare_date", locale), Trusted(compare)))
    header += [
        (label("day_type", locale), label(payload["day_type"], locale)),
        (
            label("band", locale),
            label("band_value", locale, from_hour=payload["from_hour"], to_hour=payload["to_hour"]),
        ),
        (label("gap_threshold", locale), label("gap_threshold_value", locale, minutes=payload["max_gap_min"])),
        (
            label("departures_threshold", locale),
            label("departures_threshold_value", locale, count=f"{payload['min_departures']:g}"),
        ),
        (label("method_version", locale), Trusted(payload["method_version"])),
        (label("rendered_at", locale), jst_text(payload["rendered_at"])),
    ]
    header += [
        (
            label("excluded_on", locale, date=t["date"]),
            label("excluded_entry", locale, name=t["agency_name"], reason=label(t["status"], locale)),
        )
        for t in payload["timetables"]
        if t["status"] != "ok"
    ]
    header += [(label("credit", locale), credit) for credit in credits]
    header += layout.header_rows(locale)
    notes = [
        label(key, locale)
        for key in ("note_layout", "note_place", "note_blank", "note_gap_blank", "note_unknown", "note_municipality")
    ]
    if compare is not None:
        notes.append(label("note_members", locale))
    notes += layout.notes(locale)
    places = payload["places"]
    listing = columns_table(layout, FIELDS, places, locale, keep=_keep(compare is not None))
    operator_rows = []
    for place in places:
        operator_rows += _operator_rows(place, place, payload["date"], locale)
        if compare is not None:
            operator_rows += _operator_rows(place, place["compare"], compare, locale)
    by_operator = Table(
        [
            label(key, locale)
            for key in (
                "place_id",
                "place_name",
                "which_date",
                "operator",
                "state",
                "per_hour",
                "departures",
                "longest_gap",
                "first",
                "last",
            )
        ],
        operator_rows,
    )
    timetables = Table(
        [label(key, locale) for key in ("which_date", "operator", "state", "version", "typical_day")],
        [
            [
                Trusted(t["date"]),
                t["agency_name"],
                label(t["status"], locale),
                t["static_version_id"],
                None if t["typical_day"] is None else Trusted(t["typical_day"]),
            ]
            for t in payload["timetables"]
        ],
    )
    stem = f"monitoring_places_{payload['date']}_{payload['day_type']}_{payload['from_hour']}-{payload['to_hour']}"
    if compare is not None:
        stem += f"_vs_{compare}"
    return MonitoringDocument(
        header=header,
        notes=notes,
        listing=listing,
        by_operator=by_operator,
        timetables=timetables,
        sheet_names=(label("sheet_list", locale), label("sheet_operators", locale), label("sheet_timetables", locale)),
        notes_heading=label("notes", locale),
        file_stem=layout.stem(stem),
    )
