"""The Routes screen's table as a workbook, opened back with openpyxl."""

from __future__ import annotations

import io

from openpyxl import load_workbook

from api.office_files import workbook_bytes
from pipeline.agg_registry import METHOD_VERSION
from pipeline.reports.definition import resolve_definition_meta
from pipeline.reports.formats import PRESETS
from pipeline.reports.route_table_layout import route_table_document

_FORMULA = '=HYPERLINK("http://example.com","1")'


def _report(**overrides) -> dict:
    report = {
        "report_type": "route_table",
        "rendered_at": "2026-05-15T00:00:00Z",
        "text": "",
        "rows": [
            ["R1", "2.67", "60.0", "40.0", 40, 100, "0.0", True, 9.5],
            [_FORMULA, "1.10", "92.5", "2.0", 1, 50, None, False, None],
        ],
        "ctx": {"from": "2026-05-01", "to": "2026-05-14", "dow": "all", "time_band": "all", "service": "all"},
        "scope_applied": {"from": True, "to": True},
        "definition": resolve_definition_meta("route_table", 60, 300).model_dump(mode="json"),
        "rows_total": 7,
        "reliable_min_samples": 30,
        "retired_rows": 2,
        "zero_delay_rows": None,
        "sort": "avg",
        "order": "worst",
        "reference": {
            "samples": 900,
            "window_from": "2026-02-01",
            "window_to": "2026-04-30",
            "days": 89,
            "days_selected": 89,
            "days_collected": 89,
            "min_days": 28,
            "min_samples": 30,
            "reason": None,
            "routes": {
                "R1": {"on_time_pct": 71.2, "avg_min": 1.9, "late5_pct": 20.0, "samples": 800, "reason": None},
                _FORMULA: {
                    # A withheld reference prints its reason even if a
                    # figure rides along with it.
                    "on_time_pct": 55.0,
                    "avg_min": 3.0,
                    "late5_pct": None,
                    "samples": 12,
                    "reason": "insufficient_samples",
                },
            },
        },
    }
    report.update(overrides)
    return report


def _doc(locale="ja", layout=None, include_retired=False, include_zero_delay=False, **overrides):
    kwargs = {} if layout is None else {"layout": layout}
    return route_table_document(
        _report(**overrides),
        agency_name="A交通",
        credit="出典: テスト",
        min_samples=30,
        include_retired=include_retired,
        include_zero_delay=include_zero_delay,
        locale=locale,
        **kwargs,
    )


def _rows(doc, sheet=0) -> list[tuple]:
    wb = load_workbook(io.BytesIO(workbook_bytes(doc)))
    return [tuple(c.value for c in row) for row in wb.worksheets[sheet].iter_rows()]


def _table(rows: list[tuple], first: str) -> list[dict]:
    head = next(i for i, r in enumerate(rows) if r[0] == first)
    out = []
    for r in rows[head + 1 :]:
        if r[0] is None or r[1] is None:
            break
        out.append(dict(zip(rows[head], r, strict=False)))
    return out


def test_the_workbook_has_the_routes_sheet_and_the_definitions_sheet():
    wb = load_workbook(io.BytesIO(workbook_bytes(_doc())))
    assert wb.sheetnames == ["系統", "definitions"]


def test_the_header_states_the_period_floor_rows_and_method():
    header = dict(_doc().header)
    assert header["対象期間"] == "2026-05-01 〜 2026-05-14"
    assert header["並び順"] == "平均遅延（注意が必要な系統から）"
    assert header["一覧に載せる系統"] == "観測30回以上の系統"
    assert header["載せた系統数"] == "2系統（条件に合う7系統のうち）"
    assert header["除いた系統（現在の時刻表にない）"] == 2
    assert header["除いた系統（遅延がすべて0秒）"] is None
    assert header["参照期間"] == "2026-02-01 〜 2026-04-30（89日間）"
    assert header["算出方法"] == METHOD_VERSION


def test_figures_are_numbers_and_the_low_confidence_flag_is_a_mark():
    first = _table(_rows(_doc()), "系統コード")[0]
    assert first["系統コード"] == "R1"
    assert (first["平均遅延(分)"], first["定時率(%)"], first["観測数"]) == (2.67, 60.0, 100)
    assert first["誤差大"] == "誤差大" and first["誤差(±ポイント)"] == 9.5
    assert first["参照期間の定時率(%)"] == 71.2 and first["参照期間の値を示さない理由"] is None


def test_an_unknown_figure_is_an_empty_cell_and_a_withheld_reference_is_words_not_a_number():
    second = _table(_rows(_doc()), "系統コード")[1]
    assert second["早発率(%)"] is None and second["誤差(±ポイント)"] is None
    assert second["誤差大"] is None
    assert second["参照期間の定時率(%)"] is None and second["参照期間の平均遅延(分)"] is None
    assert second["参照期間の値を示さない理由"] == "観測が12回で、必要な30回に満たない"


def test_a_formula_shaped_route_code_is_inert_text():
    second = _table(_rows(_doc()), "系統コード")[1]
    assert second["系統コード"] == "'" + _FORMULA
    wb = load_workbook(io.BytesIO(workbook_bytes(_doc())))
    assert not any(c.data_type == "f" for ws in wb.worksheets for row in ws.iter_rows() for c in row)


def test_the_definitions_sheet_carries_the_stamp():
    rows = _rows(_doc(), 1)
    assert ("算出方法", METHOD_VERSION, None) in [r[:3] for r in rows]


def test_english_on_request():
    doc = _doc("en")
    assert dict(doc.header)["Method version"] == METHOD_VERSION
    second = _table(_rows(doc), "Route code")[1]
    assert second["Why no reference figure"] == "12 observations, under the 30 needed"


def test_a_report_without_a_reference_leaves_its_columns_empty():
    doc = _doc(reference=None)
    assert "参照期間" not in dict(doc.header)
    first = _table(_rows(doc), "系統コード")[0]
    assert first["参照期間の定時率(%)"] is None and first["参照期間の値を示さない理由"] is None


def test_the_plan_preset_lays_out_its_columns_with_their_number_formats():
    preset = PRESETS["keikaku_hyoka"]
    doc = _doc(layout=preset)
    assert doc.sheets[0].blocks[0].header == [c.header_ja for c in preset.columns]
    assert dict(doc.header)["様式"] == preset.title("ja")
    assert doc.file_stem == "route_table_2026-05-01_2026-05-14_keikaku_hyoka"
    wb = load_workbook(io.BytesIO(workbook_bytes(doc)))
    cell = next(c for row in wb.worksheets[0].iter_rows() for c in row if c.value == 60.0)
    assert cell.number_format == "0.0"


def test_routes_kept_on_request_read_as_included_not_left_out():
    header = dict(_doc(include_retired=True, include_zero_delay=True, zero_delay_rows=1).header)
    assert header["含めた系統（現在の時刻表にない）"] == 2
    assert header["含めた系統（遅延がすべて0秒）"] == 1
    assert not any(name.startswith("除いた系統") for name in header)
