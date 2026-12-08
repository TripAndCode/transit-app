"""An experiment's comparison as a workbook, opened back with openpyxl."""

from __future__ import annotations

import io

from openpyxl import load_workbook

from api.office_files import workbook_bytes
from pipeline.agg_registry import METHOD_VERSION
from pipeline.reports.definition import resolve_definition_meta
from pipeline.reports.experiment_layout import experiment_document
from pipeline.reports.formats import PRESETS

_FORMULA = '=HYPERLINK("http://example.com","T")'


def _cell(**figures) -> dict:
    cell = {
        "samples": 400,
        "days_observed": 7,
        "shown": True,
        "reason": None,
        "on_time_pct": 82.5,
        "on_time_ci_low": 78.4,
        "on_time_ci_high": 86.0,
        "on_time_ci_half_width": 3.8,
        "avg_delay_min": 1.2,
        "avg_delay_ci_low": 0.9,
        "avg_delay_ci_high": 1.5,
        "observed_trips": 70,
        "coverage_planned_trips": 70,
        "coverage_pct": 100.0,
        "clamp_pct": 0.0,
        "planned_trips": 70,
        "plan_days": 7,
        "planned_trips_per_day": 10.0,
        "planned_reason": None,
        "service_delivered_pct": None,
        "service_delivered_ci_low": None,
        "service_delivered_ci_high": None,
        "service_delivered_reason": "feed_cannot_report",
    }
    cell.update(figures)
    return cell


_WITHHELD = _cell(
    shown=False,
    reason="ci_wide",
    on_time_pct=None,
    on_time_ci_low=None,
    on_time_ci_high=None,
    on_time_ci_half_width=9.1,
    avg_delay_min=None,
    avg_delay_ci_low=None,
    avg_delay_ci_high=None,
)


def _diff(value=None, reason=None):
    return {"value": value, "ci_low": None, "ci_high": None, "reason": reason}


def _response(**overrides) -> dict:
    definition = resolve_definition_meta("on_time", 60, 300).model_dump(mode="json")
    response = {
        "id": 3,
        "name": "駅前シャトル実証",
        "start_date": "2026-04-01",
        "end_date": "2026-04-30",
        "pre_days": 28,
        "post_days": 28,
        "preset": "standard_m1_p5",
        "early_tolerance_sec": 60,
        "late_tolerance_sec": 300,
        "from_hour": 10,
        "to_hour": 16,
        "gap_threshold_min": 60,
        "min_interval_days": 7,
        "periods": [
            {
                "key": "pre",
                "from": "2026-03-04",
                "to": "2026-03-31",
                "requested_to": "2026-03-31",
                "status": "ok",
                "days": 28,
            },
            {
                "key": "during",
                "from": "2026-04-01",
                "to": "2026-04-30",
                "requested_to": "2026-04-30",
                "status": "ok",
                "days": 30,
            },
            {
                "key": "post",
                "from": "2026-05-01",
                "to": "2026-05-28",
                "requested_to": "2026-05-28",
                "status": "not_started",
                "days": 0,
            },
        ],
        "operators": [
            {
                "agency_id": 7,
                "agency_name": "A交通",
                "routes": [
                    {
                        "route_code": _FORMULA,
                        "route_short_name": "1",
                        "route_long_name": "駅前線",
                        "role": "treated",
                        "cells": {"pre": _cell(), "during": _cell(on_time_pct=88.0), "post": None},
                    },
                ],
                "definition": definition,
                "footnotes": ["値の根拠：フィードの予測遅延"],
            },
            {
                "agency_id": 9,
                "agency_name": "Bバス",
                "routes": [
                    {
                        "route_code": "X",
                        "route_short_name": None,
                        "route_long_name": None,
                        "role": "control",
                        "cells": {"pre": _WITHHELD, "during": _WITHHELD, "post": None},
                    },
                ],
                "definition": None,
                "footnotes": [],
            },
        ],
        "pairs": [
            {
                "treated": {"agency_id": 7, "route_code": _FORMULA},
                "control": {"agency_id": 9, "route_code": "X"},
                "same_operator": False,
                "differences": {
                    "during": {
                        "on_time_pp": _diff(reason="cross_operator"),
                        "avg_delay_min": _diff(reason="cross_operator"),
                        "service_delivered_pp": _diff(reason="cross_operator"),
                        "planned_trips_per_day": _diff(value=2.5),
                    },
                    "post": {
                        "on_time_pp": _diff(reason="cross_operator"),
                        "avg_delay_min": _diff(reason="cross_operator"),
                        "service_delivered_pp": _diff(reason="cross_operator"),
                        "planned_trips_per_day": _diff(reason="period_missing"),
                    },
                },
            }
        ],
        "hub": {
            "place_id": "p1",
            "name": "駅前",
            "stops": [{"agency_id": 7, "stop_id": "S1"}],
            "cells": {
                "pre": {"gap_hours_per_day": 1.5, "days": 28, "unknown_days": {}},
                "during": {"gap_hours_per_day": None, "days": 30, "unknown_days": {"not_built": 2}},
                "post": None,
            },
        },
        "comparability": {"min_coverage_pct": 70.0, "max_ci_half_width_pp": 3.0, "max_clamp_pct": 5.0},
    }
    response.update(overrides)
    return response


