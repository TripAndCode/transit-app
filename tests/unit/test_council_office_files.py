"""The council report as a workbook and as slides, opened back with openpyxl
and python-pptx."""

from __future__ import annotations

import io
from datetime import date, datetime, timezone

import pytest
from openpyxl import load_workbook
from pptx import Presentation

from api.office_files import slides_bytes, workbook_bytes
from pipeline.agg_registry import METHOD_VERSION
from pipeline.data_sources import credit_line
from pipeline.query.formatter import format_council_summary_text
from pipeline.reports.council_layout import (
    SLIDE_CELL_CHARS,
    SLIDE_NOTE_LINES,
    SLIDE_TABLE_ROWS,
    SnapshotStamp,
    council_document,
)
from pipeline.reports.definition import SourceMix, TimetableVersion, resolve_definition_meta
from tests.unit.test_council_corridors_text import _corridor, _section, _shown

_DEFINITION = resolve_definition_meta("council_summary", 60, 300).model_copy(
    update={
        "built_at": datetime(2026, 3, 1, 18, 30, tzinfo=timezone.utc),
        "timetable_versions": [TimetableVersion(agency_id=7, name="20260101", fetched_on=date(2026, 1, 1), days=28)],
        "source_mix": [SourceMix(agency_id=7, archive_days=20, live_days=8, none_days=0)],
    }
)
_GATE = {
    "comparable": False,
    "reason": "coverage_low",
    "coverage_pct": 41.2,
    "observed_trips": 412,
    "coverage_planned_trips": 1000,
    "ci_low": 78.1,
    "ci_high": 81.9,
    "clamp_pct": 0.4,
    "planned_trips": 1000,
    "delivered_missing": None,
    "thresholds": {"min_coverage_pct": 70.0, "max_ci_half_width_pp": 5.0, "max_clamp_pct": 5.0},
}
_STAMP = SnapshotStamp(
    snapshot_id="Snap_shot-id_0123456789", created_at=datetime(2026, 3, 2, 1, 0, tzinfo=timezone.utc)
)


_SCOPE = ("from", "to", "dow", "time_band", "service", "routes")


def _report(locale="ja", agency="A交通", section=None, **figures):
    payload = {
        "on_time_pct": 80.0,
        "early_departure_pct": 1.5,
        "avg_delay_min": 1.25,
        "samples": 608834,
        "planned_trips": 1000,
        "executed_trips": None,
        "service_delivered_pct": None,
        "covered_days": 28,
        "window_days": 28,
        "delivered_missing": "feed_cannot_report",
        "is_stale": True,
        "clamp_pct": 0.4,
        "filtered": False,
        "comparability": _GATE,
    }
    payload.update(figures)
    section = _section([_corridor()]) if section is None else section
    text = format_council_summary_text(
        payload, _DEFINITION, agency, "2026-02-01", "2026-02-28", locale=locale, corridors=section
    )
    stamp = section.get("definition")
    return {
        "report_type": "council_summary",
        "rendered_at": "2026-03-02T00:00:00Z",
        "text": text,
        "rows": [
            [
                payload["on_time_pct"],
                payload["avg_delay_min"],
                payload["samples"],
                payload["planned_trips"],
                payload["executed_trips"],
                payload["service_delivered_pct"],
                payload["early_departure_pct"],
            ]
        ],
        "ctx": {
            "from": "2026-02-01",
            "to": "2026-02-28",
            "dow": "all",
            "time_band": "all",
            "service": "all",
            "routes": ["R1"] if payload["filtered"] else [],
        },
        "scope_applied": dict.fromkeys(_SCOPE, True),
        "delivered_scope_applied": {field: field in ("from", "to") for field in _SCOPE},
        "definition": _DEFINITION.model_dump(mode="json"),
        "covered_days": payload["covered_days"],
        "window_days": payload["window_days"],
        "delivered_missing": payload["delivered_missing"],
        "comparability": payload["comparability"],
        "corridors": {**section, "definition": None if stamp is None else stamp.model_dump(mode="json")},
    }


def _document(report=None, locale="ja", agency="A交通", snapshot=None, credit="出典: テストデータ (CC BY 4.0)"):
    return council_document(
        report or _report(locale, agency), agency_name=agency, credit=credit, locale=locale, snapshot=snapshot
    )


