"""The places-to-monitor list as a workbook and a CSV, opened back."""

from __future__ import annotations

import csv
import io

from openpyxl import load_workbook

from api.office_files import MAX_CELL_CHARS, csv_text, workbook_bytes
from pipeline.agg_registry import METHOD_VERSION
from pipeline.reports.council_layout import council_document
from pipeline.reports.monitoring_layout import list_columns, monitoring_document
from tests.unit.test_council_office_files import _report

_FORMULA = '=HYPERLINK("http://example.com","駅前")'


def _reading(**figures) -> dict:
    return {
        "status": "listed",
        "tripped": ["gap", "departures"],
        "departures": 4,
        "per_hour": 0.67,
        "longest_gap_min": 95.0,
        "first_sec": 6 * 3600 + 600,
        "last_sec": 24 * 3600 + 40 * 60,
        "operators": [
            {
                "agency_id": 1,
                "agency_name": "A交通",
                "departures": 4,
                "per_hour": 0.67,
                "longest_gap_min": 95.0,
                "first_sec": 6 * 3600 + 600,
                "last_sec": 24 * 3600 + 40 * 60,
            }
        ],
        "excluded": [{"agency_id": 2, "agency_name": "+Bバス", "reason": "not_built"}],
        **figures,
    }


def _payload(compare: str | None = None) -> dict:
    place = {
        "place_id": "00ab12cd34ef5678",
        "name": _FORMULA,
        "lat": 34.39612,
        "lon": 132.47531,
        **_reading(),
        "compare": None,
        "change": None,
    }
    if compare is not None:
        place["compare"] = _reading(status="clear", tripped=[], longest_gap_min=None, departures=13, per_hour=2.17)
        place["change"] = "newly_listed"
    return {
        "date": "2026-06-10",
        "compare": compare,
        "day_type": "weekday",
        "from_hour": 10,
        "to_hour": 16,
        "max_gap_min": 60,
        "min_departures": 2.0,
        "method_version": METHOD_VERSION,
        "rendered_at": "2026-06-11T01:00:00+00:00",
        "places": [place],
        "timetables": [
            {
                "date": "2026-06-10",
                "agency_id": 1,
                "agency_name": "A交通",
                "status": "ok",
                "static_version_id": "gtfs_static_20260401",
                "typical_day": "2026-04-01",
            },
            {
                "date": "2026-06-10",
                "agency_id": 2,
                "agency_name": "+Bバス",
                "status": "not_built",
                "static_version_id": "gtfs_static_20260501",
                "typical_day": None,
            },
        ],
    }


def _sheet_rows(workbook: bytes, index: int) -> list[tuple]:
    wb = load_workbook(io.BytesIO(workbook))
    return [tuple(c.value for c in row) for row in wb.worksheets[index].iter_rows()]


def _cells(workbook: bytes, index: int) -> list:
    wb = load_workbook(io.BytesIO(workbook))
    return [c for row in wb.worksheets[index].iter_rows() for c in row]


def test_the_workbook_header_states_the_basis_of_the_list():
    doc = monitoring_document(_payload("2025-06-11"), credits=["出典: 広島県"], locale="ja")
    header = dict(doc.header)
    assert header["基準日"] == "2026-06-10" and header["比較日"] == "2025-06-11"
    assert header["曜日区分"] == "平日" and header["時間帯"] == "10:00〜16:00"
    assert header["最長間隔の基準"] == "60分を超える"
    assert header["発車本数の基準"] == "1時間あたり2本未満"
    assert header["算出方法"] == METHOD_VERSION
    assert header["データ出典"] == "出典: 広島県"
    assert [sheet.name for sheet in doc.sheets] == ["一覧", "事業者別", "時刻表"]


def test_a_formula_shaped_name_stays_text_and_figures_stay_numbers():
    doc = monitoring_document(_payload("2025-06-11"), credits=[], locale="ja")
    rows = _sheet_rows(workbook_bytes(doc), 0)
    head = rows.index(tuple(list_columns(True, "ja")))
    row = dict(zip(list_columns(True, "ja"), rows[head + 1], strict=True))
    assert row["場所名"] == "'" + _FORMULA
    assert row["除外した事業者"] == "'+Bバス（時刻表がまだ集計されていない）"
    assert (row["緯度"], row["経度"]) == (34.39612, 132.47531)
    assert (row["1時間あたりの発車本数"], row["時間帯の発車本数"], row["最長間隔（分）"]) == (0.67, 4, 95.0)
    assert (row["始発"], row["終発"]) == ("6:10", "24:40")
    assert row["該当した基準"] == "最長間隔、発車本数"
    assert row["比較日の最長間隔（分）"] is None
    assert row["比較日の判定"] == "該当なし" and row["変化"] == "新たに該当"
    assert not any(c.data_type == "f" for index in range(3) for c in _cells(workbook_bytes(doc), index))