def _doc(locale="ja", **kwargs):
    return experiment_document(
        _response(), credits=["出典: テスト"], rendered_at="2026-06-01T00:00:00+00:00", locale=locale, **kwargs
    )


def _rows(doc, sheet: str) -> list[tuple]:
    wb = load_workbook(io.BytesIO(workbook_bytes(doc)))
    return [tuple(c.value for c in row) for row in wb[sheet].iter_rows()]


def _table(rows: list[tuple], first: str) -> list[dict]:
    head = next(i for i, r in enumerate(rows) if r[0] == first)
    return [dict(zip(rows[head], r, strict=False)) for r in rows[head + 1 :] if r[1] is not None]


def test_the_workbook_has_a_sheet_for_each_part_and_each_operators_definitions():
    wb = load_workbook(io.BytesIO(workbook_bytes(_doc())))
    assert wb.sheetnames == ["系統", "差", "結節点", "definitions 7", "definitions 9", "比較の条件"]


def test_the_header_states_the_experiment_its_periods_and_definition():
    header = dict(_doc().header)
    assert header["実証運行"] == "駅前シャトル実証"
    assert header["実証期間"] == "2026-04-01 〜 2026-04-30"
    assert header["実証前"] == "2026-03-04 〜 2026-03-31"
    assert header["実証後"] == "未開始"
    assert header["定時の定義"] == "業界標準"
    assert header["データ出典"] == "出典: テスト"
    assert header["算出方法"] == METHOD_VERSION


def test_each_route_and_period_is_a_row_with_its_figures_and_their_intervals():
    rows = _table(_rows(_doc(), "系統"), "事業者")
    assert len(rows) == 6
    during = next(r for r in rows if r["期間"] == "実証中" and r["区分"] == "対象")
    assert during["定時率(%)"] == 88.0 and during["定時率95%信頼区間下限(%)"] == 78.4
    assert during["系統名"] == "1 駅前線" and during["計画便数（1日あたり）"] == 10.0


def test_a_withheld_figure_is_an_empty_cell_with_its_reason_in_words():
    rows = _table(_rows(_doc(), "系統"), "事業者")
    control = next(r for r in rows if r["系統コード"] == "X" and r["期間"] == "実証前")
    assert control["定時率(%)"] is None and control["平均遅延(分)"] is None
    assert control["定時率・平均遅延を示さない理由"] == "定時率の95%信頼区間が広すぎます"
    assert control["定時率95%信頼区間の半幅(ポイント)"] == 9.1
    assert control["運行実施率(%)"] is None
    assert control["運行実施率を示さない理由"] == "フィードが運休を報告できません"


def test_a_period_not_started_has_no_figures_and_says_so():
    rows = _table(_rows(_doc(), "系統"), "事業者")
    post = next(r for r in rows if r["期間"] == "実証後" and r["区分"] == "対象")
    assert post["観測数"] is None and post["定時率(%)"] is None and post["集計した最終日"] is None
    assert post["期間の状態"] == "未開始"
    assert post["定時率・平均遅延を示さない理由"] == "期間が未開始または未定義です"