def _workbook(doc):
    return load_workbook(io.BytesIO(workbook_bytes(doc)))


def _deck(doc):
    return Presentation(io.BytesIO(slides_bytes(doc)))


def _header(ws) -> dict:
    """A sheet's header block, label to value, up to its first blank row."""
    block = {}
    for row in ws.iter_rows(min_col=1, max_col=2, values_only=True):
        if row[0] is None:
            break
        block[row[0]] = row[1]
    return block


def _find(ws, first: str):
    """The first row whose first cell is *first*, as cells."""
    for row in ws.iter_rows():
        if row[0].value == first:
            return row
    raise AssertionError(f"no row starts with {first!r} in {ws.title}")


def _slide_text(slide) -> list[str]:
    texts = []
    for shape in slide.shapes:
        if shape.has_text_frame:
            texts.append(shape.text_frame.text)
        if shape.has_table:
            texts += [cell.text for row in shape.table.rows for cell in row.cells]
    return texts


def test_the_workbook_has_the_council_reports_sheets_and_no_route_or_hourly_sheet():
    assert _workbook(_document()).sheetnames == ["summary", "corridors", "definitions", "comparability"]


def test_every_sheet_starts_with_the_agency_period_and_method_version():
    wb = _workbook(_document())
    for ws in wb.worksheets:
        header = _header(ws)
        assert header["事業者"] == "A交通"
        assert header["対象期間"] == "2026-02-01 〜 2026-02-28"
        assert header["算出方法"] == METHOD_VERSION
        assert "スナップショットID" not in header


def test_a_snapshots_workbook_names_its_id_on_every_sheet():
    wb = _workbook(_document(snapshot=_STAMP))
    for ws in wb.worksheets:
        header = _header(ws)
        assert header["スナップショットID"] == _STAMP.snapshot_id
        assert header["スナップショット作成日時"] == "2026-03-02 10:00 JST"


def test_figures_are_numbers_and_unknown_figures_are_empty_cells_never_zero():
    ws = _workbook(_document())["summary"]
    on_time = _find(ws, "定時率")
    assert on_time[1].value == 80.0
    assert on_time[1].data_type == "n"
    assert _find(ws, "観測数")[1].value == 608834
    executed = _find(ws, "運行便数")
    assert executed[1].value is None
    delivered = _find(ws, "運行率")
    assert delivered[1].value is None


def test_a_plan_that_could_not_be_read_is_empty_not_a_plan_of_nothing():
    report = _report(planned_trips=0, covered_days=0, delivered_missing="unreadable")
    ws = _workbook(_document(report))["summary"]
    assert _find(ws, "計画便数")[1].value is None
    assert _find(ws, "計画のある日数")[1].value is None


def test_the_corridor_sheets_unknown_trip_counts_are_empty_cells():
    ws = _workbook(_document())["corridors"]
    sunday = next(row for row in ws.iter_rows(values_only=True) if row[3] == "日祝")
    assert sunday[4] is None and sunday[5] is None
    weekday = next(row for row in ws.iter_rows(values_only=True) if row[3] == "平日")
    assert weekday[4:7] == (14, 12, 85.7)


def test_a_withheld_corridor_figure_is_empty_and_says_why():
    withheld = _shown(shown=False, reason="coverage_low", coverage_pct=40.0)
    section = _section([_corridor(observed=[{"position": 0, "place_id": "p0", "observed": withheld}])])
    ws = _workbook(_document(_report(section=section)))["corridors"]
    row = next(r for r in ws.iter_rows(values_only=True) if r[1] == "広島駅" and r[2] == 1200)
    assert row[3:7] == (None, None, None, None)
    assert row[7] == 40.0
    assert "40.0" in row[8]


def test_the_definitions_sheet_carries_the_stamp():
    ws = _workbook(_document())["definitions"]
    assert _find(ws, "算出方法")[1].value == METHOD_VERSION
    assert _find(ws, "集計日時")[1].value == "2026-03-02 03:30 JST"
    assert "予測値" in _find(ws, "値の根拠")[1].value
    assert _find(ws, "遅延許容")[1].value == 300
    timetables = [r for r in ws.iter_rows(values_only=True) if r[0] == 7]
    assert timetables[0][:5] == (7, "20260101", "2026-01-01", 28, None)
    assert timetables[1][:4] == (7, 20, 8, 0)