def test_the_operator_sheet_names_the_excluded_operator_and_why():
    doc = monitoring_document(_payload(), credits=[], locale="en")
    rows = _sheet_rows(workbook_bytes(doc), 1)
    body = [r[:6] for r in rows if r[0] == "00ab12cd34ef5678"]
    assert body == [
        ("00ab12cd34ef5678", "'" + _FORMULA, "2026-06-10", "A交通", "read", 0.67),
        ("00ab12cd34ef5678", "'" + _FORMULA, "2026-06-10", "'+Bバス", "timetable not built yet", None),
    ]
    timetables = _sheet_rows(workbook_bytes(doc), 2)
    assert ("2026-06-10", "'+Bバス", "timetable not built yet", "gtfs_static_20260501", None) in timetables


def test_the_csv_is_the_list_with_its_preamble_and_every_text_inert():
    doc = monitoring_document(_payload(), credits=["=出典"], locale="ja")
    text = csv_text(doc, doc.listing, doc.notes)
    assert text.startswith("﻿")
    rows = list(csv.reader(io.StringIO(text.removeprefix("﻿"))))
    head = rows.index(list_columns(False, "ja"))
    assert all(len(r) == 1 for r in rows[:head])
    assert f"算出方法: {METHOD_VERSION}" in [r[0] for r in rows[:head]]
    assert "データ出典: =出典" in [r[0] for r in rows[:head]]
    row = dict(zip(rows[head], rows[head + 1], strict=True))
    assert row["場所名"] == "'" + _FORMULA
    assert row["最長間隔（分）"] == "95.0" and row["終発"] == "24:40"


def test_a_blank_figure_is_an_empty_cell_not_zero():
    payload = _payload()
    payload["places"][0].update(longest_gap_min=None, first_sec=None, last_sec=None)
    doc = monitoring_document(payload, credits=[], locale="ja")
    rows = _sheet_rows(workbook_bytes(doc), 0)
    head = rows.index(tuple(list_columns(False, "ja")))
    row = dict(zip(list_columns(False, "ja"), rows[head + 1], strict=True))
    assert (row["最長間隔（分）"], row["始発"], row["終発"]) == (None, None, None)


def test_an_unknown_place_does_not_read_as_tripping_the_tests():
    payload = _payload()
    payload["places"][0].update(status="unknown")
    doc = monitoring_document(payload, credits=[], locale="ja")
    row = dict(zip(doc.listing.header, doc.listing.rows[0], strict=True))
    assert row["判定"] == "判定できない"
    assert row["該当した基準"] == "読めた事業者だけで：最長間隔、発車本数"


def test_the_csv_names_an_operator_excluded_from_every_place_it_serves():
    # Bバス is not built and serves no listed place: only the header names it.
    payload = _payload()
    payload["places"][0]["excluded"] = []
    doc = monitoring_document(payload, credits=[], locale="ja")
    text = csv_text(doc, doc.listing, doc.notes, [doc.by_operator, doc.timetables])
    rows = list(csv.reader(io.StringIO(text.removeprefix("\ufeff"))))
    head = rows.index(list_columns(False, "ja"))
    assert ["除外した事業者（2026-06-10）: +Bバス（時刻表がまだ集計されていない）"] in rows[:head]
    # The operators' figures and the timetables follow the list in the CSV too.
    assert ["場所ID", "場所名", "日付", "事業者", "時刻表の状態"] == rows[head + 3][:5]
    assert ["日付", "事業者", "時刻表の状態", "時刻表の版", "代表日"] in rows


def test_a_coordinate_keeps_its_decimals_and_a_council_percentage_its_tenth():
    doc = monitoring_document(_payload(), credits=[], locale="ja")
    lat = next(c for c in _cells(workbook_bytes(doc), 0) if c.value == 34.39612)
    assert lat.number_format == "0.0####"
    # The council report's on-time rate, rounded to a tenth, keeps its one
    # required decimal: 80.0 shows as 80.0, not 80.
    council = council_document(_report(), agency_name="A交通", credit=None, locale="ja")
    on_time = next(c for c in _cells(workbook_bytes(council), 0) if c.value == 80.0)
    assert on_time.number_format == "0.0####"


def test_a_place_with_no_name_is_an_empty_cell():
    payload = _payload()
    payload["places"][0]["name"] = None
    doc = monitoring_document(payload, credits=[], locale="ja")
    rows = _sheet_rows(workbook_bytes(doc), 0)
    head = rows.index(tuple(list_columns(False, "ja")))
    assert dict(zip(list_columns(False, "ja"), rows[head + 1], strict=True))["場所名"] is None


def test_a_csv_cell_is_capped_and_cleaned_like_a_workbook_cell():
    payload = _payload()
    payload["places"][0]["name"] = "駅\x00前" + "あ" * 5000
    doc = monitoring_document(payload, credits=[], locale="ja")
    rows = list(csv.reader(io.StringIO(csv_text(doc, doc.listing).removeprefix("\ufeff"))))
    head = rows.index(list_columns(False, "ja"))
    name = dict(zip(rows[head], rows[head + 1], strict=True))["場所名"]
    assert name.startswith("駅前") and len(name) == MAX_CELL_CHARS
