"""様式 presets: the TOML layouts under pipeline/reports/formats/, each
checked against its document's field registry when it is loaded."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from openpyxl import load_workbook

from api.office_files import workbook_bytes
from pipeline.reports import formats
from pipeline.reports.columns import DOCUMENTS, Column, Layout, columns_table
from pipeline.reports.formats import FIELD_REGISTRIES, PRESETS, PresetError, load_presets, preset_for
from pipeline.reports.monitoring_layout import monitoring_document
from tests.unit.test_monitoring_files import _payload

_VALID = """
document = "monitoring"
title_ja = "テスト様式"
title_en = "Test layout"
notes_ja = ["この様式はテスト用です。"]
notes_en = ["This layout is for tests."]

[[columns]]
field = "place_name"
header_ja = "地点名"
header_en = "Place"

[[columns]]
field = "per_hour"
header_ja = "1時間あたり本数"
header_en = "Per hour"
number_format = "0.0"
"""


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / f"{name}.toml"
    path.write_text(text, encoding="utf-8")
    return tmp_path


def test_the_shipped_presets_load_and_each_names_a_known_document():
    assert set(PRESETS) == {"keikaku_hyoka", "kotsu_kuhaku_monitoring", "jissho_kekka"}
    assert {p.document for p in PRESETS.values()} == {"routes", "monitoring", "experiment"}
    for preset in PRESETS.values():
        assert preset.document in DOCUMENTS
        assert {c.field for c in preset.columns} <= set(FIELD_REGISTRIES[preset.document])


def test_each_shipped_preset_says_its_columns_are_the_apps_own_mapping():
    for preset in PRESETS.values():
        assert any("独自" in line for line in preset.notes("ja")), preset.key
        assert any("app's own" in line for line in preset.notes("en")), preset.key


def test_the_directory_is_read_whole_at_import():
    assert load_presets(formats.FORMATS_DIR) == PRESETS


def test_a_valid_preset_loads_with_its_columns_and_number_format(tmp_path):
    loaded = load_presets(_write(tmp_path, "test_layout", _VALID))
    preset = loaded["test_layout"]
    assert preset.document == "monitoring" and preset.title("en") == "Test layout"
    assert preset.columns == (
        Column("place_name", "地点名", "Place"),
        Column("per_hour", "1時間あたり本数", "Per hour", "0.0"),
    )


def test_an_unknown_field_is_refused_when_the_preset_loads(tmp_path):
    with pytest.raises(PresetError, match="no_such_field"):
        load_presets(_write(tmp_path, "bad", _VALID.replace('"per_hour"', '"no_such_field"')))


def test_a_field_of_another_document_is_refused(tmp_path):
    # route_code is a routes field; this preset declares monitoring.
    with pytest.raises(PresetError, match="route_code"):
        load_presets(_write(tmp_path, "bad", _VALID.replace('"per_hour"', '"route_code"')))


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('document = "monitoring"', 'document = "council"', "document"),
        ('document = "monitoring"', 'document = "monitoring"\ncolour = "red"', "colour"),
        ('header_en = "Per hour"', 'header_en = "Per hour"\nwidth = 3', "width"),
        ('header_en = "Per hour"\n', "", "header_en"),
        ('title_en = "Test layout"\n', "", "title_en"),
        ('number_format = "0.0"', 'number_format = "0.0%"', "number_format"),
        ('number_format = "0.0"', 'number_format = "[Red]0"', "number_format"),
        ('header_ja = "地点名"', 'header_ja = ""', "header_ja"),
        ('"per_hour"', '"place_name"', "twice"),
    ],
)
def test_a_malformed_preset_is_refused_naming_what_is_wrong(tmp_path, old, new, message):
    assert old in _VALID
    with pytest.raises(PresetError, match=message):
        load_presets(_write(tmp_path, "bad", _VALID.replace(old, new)))


def test_a_preset_without_columns_is_refused(tmp_path):
    text = _VALID.split("[[columns]]")[0]
    with pytest.raises(PresetError, match="columns"):
        load_presets(_write(tmp_path, "bad", text))


def test_a_file_name_that_cannot_be_a_query_key_is_refused(tmp_path):
    with pytest.raises(PresetError, match="key"):
        load_presets(_write(tmp_path, "Bad-Name", _VALID))


def test_a_file_that_is_not_toml_is_refused(tmp_path):
    with pytest.raises(PresetError, match="bad"):
        load_presets(_write(tmp_path, "bad", "document = "))


def test_preset_for_finds_a_key_only_for_its_own_document():
    assert preset_for("kotsu_kuhaku_monitoring", "monitoring").document == "monitoring"
    with pytest.raises(LookupError):
        preset_for("kotsu_kuhaku_monitoring", "routes")
    with pytest.raises(LookupError):
        preset_for("no_such_preset", "monitoring")


def test_a_number_format_reaches_the_workbook_cell_and_none_keeps_the_default():
    layout = Layout(
        key="t",
        document="monitoring",
        title_ja="t",
        title_en="t",
        columns=(Column("a", "A", "A", "0.0"), Column("b", "B", "B")),
    )
    fields = {"a": lambda row, _loc: row[0], "b": lambda row, _loc: row[1]}
    table = columns_table(layout, fields, [(1.25, 2.5), (None, None)], "ja")
    assert table.header == ["A", "B"] and table.rows == [[1.25, 2.5], [None, None]]
    assert table.formats == ["0.0", None]


def test_a_preset_lays_out_the_monitoring_list_in_its_own_columns():
    preset = PRESETS["kotsu_kuhaku_monitoring"]
    doc = monitoring_document(_payload("2025-06-11"), credits=[], locale="ja", layout=preset)
    assert doc.listing.header == [c.header_ja for c in preset.columns]
    assert dict(doc.header)["様式"] == preset.title("ja")
    assert doc.file_stem.endswith("_kotsu_kuhaku_monitoring")
    for line in preset.notes("ja"):
        assert line in doc.notes
    wb = load_workbook(io.BytesIO(workbook_bytes(doc)))
    rows = [tuple(c.value for c in row) for row in wb.worksheets[0].iter_rows()]
    assert tuple(c.header_ja for c in preset.columns) in rows


def test_a_presets_comparison_columns_are_left_out_without_a_comparison_date():
    preset = PRESETS["kotsu_kuhaku_monitoring"]
    compare_fields = [c for c in preset.columns if c.field.startswith("compare_") or c.field == "change"]
    assert compare_fields, "the shipped monitoring preset states the change over time"
    doc = monitoring_document(_payload(), credits=[], locale="en", layout=preset)
    assert doc.listing.header == [c.header_en for c in preset.columns if c not in compare_fields]


def test_without_a_preset_the_monitoring_list_keeps_its_own_columns_and_header():
    doc = monitoring_document(_payload("2025-06-11"), credits=[], locale="ja")
    reading = ["判定", "該当した基準", "1時間あたりの発車本数", "時間帯の発車本数", "最長間隔（分）", "始発", "終発"]
    reading.append("除外した事業者")
    assert doc.listing.header == [
        "場所ID",
        "場所名",
        "緯度",
        "経度",
        "事業者",
        *reading,
        *(f"比較日の{name}" for name in reading),
        "変化",
    ]
    assert "様式" not in dict(doc.header)
    assert doc.file_stem == "monitoring_places_2026-06-10_weekday_10-16_vs_2025-06-11"
    assert doc.listing.formats == [None] * len(doc.listing.header)


@pytest.mark.parametrize("key", ["no_such_preset", "keikaku_hyoka"])
def test_a_layout_query_naming_no_preset_of_the_document_is_a_422(key):
    from fastapi import HTTPException

    from api.office_files import resolve_layout
    from pipeline.reports.monitoring_layout import DEFAULT_LAYOUT

    with pytest.raises(HTTPException) as refused:
        resolve_layout(key, "monitoring", DEFAULT_LAYOUT)
    assert refused.value.status_code == 422
    assert resolve_layout(None, "monitoring", DEFAULT_LAYOUT) is DEFAULT_LAYOUT
    assert resolve_layout("kotsu_kuhaku_monitoring", "monitoring", DEFAULT_LAYOUT) is PRESETS["kotsu_kuhaku_monitoring"]