def test_the_comparability_sheet_states_the_verdict_and_its_figures():
    ws = _workbook(_document())["comparability"]
    assert _find(ws, "他事業者と比較できる")[1].value == "いいえ"
    assert _find(ws, "比較できない理由（コード）")[1].value == "coverage_low"
    assert _find(ws, "観測カバー率")[1].value == 41.2
    assert _find(ws, "判定の基準: 観測カバー率の下限")[1].value == 70.0


def test_a_verdict_whose_plan_could_not_be_read_leaves_the_plan_empty():
    gate = {**_GATE, "reason": "coverage_unknown", "planned_trips": 0, "delivered_missing": "unreadable"}
    ws = _workbook(_document(_report(comparability=gate)))["comparability"]
    assert _find(ws, "計画便数")[1].value is None


def test_a_report_with_no_verdict_says_so_rather_than_leaving_a_blank_sheet():
    ws = _workbook(_document(_report(comparability=None)))["comparability"]
    assert any("判定はありません" in (row[0] or "") for row in ws.iter_rows(values_only=True))


def test_english_on_request():
    wb = _workbook(_document(_report("en"), locale="en"))
    header = _header(wb["summary"])
    assert header["Operator"] == "A交通"
    assert header["Method version"] == METHOD_VERSION
    assert _find(wb["summary"], "On time")[1].value == 80.0


_FORMULAS = ['=HYPERLINK("http://example.invalid","x")', "+1+1", "-2+3", "@SUM(A1)", "=cmd|' /C calc'!A0"]


@pytest.mark.parametrize("name", _FORMULAS)
def test_a_formula_shaped_name_is_written_as_inert_text(name):
    section = _section([_corridor(name=name)])
    doc = _document(_report(section=section, agency=name), agency=name)
    wb = _workbook(doc)
    for ws in wb.worksheets:
        assert _header(ws)["事業者"] == f"'{name}"
        for row in ws.iter_rows():
            for cell in row:
                assert cell.data_type != "f", (ws.title, cell.coordinate, cell.value)
                assert cell.hyperlink is None
    corridor_names = [r[0] for r in wb["corridors"].iter_rows(values_only=True) if r[3] == "平日"]
    assert corridor_names == [f"'{name}"]


def test_characters_a_file_cannot_hold_are_dropped_rather_than_failing_the_export():
    name = "A\x07交通\x00"
    doc = _document(_report(agency=name), agency=name)
    assert _header(_workbook(doc)["summary"])["事業者"] == "A交通"
    assert any("A交通" in text for text in _slide_text(_deck(doc).slides[0]))


def test_the_deck_has_three_slides_each_with_the_method_version_in_its_footer():
    deck = _deck(_document())
    assert len(deck.slides) == 3
    for slide in deck.slides:
        assert "スナップショットID" not in _footer(slide)
        assert not any("スナップショットID" in text for text in _slide_text(slide))


def _footer(slide, locale="ja") -> str:
    """The slide's footer: the one text that opens with the method version."""
    opening = f"{'Method version' if locale == 'en' else '算出方法'}: {METHOD_VERSION}"
    (footer,) = [text for text in _slide_text(slide) if text.startswith(opening)]
    return footer


def test_a_snapshots_deck_names_its_id_in_every_footer():
    for slide in _deck(_document(snapshot=_STAMP)).slides:
        assert _STAMP.snapshot_id in _footer(slide)


@pytest.mark.parametrize("locale", ["ja", "en"])
def test_every_footer_carries_the_whole_credit_and_its_licence(locale):
    credit = credit_line("https://aomoricitybus.com/TripUpdate.pb", locale)
    doc = _document(_report(locale), locale=locale, snapshot=_STAMP, credit=credit)
    for slide in _deck(doc).slides:
        footer = _footer(slide, locale)
        assert _STAMP.snapshot_id in footer
        assert credit in footer
        assert "https://creativecommons.org/licenses/by/4.0/" in footer


def test_the_first_slide_has_the_headline_and_its_figures():
    texts = _slide_text(_deck(_document()).slides[0])
    assert any(text.startswith("定時率 80.0%") for text in texts)
    assert "80.0%" in texts
    assert "—" in texts  # the service-delivered rate the feed cannot measure
    assert "1.3 分" in texts  # rounded half away from zero, as the headline rounds it


