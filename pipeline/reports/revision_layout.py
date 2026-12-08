"""A timetable revision (the 減便 tracker) laid out for a workbook: what it
changed on each day type's typical day, at every stop, the stops left with a
new gap, and what it did to each route, with the observed figures' basis, in
Japanese or English.

Everything is read from the tracker's JSON responses
(``api.routers.timetable_revisions``: the diff, the new gaps and the routes
of every day type), so the workbook and the screen state the same figures. A
figure is a number or None; None is unknown, which a file writes as an empty
cell, never as 0. A day type whose typical day is unknown on either side
leaves its counts empty.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pipeline.agg_registry import METHOD_VERSION
from pipeline.reports.council_layout import Cell, Sheet, Table, Trusted, capped, definitions_sheet, jst_text
from pipeline.reports.definition import DefinitionMeta
from pipeline.reports.monitoring_layout import service_clock

_LABELS: dict[tuple[str, str], str] = {
    ("title", "ja"): "時刻表の改正による変化",
    ("title", "en"): "What a timetable revision changed",
    ("document", "ja"): "資料",
    ("document", "en"): "Document",
    ("agency", "ja"): "事業者",
    ("agency", "en"): "Operator",
    ("revision", "ja"): "改正日",
    ("revision", "en"): "Revision from",
    ("before", "ja"): "改正前の時刻表",
    ("before", "en"): "Timetable before",
    ("after", "ja"): "改正後の時刻表",
    ("after", "en"): "Timetable after",
    ("version_value", "ja"): "{version}（{content}、{first_day}〜{last_day}）",
    ("version_value", "en"): "{version} ({content}, {first_day} to {last_day})",
    ("gap_criterion", "ja"): "新たな運行空白の基準",
    ("gap_criterion", "en"): "New gap criterion",
    ("gap_criterion_value", "ja"): (
        "{from_hour}:00〜{to_hour}:00 の発車のない最も長い間隔が、"
        "改正前は{gap_min}分以下で、改正後は{gap_min}分を超えた停留所"
    ),
    ("gap_criterion_value", "en"): (
        "stops whose longest stretch without a departure over {from_hour}:00 to {to_hour}:00 was at most "
        "{gap_min} min before the revision and is longer after it"
    ),
    ("method_version", "ja"): "算出方法",
    ("method_version", "en"): "Method version",
    ("rendered_at", "ja"): "作成日時",
    ("rendered_at", "en"): "Created",
    ("credit", "ja"): "データ出典",
    ("credit", "en"): "Data source",
    ("unavailable", "ja"): "比べられない理由",
    ("unavailable", "en"): "Why there is no comparison",
    ("no_revision", "ja"): "この事業者の時刻表には、比べられる改正がまだありません。",
    ("no_revision", "en"): "This agency's timetables have no revision to compare yet.",
    ("no_calendar", "ja"): "改正の前後どちらかの運行日カレンダーが保存されていないため、比べられません。",
    ("no_calendar", "en"): (
        "The service calendar of the timetable before or after the revision is not kept, so it cannot be compared."
    ),
    ("sheet_summary", "ja"): "曜日区分",
    ("sheet_summary", "en"): "day types",
    ("sheet_stops", "ja"): "停留所",
    ("sheet_stops", "en"): "stops",
    ("sheet_gaps", "ja"): "新たな運行空白",
    ("sheet_gaps", "en"): "new gaps",
    ("sheet_routes", "ja"): "系統",
    ("sheet_routes", "en"): "routes",
    ("day_type", "ja"): "曜日区分",
    ("day_type", "en"): "Day type",
    ("weekday", "ja"): "平日",
    ("weekday", "en"): "Weekday",
    ("saturday", "ja"): "土曜",
    ("saturday", "en"): "Saturday",
    ("sunday_holiday", "ja"): "日祝",
    ("sunday_holiday", "en"): "Sunday or holiday",
    ("before_date", "ja"): "改正前の代表日",
    ("before_date", "en"): "Typical day before",
    ("after_date", "ja"): "改正後の代表日",
    ("after_date", "en"): "Typical day after",
    ("departures_before", "ja"): "改正前の発車数",
    ("departures_before", "en"): "Departures before",
    ("departures_after", "ja"): "改正後の発車数",
    ("departures_after", "en"): "Departures after",
    ("stops_ended", "ja"): "発車がなくなった停留所",
    ("stops_ended", "en"): "Stops left with no departure",
    ("last_earlier", "ja"): "最終が早まった停留所",
    ("last_earlier", "en"): "Stops whose last departure is earlier",
    ("stop_id", "ja"): "停留所ID",
    ("stop_id", "en"): "Stop ID",
    ("stop_name", "ja"): "停留所名",
    ("stop_name", "en"): "Stop",
    ("change", "ja"): "増減",
    ("change", "en"): "Change",
    ("lost", "ja"): "減った発車",
    ("lost", "en"): "Departures lost",
    ("gained", "ja"): "増えた発車",
    ("gained", "en"): "Departures gained",
    ("first_before", "ja"): "改正前の始発",
    ("first_before", "en"): "First departure before",
    ("first_after", "ja"): "改正後の始発",
    ("first_after", "en"): "First departure after",
    ("last_before", "ja"): "改正前の最終",
    ("last_before", "en"): "Last departure before",
    ("last_after", "ja"): "改正後の最終",
    ("last_after", "en"): "Last departure after",
    ("last_shift_min", "ja"): "最終の変化(分)",
    ("last_shift_min", "en"): "Last departure moved (min)",
    ("ended", "ja"): "発車がなくなった",
    ("ended", "en"): "No departure left",
    ("yes", "ja"): "はい",
    ("yes", "en"): "yes",
    ("hours", "ja"): "時間帯ごとの増減",
    ("hours", "en"): "Change by hour",
    ("hour_change", "ja"): "{hour}時台 {change:+d}",
    ("hour_change", "en"): "{hour}:00 {change:+d}",
    ("hour_separator", "ja"): "; ",
    ("hour_separator", "en"): "; ",
    ("gap_before", "ja"): "改正前の最も長い間隔(分)",
    ("gap_before", "en"): "Longest gap before (min)",
    ("gap_after", "ja"): "改正後の最も長い間隔(分)",
    ("gap_after", "en"): "Longest gap after (min)",
    ("band_departures_before", "ja"): "改正前の発車数(時間帯内)",
    ("band_departures_before", "en"): "Departures in the hours before",
    ("band_departures_after", "ja"): "改正後の発車数(時間帯内)",
    ("band_departures_after", "en"): "Departures in the hours after",
    ("gap_stops", "ja"): "新たな運行空白のある停留所",
    ("gap_stops", "en"): "Stops with a new gap",
    ("route_code", "ja"): "系統コード",
    ("route_code", "en"): "Route code",
    ("route_class", "ja"): "変化",
    ("route_class", "en"): "Change",
    ("class_added", "ja"): "増便",
    ("class_added", "en"): "More trips",
    ("class_cut", "ja"): "減便",
    ("class_cut", "en"): "Fewer trips",
    ("class_new", "ja"): "新しい系統",
    ("class_new", "en"): "New route",
    ("class_removed", "ja"): "運行なし",
    ("class_removed", "en"): "No trips left",
    ("class_unchanged", "ja"): "便数は同じ",
    ("class_unchanged", "en"): "Same trips",
    ("trips_before", "ja"): "改正前の便数",
    ("trips_before", "en"): "Trips before",
    ("trips_after", "ja"): "改正後の便数",
    ("trips_after", "en"): "Trips after",
    ("main_stop", "ja"): "間隔を測る停留所",
    ("main_stop", "en"): "Stop the gaps are measured at",
    ("routes_count", "ja"): "系統数",
    ("routes_count", "en"): "Routes",
    ("obs_before", "ja"): "改正前の観測数",
    ("obs_before", "en"): "Observations before",
    ("on_time_before", "ja"): "改正前の定時率(%)",
    ("on_time_before", "en"): "On time before (%)",
    ("delay_before", "ja"): "改正前の平均遅延(秒)",
    ("delay_before", "en"): "Mean delay before (s)",
    ("uncertain_before", "ja"): "改正前の誤差大",
    ("uncertain_before", "en"): "Wide interval before",
    ("obs_after", "ja"): "改正後の観測数",
    ("obs_after", "en"): "Observations after",
    ("on_time_after", "ja"): "改正後の定時率(%)",
    ("on_time_after", "en"): "On time after (%)",
    ("delay_after", "ja"): "改正後の平均遅延(秒)",
    ("delay_after", "en"): "Mean delay after (s)",
    ("uncertain_after", "ja"): "改正後の誤差大",
    ("uncertain_after", "en"): "Wide interval after",
    ("mark_uncertain", "ja"): "誤差大",
    ("mark_uncertain", "en"): "wide interval",
    ("classes_title", "ja"): "前後とも観測のある系統を変化ごとにまとめた値",
    ("classes_title", "en"): "Routes observed on both sides, pooled by change",
    ("window", "ja"): "観測を比べる期間",
    ("window", "en"): "Observed weeks compared",
    ("window_value", "ja"): "{weeks}週：改正前 {before_first}〜{before_last}、改正後 {after_first}〜{after_last}",
    (
        "window_value",
        "en",
    ): "{weeks} weeks: before {before_first} to {before_last}, after {after_first} to {after_last}",
    ("window_none", "ja"): "改正後の1週間がまだ集計されていないため、観測の値はありません。",
    ("window_none", "en"): "No week after the revision is aggregated yet, so there are no observed figures.",
    ("window_partial", "ja"): "改正後の期間はまだ{weeks_cap}週に達していません（{full_through}までの集計で達します）。",
    (
        "window_partial",
        "en",
    ): "The after side does not yet reach {weeks_cap} weeks (it does once {full_through} is aggregated).",
    ("unknown_day_type", "ja"): "{day_type}：時刻表から代表日を決められないため、この曜日区分の系統はありません。",
    ("unknown_day_type", "en"): "{day_type}: the timetables have no typical day of it, so no route is compared on it.",
    ("blank_is_unknown", "ja"): "空欄は不明な値で、0ではありません。",
    ("blank_is_unknown", "en"): "A blank cell is a figure that is unknown, not zero.",
    ("note_observed", "ja"): (
        "観測の値は、改正の前後の同じ曜日区分・同じ週数のフィードの予測遅延です。観測が少ない側は値を示しません。"
        "定義は definitions シートにあります。"
    ),
    ("note_observed", "en"): (
        "Observed figures are the feed's predicted delays over the same whole weeks on each side; a side with too "
        "few observations shows none. Their definition is on the definitions sheet."
    ),
    ("note_times", "ja"): "時刻は運行日の時刻で、深夜0時を過ぎた発車は24時以降で表します。",
    ("note_times", "en"): "Times are service-day times: a departure after midnight reads past 24:00.",
    ("no_definition", "ja"): "観測の値がないため、定義の記録はありません。",
    ("no_definition", "en"): "There are no observed figures, so there is no stamp.",
}


def label(key: str, locale: str, **values: Any) -> str:
    text = _LABELS[(key, "en" if locale == "en" else "ja")]
    return text.format(**values) if values else text


def _clock(sec: int | None) -> Cell:
    text = service_clock(sec)
    return None if text is None else Trusted(text)


def minutes(sec: int | None) -> int | float | None:
    """Seconds as minutes to a tenth, a whole number as an integer."""
    if sec is None:
        return None
    tenths = round(sec / 60, 1)
    return int(tenths) if tenths.is_integer() else tenths


def _day(value: str | None) -> Cell:
    return None if value is None else Trusted(value)


@dataclass(frozen=True)
class RevisionDocument:
    header: list[tuple[str, Cell]]
    sheets: list[Sheet]
    file_stem: str


def _version(side: Mapping[str, Any], locale: str) -> str:
    return label("version_value", locale, **side)


def _summary(diff: Mapping[str, Any], gaps: Mapping[str, Any], locale: str) -> Sheet:
    counts = {d["day_type"]: d["stops"] for d in gaps.get("day_types", [])}
    rows: list[list[Cell]] = [
        [
            label(s["day_type"], locale),
            _day(s["before_date"]),
            _day(s["after_date"]),
            s["departures_before"],
            s["departures_after"],
            s["stops_ended"],
            s["last_earlier"],
            counts.get(s["day_type"]),
        ]
        for s in diff["day_types"]
    ]
    header = [
        label(key, locale)
        for key in (
            "day_type",
            "before_date",
            "after_date",
            "departures_before",
            "departures_after",
            "stops_ended",
            "last_earlier",
            "gap_stops",
        )
    ]
    return Sheet(label("sheet_summary", locale), [Table(header, rows, notes=[label("blank_is_unknown", locale)])])


def _hours(hours: Sequence[Mapping[str, int]], locale: str) -> str | None:
    if not hours:
        return None
    return label("hour_separator", locale).join(
        label("hour_change", locale, hour=h["hour"], change=h["after"] - h["before"]) for h in hours
    )


def _stops(diff: Mapping[str, Any], locale: str) -> Sheet:
    rows: list[list[Cell]] = [
        [
            s["stop_id"],
            s["stop_name"],
            label(s["day_type"], locale),
            s["before"],
            s["after"],
            s["after"] - s["before"],
            s["lost"],
            s["gained"],
            _clock(s["first_before"]),
            _clock(s["first_after"]),
            _clock(s["last_before"]),
            _clock(s["last_after"]),
            s["last_shift_min"],
            label("yes", locale) if s["ended"] else None,
            _hours(s["hours"], locale),
        ]
        for s in diff["stops"]
    ]
    header = [
        label(key, locale)
        for key in (
            "stop_id",
            "stop_name",
            "day_type",
            "departures_before",
            "departures_after",
            "change",
            "lost",
            "gained",
            "first_before",
            "first_after",
            "last_before",
            "last_after",
            "last_shift_min",
            "ended",
            "hours",
        )
    ]
    notes = [label("blank_is_unknown", locale), label("note_times", locale)]
    return Sheet(label("sheet_stops", locale), [capped(Table(header, rows, notes=notes), locale)])


def _gaps(gaps: Mapping[str, Any], locale: str) -> Sheet:
    rows: list[list[Cell]] = [
        [
            g["stop_id"],
            g["stop_name"],
            label(g["day_type"], locale),
            minutes(g["longest_gap_before"]),
            minutes(g["longest_gap_after"]),
            g["departures_before"],
            g["departures_after"],
        ]
        for g in gaps["stops"]
    ]
    header = [
        label(key, locale)
        for key in (
            "stop_id",
            "stop_name",
            "day_type",
            "gap_before",
            "gap_after",
            "band_departures_before",
            "band_departures_after",
        )
    ]
    criterion = label(
        "gap_criterion_value", locale, from_hour=gaps["from_hour"], to_hour=gaps["to_hour"], gap_min=gaps["gap_min"]
    )
    return Sheet(label("sheet_gaps", locale), [[criterion], capped(Table(header, rows), locale)])


def _tally(t: Mapping[str, Any] | None, locale: str) -> list[Cell]:
    if t is None:
        return [None, None, None, None]
    mark = label("mark_uncertain", locale) if t["uncertain"] else None
    return [t["observations"], t["on_time_pct"], t["mean_delay_sec"], mark]


_TALLY_KEYS = ("obs_{side}", "on_time_{side}", "delay_{side}", "uncertain_{side}")


def _routes(routes: Sequence[Mapping[str, Any]], locale: str) -> Sheet:
    rows: list[list[Cell]] = []
    classes: list[list[Cell]] = []
    lines: list[str] = []
    for by_day in routes:
        day = label(by_day["day_type"], locale)
        if not by_day["day_type_known"]:
            lines.append(label("unknown_day_type", locale, day_type=day))
        for r in by_day["routes"]:
            rows.append(
                [
                    day,
                    r["route_code"],
                    label(f"class_{r['route_class']}", locale),
                    r["trips_before"],
                    r["trips_after"],
                    _clock(r["last_before"]),
                    _clock(r["last_after"]),
                    r["main_stop_name"] or r["main_stop_id"],
                    minutes(r["longest_gap_before"]),
                    minutes(r["longest_gap_after"]),
                    *_tally(r["observed_before"], locale),
                    *_tally(r["observed_after"], locale),
                ]
            )
        for c in by_day["classes"]:
            classes.append(
                [
                    day,
                    label(f"class_{c['route_class']}", locale),
                    c["routes"],
                    *_tally(c["before"], locale),
                    *_tally(c["after"], locale),
                ]
            )
    tallies = [label(k.format(side=side), locale) for side in ("before", "after") for k in _TALLY_KEYS]
    header = [
        label(key, locale)
        for key in (
            "day_type",
            "route_code",
            "route_class",
            "trips_before",
            "trips_after",
            "last_before",
            "last_after",
            "main_stop",
            "gap_before",
            "gap_after",
        )
    ] + tallies
    first = routes[0] if routes else {}
    window = first.get("window")
    if window is None:
        lines.append(label("window_none", locale))
    else:
        lines.append(f"{label('window', locale)}: {label('window_value', locale, **window)}")
        if not first.get("complete") and first.get("full_through") is not None:
            lines.append(
                label("window_partial", locale, weeks_cap=first["weeks_cap"], full_through=first["full_through"])
            )
    notes = [label("blank_is_unknown", locale), label("note_observed", locale), label("note_times", locale)]
    blocks: list[Table | list[str]] = [lines, capped(Table(header, rows, notes=notes), locale)]
    if classes:
        class_header = [label("day_type", locale), label("route_class", locale), label("routes_count", locale)]
        blocks.append(Table(class_header + tallies, classes, label("classes_title", locale)))
    return Sheet(label("sheet_routes", locale), blocks)


def revision_document(
    diff: Mapping[str, Any],
    gaps: Mapping[str, Any],
    routes: Sequence[Mapping[str, Any]],
    *,
    agency_name: str,
    credit: str | None,
    rendered_at: str,
    locale: str,
) -> RevisionDocument:
    """The revision's *diff*, new *gaps* and each day type's *routes* (their
    JSON responses, every day type's stops in *diff* and *gaps*) laid out in
    *locale*."""
    locale = "en" if locale == "en" else "ja"
    revision = diff.get("revision")
    header: list[tuple[str, Cell]] = [
        (label("document", locale), label("title", locale)),
        (label("agency", locale), agency_name),
    ]
    if revision is not None:
        header += [
            (label("revision", locale), Trusted(revision["first_day"])),
            (label("before", locale), _version(revision["before"], locale)),
            (label("after", locale), _version(revision["after"], locale)),
        ]
    header.append(
        (
            label("gap_criterion", locale),
            label(
                "gap_criterion_value",
                locale,
                from_hour=gaps["from_hour"],
                to_hour=gaps["to_hour"],
                gap_min=gaps["gap_min"],
            ),
        )
    )
    if not diff["available"]:
        header.append((label("unavailable", locale), label(diff["reason"], locale)))
    header.append((label("method_version", locale), Trusted(METHOD_VERSION)))
    header.append((label("rendered_at", locale), jst_text(rendered_at)))
    if credit is not None:
        header.append((label("credit", locale), credit))

    first_day = revision["first_day"] if revision is not None else "none"
    stem = f"timetable_revision_{first_day}"
    if not diff["available"]:
        return RevisionDocument(header, [Sheet(label("sheet_summary", locale), [])], stem)
    definition = next((r["definition"] for r in routes if r.get("definition") is not None), None)
    stamp = (
        definitions_sheet(DefinitionMeta.model_validate(definition), locale)
        if definition is not None
        else Sheet("definitions", [[label("no_definition", locale)]])
    )
    sheets = [_summary(diff, gaps, locale), _stops(diff, locale), _gaps(gaps, locale), _routes(routes, locale), stamp]
    return RevisionDocument(header, sheets, stem)
