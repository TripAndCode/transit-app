"""A timetable revision (the 減便 tracker) as a workbook, opened back with
openpyxl."""

from __future__ import annotations

import io

from openpyxl import load_workbook

from api.office_files import workbook_bytes
from pipeline.agg_registry import METHOD_VERSION
from pipeline.reports.definition import resolve_definition_meta
from pipeline.reports.revision_layout import revision_document

_FORMULA = '=HYPERLINK("http://example.com","S")'
_REVISION = {
    "first_day": "2026-04-01",
    "before": {"version": "A", "content": "0123abcd", "first_day": "2026-01-01", "last_day": "2026-03-31"},
    "after": {"version": "B", "content": "89efcdab", "first_day": "2026-04-01", "last_day": "2026-12-31"},
}


def _diff(**overrides) -> dict:
    diff = {
        "available": True,
        "reason": None,
        "revision": _REVISION,
        "day_types": [
            {
                "day_type": "weekday",
                "before_date": "2026-03-31",
                "after_date": "2026-04-01",
                "departures_before": 9,
                "departures_after": 6,
                "stops_ended": 0,
                "last_earlier": 3,
            },
            {
                "day_type": "saturday",
                "before_date": "2026-03-28",
                "after_date": None,
                "departures_before": 3,
                "departures_after": None,
                "stops_ended": None,
                "last_earlier": None,
            },
        ],
        "stops": [
            {
                "stop_id": "S1",
                "stop_name": _FORMULA,
                "day_type": "weekday",
                "before": 3,
                "after": 2,
                "lost": 1,
                "gained": 0,
                "first_before": 7 * 3600,
                "first_after": 7 * 3600,
                "last_before": 24 * 3600 + 600,
                "last_after": 21 * 3600 + 600,
                "last_shift_min": -180,
                "ended": False,
                "hours": [{"hour": 24, "before": 1, "after": 0}],
            }
        ],
    }
    diff.update(overrides)
    return diff


_GAPS = {
    "available": True,
    "from_hour": 10,
    "to_hour": 16,
    "gap_min": 60,
    "day_types": [{"day_type": "weekday", "stops": 1}, {"day_type": "saturday", "stops": None}],
    "stops": [
        {
            "stop_id": "S1",
            "stop_name": _FORMULA,
            "day_type": "weekday",
            "departures_before": 4,
            "departures_after": 2,
            "longest_gap_before": 3000,
            "longest_gap_after": 5430,
        }
    ],
}


def _tally(observations, on_time=None, delay=None, uncertain=False):
    return {"observations": observations, "on_time_pct": on_time, "mean_delay_sec": delay, "uncertain": uncertain}


def _routes(with_window: bool) -> list[dict]:
    definition = resolve_definition_meta("on_time", 60, 300).model_dump(mode="json") if with_window else None
    route = {
        "route_code": "R1",
        "route_class": "cut",
        "trips_before": 10,
        "trips_after": 7,
        "last_before": 22 * 3600,
        "last_after": 21 * 3600,
        "main_stop_id": "S1",
        "main_stop_name": "駅前",
        "longest_gap_before": 3600,
        "longest_gap_after": None,
        "observed_before": _tally(300, 81.2, 45.0) if with_window else None,
        "observed_after": _tally(12) if with_window else None,
    }
    return [
        {
            "available": True,
            "day_type": "weekday",
            "day_type_known": True,
            "weeks_cap": 4,
            "complete": False,
            "full_through": "2026-04-28",
            "window": {
                "weeks": 1,
                "before_first": "2026-03-25",
                "before_last": "2026-03-31",
                "after_first": "2026-04-01",
                "after_last": "2026-04-07",
            }
            if with_window
            else None,
            "routes": [route],
            "classes": [],
            "definition": definition,
        },
        {
            "available": True,
            "day_type": "saturday",
            "day_type_known": False,
            "window": None,
            "routes": [],
            "classes": [],
            "definition": definition,
        },
    ]


def _doc(locale="ja", diff=None, with_window=True):
    return revision_document(
        diff or _diff(),
        _GAPS,
        _routes(with_window),
        agency_name="A交通",
        credit="出典: テスト",
        rendered_at="2026-04-10T00:00:00+00:00",
        locale=locale,
    )