def test_the_second_slide_is_the_corridor_table_capped_and_labelled():
    places = [{"position": 0, "place_id": "p0", "observed": _shown()} for _ in range(SLIDE_TABLE_ROWS + 3)]
    deck = _deck(_document(_report(section=_section([_corridor(observed=places)]))))
    table = next(shape.table for shape in deck.slides[1].shapes if shape.has_table)
    assert len(table.rows) == SLIDE_TABLE_ROWS + 1
    assert any(f"{SLIDE_TABLE_ROWS + 3}行のうち" in text for text in _slide_text(deck.slides[1]))


@pytest.mark.parametrize("corridors", [None, []])
def test_a_section_without_a_table_still_makes_three_slides_saying_why(corridors):
    deck = _deck(_document(_report(section=_section(corridors))))
    assert len(deck.slides) == 3
    words = "路線軸を読み込めませんでした。" if corridors is None else "路線軸"
    assert any(words in text for text in _slide_text(deck.slides[1]))


def test_a_snapshot_taken_before_the_corridor_section_exports_without_it():
    report = _report()
    report["corridors"] = None
    report["text"] = report["text"].split("\n\n")[0]
    doc = _document(report)
    assert _workbook(doc).sheetnames == ["summary", "definitions", "comparability"]
    assert len(_deck(doc).slides) == 3


def _head_notes(report) -> list[str]:
    return [line for line in report["text"].split("\n\n")[0].split("\n") if line.startswith("※")]


def test_the_definitions_slide_caps_its_notes_and_points_to_the_summary_sheet():
    report = _report(filtered=True)
    notes = _head_notes(report)
    assert len(notes) > SLIDE_NOTE_LINES
    texts = _slide_text(_deck(_document(report)).slides[2])
    pointer = f"ほか{len(notes) - SLIDE_NOTE_LINES}件の注記はExcel版の summary シートにあります。"
    assert any(text.endswith(pointer) for text in texts)


_NOT_RANKED = "この事業者の数字を他事業者と順位付けて比べないでください"


def test_the_verdict_leads_the_definitions_slide_so_no_cap_drops_it():
    report = _report(filtered=True, is_stale=True)
    notes = _head_notes(report)
    assert len(notes) > SLIDE_NOTE_LINES
    assert _NOT_RANKED in notes[-1]  # the text puts it last, past the cap
    deck = _deck(_document(report))
    notes = next(text for text in _slide_text(deck.slides[2]) if text.startswith("※"))
    assert _NOT_RANKED in notes.split("\n")[0]
    assert notes.count(_NOT_RANKED) == 1


def test_the_first_slide_has_the_verdict_as_a_tile():
    texts = _slide_text(_deck(_document()).slides[0])
    assert "他事業者との比較" in texts
    assert "比較できません" in texts


def test_a_comparable_verdict_reads_so_on_its_tile():
    gate = {**_GATE, "comparable": True, "reason": None, "coverage_pct": 86.0}
    texts = _slide_text(_deck(_document(_report(comparability=gate))).slides[0])
    assert "比較できます" in texts


def test_a_narrower_filter_labels_the_agency_wide_figures_so():
    doc = _document(_report(filtered=True))
    ws = _workbook(doc)["summary"]
    labels = [row[0] for row in ws.iter_rows(values_only=True)]
    for name in ("計画便数", "運行便数", "運行率", "計画のある日数", "他事業者と比較できる"):
        assert f"{name}（事業者全体）" in labels
    assert "定時率" in labels  # the on-time figures follow the filter
    texts = _slide_text(_deck(doc).slides[0])
    assert "運行率（事業者全体）" in texts
    assert "他事業者との比較（事業者全体）" in texts


def test_an_unfiltered_report_has_no_agency_wide_labels():
    labels = [row[0] for row in _workbook(_document())["summary"].iter_rows(values_only=True)]
    assert "計画便数" in labels
    assert not any("事業者全体" in (name or "") for name in labels)