def test_no_cross_operator_difference_of_a_feed_figure_only_the_reason():
    rows = _table(_rows(_doc(), "差"), "対象系統の事業者")
    during = [r for r in rows if r["期間"] == "実証中−実証前"]
    feed = [r for r in during if r["指標"] != "計画便数（1日あたり）"]
    assert len(feed) == 3
    for row in feed:
        assert row["差"] is None and row["同じ事業者"] == "いいえ"
        assert row["差を示さない理由"] == "事業者が異なり、この値は各事業者のフィードにもとづくため差を取りません"
    planned = next(r for r in during if r["指標"] == "計画便数（1日あたり）")
    assert planned["差"] == 2.5 and planned["差を示さない理由"] is None
    post = next(r for r in rows if r["期間"] == "実証後−実証前" and r["指標"] == "計画便数（1日あたり）")
    assert post["差"] is None and post["差を示さない理由"] == "比べる期間がありません"


def test_the_hubs_unknown_period_is_empty_never_zero_and_counts_why():
    rows = _rows(_doc(), "結節点")
    head = next(i for i, r in enumerate(rows) if r[0] == "期間")
    by_period = {r[0]: dict(zip(rows[head], r, strict=False)) for r in rows[head + 1 : head + 4]}
    assert by_period["実証前"]["運行空白時間（1日平均・時間）"] == 1.5
    assert by_period["実証中"]["運行空白時間（1日平均・時間）"] is None
    assert by_period["実証中"]["運行本数の集計が未作成の事業者がある日"] == 2
    # A reason no day of a read period met counts no day, not an unknown one.
    assert by_period["実証中"]["有効な時刻表のない事業者がある日"] == 0
    assert by_period["実証前"]["有効な時刻表のない事業者がある日"] == 0
    assert by_period["実証後"]["日数"] is None


def test_each_operators_definitions_sheet_carries_its_stamp_or_says_it_has_none():
    stamped = _rows(_doc(), "definitions 7")
    assert ("算出方法", METHOD_VERSION) in [r[:2] for r in stamped]
    assert ("値の根拠：フィードの予測遅延",) in [r[:1] for r in stamped]
    unstamped = [r[0] for r in _rows(_doc(), "definitions 9")]
    assert "集計した期間がないため、定義の記録はありません。" in unstamped


def test_the_comparability_sheet_states_the_thresholds_and_the_cross_operator_rule():
    rows = _rows(_doc(), "比較の条件")
    assert ("観測カバー率の下限(%)", 70.0) in [r[:2] for r in rows]
    assert any(r[0] and r[0].startswith("定時率・平均遅延・運行実施率は") for r in rows)


def test_a_formula_shaped_route_code_is_inert_text():
    rows = _table(_rows(_doc(), "系統"), "事業者")
    assert rows[0]["系統コード"] == "'" + _FORMULA
    wb = load_workbook(io.BytesIO(workbook_bytes(_doc())))
    assert not any(c.data_type == "f" for ws in wb.worksheets for row in ws.iter_rows() for c in row)


def test_english_on_request():
    doc = _doc("en")
    wb = load_workbook(io.BytesIO(workbook_bytes(doc)))
    assert wb.sheetnames == ["routes", "differences", "hub", "definitions 7", "definitions 9", "comparability"]
    rows = _table(_rows(doc, "differences"), "Treated route's operator")
    assert rows[0]["Why no difference"].startswith("Different operators")


def test_the_results_preset_lays_out_the_routes_in_its_columns():
    preset = PRESETS["jissho_kekka"]
    doc = _doc(layout=preset)
    assert doc.sheets[0].blocks[0].header == [c.header_ja for c in preset.columns]
    assert dict(doc.header)["様式"] == "実証運行 結果表"
    assert doc.file_stem == "experiment_3_standard_m1_p5_jissho_kekka"


def test_the_results_preset_keeps_each_withheld_figures_reason_and_the_periods_state():
    preset = PRESETS["jissho_kekka"]
    rows = _table(_rows(_doc(layout=preset), "系統"), "事業者")
    control = next(r for r in rows if r["系統"] == "X" and r["期間"] == "実証前")
    assert control["運行実施率（％）"] is None
    assert control["運行実施率を示さない理由"] == "フィードが運休を報告できません"
    post = next(r for r in rows if r["期間"] == "実証後" and r["系統"] != "X")
    assert post["期間の状態"] == "未開始" and post["集計した最終日"] is None
    assert post["計画便数を示さない理由"] == "期間が未開始または未定義です"