def _rows(doc, sheet: str) -> list[tuple]:
    wb = load_workbook(io.BytesIO(workbook_bytes(doc)))
    return [tuple(c.value for c in row) for row in wb[sheet].iter_rows()]


def _table(rows: list[tuple], first: str) -> list[dict]:
    head = next(i for i, r in enumerate(rows) if r[0] == first)
    out = []
    for r in rows[head + 1 :]:
        if r[0] is None or all(v is None for v in r[1:]):
            break
        out.append(dict(zip(rows[head], r, strict=False)))
    return out


def test_the_workbook_has_a_sheet_for_each_part_of_the_tracker():
    wb = load_workbook(io.BytesIO(workbook_bytes(_doc())))
    assert wb.sheetnames == ["曜日区分", "停留所", "新たな運行空白", "系統", "definitions"]


def test_the_header_names_both_versions_and_the_gap_criterion():
    header = dict(_doc().header)
    assert header["改正日"] == "2026-04-01"
    assert header["改正前の時刻表"] == "A（0123abcd、2026-01-01〜2026-03-31）"
    assert header["新たな運行空白の基準"].startswith("10:00〜16:00")
    assert header["算出方法"] == METHOD_VERSION


def test_a_day_type_without_a_typical_day_leaves_its_counts_empty_not_zero():
    rows = {r["曜日区分"]: r for r in _table(_rows(_doc(), "曜日区分"), "曜日区分")}
    assert rows["平日"]["改正後の発車数"] == 6 and rows["平日"]["新たな運行空白のある停留所"] == 1
    saturday = rows["土曜"]
    assert saturday["改正後の発車数"] is None and saturday["発車がなくなった停留所"] is None
    assert saturday["新たな運行空白のある停留所"] is None


def test_a_stops_times_keep_past_midnight_and_its_name_is_inert():
    (stop,) = _table(_rows(_doc(), "停留所"), "停留所ID")
    assert stop["停留所名"] == "'" + _FORMULA
    assert (stop["改正前の最終"], stop["改正後の最終"]) == ("24:10", "21:10")
    assert stop["時間帯ごとの増減"] == "24時台 -1" and stop["発車がなくなった"] is None
    wb = load_workbook(io.BytesIO(workbook_bytes(_doc())))
    assert not any(c.data_type == "f" for ws in wb.worksheets for row in ws.iter_rows() for c in row)


def test_a_new_gap_is_in_minutes():
    (gap,) = _table(_rows(_doc(), "新たな運行空白"), "停留所ID")
    assert (gap["改正前の最も長い間隔(分)"], gap["改正後の最も長い間隔(分)"]) == (50, 90.5)


def test_a_withheld_or_unobserved_route_figure_is_an_empty_cell():
    (route,) = _table(_rows(_doc(), "系統"), "曜日区分")
    assert route["変化"] == "減便" and route["改正後の最も長い間隔(分)"] is None
    assert route["改正前の定時率(%)"] == 81.2
    assert route["改正後の観測数"] == 12 and route["改正後の定時率(%)"] is None
    (unobserved,) = _table(_rows(_doc(with_window=False), "系統"), "曜日区分")
    assert unobserved["改正前の観測数"] is None and unobserved["改正前の定時率(%)"] is None


def test_the_routes_sheet_names_the_weeks_and_a_day_type_it_cannot_compare():
    lines = [r[0] for r in _rows(_doc(), "系統") if r[0]]
    assert any(line.startswith("観測を比べる期間: 1週") for line in lines)
    assert any(line.startswith("土曜：時刻表から代表日を決められない") for line in lines)


def test_the_definitions_sheet_carries_the_stamp_or_says_there_is_none():
    assert ("算出方法", METHOD_VERSION) in [r[:2] for r in _rows(_doc(), "definitions")]
    unstamped = [r[0] for r in _rows(_doc(with_window=False), "definitions")]
    assert "観測の値がないため、定義の記録はありません。" in unstamped


def test_no_comparison_leaves_only_the_header_saying_why():
    doc = _doc("en", diff=_diff(available=False, reason="no_calendar", day_types=[], stops=[]))
    assert dict(doc.header)["Why there is no comparison"].startswith("The service calendar")
    assert [s.name for s in doc.sheets] == ["day types"]