def test_a_snapshots_reasons_quote_the_thresholds_it_was_judged_by():
    gate = {**_GATE, "thresholds": {**_GATE["thresholds"], "min_coverage_pct": 60.0}}
    withheld = _shown(shown=False, reason="coverage_low", coverage_pct=40.0)
    section = _section([_corridor(observed=[{"position": 0, "place_id": "p0", "observed": withheld}])])
    report = _report(comparability=gate, section=section)
    report["corridors"]["comparability"] = {"min_coverage_pct": 55.0, "max_ci_half_width_pp": 5.0, "max_clamp_pct": 5.0}
    wb = _workbook(_document(report))
    assert "60%未満" in _find(wb["comparability"], "比較できない理由")[1].value
    place = next(r for r in wb["corridors"].iter_rows(values_only=True) if r[1] == "広島駅" and r[2] == 1200)
    assert "55%未満" in place[8]


def test_the_definitions_sheet_names_the_preset_as_the_footnotes_do():
    ws = _workbook(_document())["definitions"]
    assert _find(ws, "定時の基準")[1].value == "業界標準"
    assert _find(ws, "定時の基準（コード）")[1].value == "standard_m1_p5"


def test_a_snapshot_id_that_opens_like_a_formula_is_written_as_it_is():
    stamp = SnapshotStamp(snapshot_id="-" + "a" * 21, created_at=_STAMP.created_at)
    wb = _workbook(_document(snapshot=stamp))
    for ws in wb.worksheets:
        assert _header(ws)["スナップショットID"] == stamp.snapshot_id
        assert _find(ws, "スナップショットID")[1].data_type == "s"


def test_the_corridor_notes_sit_under_the_corridor_table_not_on_the_definitions_slide():
    deck = _deck(_document())
    assert any("※路線軸の便数は" in text for text in _slide_text(deck.slides[1]))
    assert not any("※路線軸の便数は" in text for text in _slide_text(deck.slides[2]))


def test_the_corridor_slide_shows_these_figures_of_each_place():
    deck = _deck(_document())
    table = next(shape.table for shape in deck.slides[1].shapes if shape.has_table)
    rows = [[cell.text for cell in row.cells] for row in table.rows]
    assert rows[0] == ["路線軸", "停留所", "観測した発車", "定時率(%)", "平均遅延(分)", "観測カバー率(%)"]
    assert rows[1] == ["広島駅–紙屋町", "広島駅", "1,200", "80.0", "1.4", "80.0"]


def test_the_corridor_slides_words_say_how_many_lines_the_workbook_holds_beyond_it():
    many = [_corridor(id=i, name=f"路線軸{i:02d}", observed=[]) for i in range(8)]
    deck = _deck(_document(_report(section=_section(many))))
    words = next(text for text in _slide_text(deck.slides[1]) if "路線軸00" in text)
    assert words.split("\n")[-1].startswith("ほか") and "corridors シート" in words


def test_the_summary_sheet_keeps_every_caveat():
    report = _report()
    lines = [row[0] for row in _workbook(_document(report))["summary"].iter_rows(values_only=True)]
    notes = lines[lines.index("注記") + 1 :]
    assert notes == [line for line in report["text"].split("\n\n")[0].split("\n") if line.startswith("※")]
    assert any("集計遅延" in line for line in notes)  # the stale caveat a snapshot keeps only in its text


def test_the_filter_row_names_only_the_fields_the_report_applied():
    report = _report(filtered=True)
    report["ctx"]["hour"] = "7"  # asked, but the council report does not honour an hour
    assert _header(_workbook(_document(report))["summary"])["絞り込み"] == "routes=R1"
    report["ctx"]["routes"] = []
    assert _header(_workbook(_document(report))["summary"])["絞り込み"] == "なし"


def test_a_long_name_is_shortened_on_the_slide_and_kept_whole_in_the_workbook():
    name = "広島駅–紙屋町–八丁堀–白島–横川駅–西広島"
    doc = _document(_report(section=_section([_corridor(name=name)])))
    table = next(shape.table for shape in _deck(doc).slides[1].shapes if shape.has_table)
    shown = table.cell(1, 0).text
    assert shown == name[: SLIDE_CELL_CHARS - 1] + "…"
    assert name in [r[0] for r in _workbook(doc)["corridors"].iter_rows(values_only=True)]


def test_the_snapshot_exports_422_is_declared_with_the_body_it_sends():
    from api.main import app

    responses = app.openapi()["paths"]["/api/snapshots/{snapshot_id}/export"]["get"]["responses"]
    schema = app.openapi()["components"]["schemas"]["ExportRefused"]["properties"]["detail"]
    assert "422" in responses
    assert {"type": "string"} in schema["anyOf"]
