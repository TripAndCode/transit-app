"""The ridership CSV parser: aggregate stop × time-band counts in, rows for
``ridership_observations`` out, with every refusal named by its spreadsheet
row. A count below k = 10 never leaves the parser as a number."""

from datetime import date

import pytest

from pipeline.ridership_import import (
    MAX_DATA_ROWS,
    MAX_UPLOAD_BYTES,
    MIN_CELL_COUNT,
    Catalog,
    UploadError,
    parse_upload,
    search_key,
)

_START, _END = date(2026, 6, 1), date(2026, 6, 30)

_CATALOG = Catalog.build(
    stops=[
        ("S1", "広島駅"),
        ("S2", "八丁堀"),
        ("S3", "紙屋町"),
        ("S3b", "紙屋町"),
        ("S4", "ＡＢＣ前"),
        ("S5", "髙須"),
    ],
    routes=[("29", "29号線"), ("30", "30号線"), ("31", "環状"), ("32", "環状")],
)


def _parse(text: str, *, encoding: str = "utf-8"):
    return parse_upload(text.encode(encoding), _CATALOG, period_start=_START, period_end=_END)


def _codes(result) -> list[tuple[int, str]]:
    return [(r.row, r.code) for r in result.rejections]


_BY_NAME = "stop_name,day_type,band_start,band_end,boardings\n"
_HEADER = "stop_id,route,day_type,band_start,band_end,boardings,alightings\n"


def test_k_is_ten():
    assert MIN_CELL_COUNT == 10


def test_a_clean_row_becomes_one_observation():
    result = _parse(_HEADER + "S1,29,weekday,07:00,08:00,120,95\n")
    assert (result.accepted, result.suppressed, result.rejected) == (1, 0, 0)
    (obs,) = result.observations
    assert (obs.stop_id, obs.route_code, obs.day_type) == ("S1", "29", "weekday")
    assert (obs.band_start_min, obs.band_end_min) == (420, 480)
    assert (obs.boardings, obs.alightings) == (120, 95)
    assert (obs.boardings_suppressed, obs.alightings_suppressed) == (False, False)


@pytest.mark.parametrize("count", ["0", "1", "9"])
def test_a_count_below_k_is_kept_as_unknown_never_as_a_number(count):
    result = _parse(_HEADER + f"S1,29,weekday,07:00,08:00,{count},40\n")
    assert (result.accepted, result.suppressed, result.rejected) == (0, 1, 0)
    (obs,) = result.observations
    assert obs.boardings is None
    assert obs.boardings_suppressed is True
    assert (obs.alightings, obs.alightings_suppressed) == (40, False)


def test_exactly_k_is_kept():
    (obs,) = _parse(_HEADER + "S1,29,weekday,07:00,08:00,10,10\n").observations
    assert (obs.boardings, obs.boardings_suppressed) == (10, False)


def test_alightings_below_k_are_suppressed_on_their_own():
    result = _parse(_HEADER + "S1,29,weekday,07:00,08:00,50,3\n")
    (obs,) = result.observations
    assert (obs.boardings, obs.alightings, obs.alightings_suppressed) == (50, None, True)
    assert result.suppressed == 1


def test_alightings_left_blank_are_not_supplied_rather_than_suppressed():
    (obs,) = _parse(_HEADER + "S1,29,weekday,07:00,08:00,50,\n").observations
    assert (obs.alightings, obs.alightings_suppressed) == (None, False)


def test_the_alightings_column_is_optional():
    text = "stop_id,day_type,band_start,band_end,boardings\nS1,weekday,07:00,08:00,50\n"
    (obs,) = _parse(text).observations
    assert (obs.route_code, obs.alightings, obs.alightings_suppressed) == (None, None, False)


@pytest.mark.parametrize(
    "header",
    ["card_id", "CardNo", "user_id", "member_no", "passenger_id", "IDm", "email", "氏名", "カード番号", "利用者ID"],
)
def test_a_person_level_identifier_column_refuses_the_whole_file(header):
    text = f"stop_id,day_type,band_start,band_end,boardings,{header}\nS1,weekday,07:00,08:00,50,x\n"
    with pytest.raises(UploadError) as err:
        _parse(text)
    assert err.value.code == "identifier_column"
    assert err.value.columns == [header]


def test_an_unknown_harmless_column_is_ignored_and_named():
    text = "stop_id,day_type,band_start,band_end,boardings,備考\nS1,weekday,07:00,08:00,50,晴れ\n"
    result = _parse(text)
    assert result.accepted == 1
    assert result.ignored_columns == ["備考"]


def test_utf8_with_a_bom_is_read():
    result = parse_upload(
        ("﻿" + _HEADER + "S1,29,weekday,07:00,08:00,120,95\n").encode("utf-8"),
        _CATALOG,
        period_start=_START,
        period_end=_END,
    )
    assert (result.encoding, result.accepted) == ("utf-8", 1)


def test_cp932_is_read_including_the_characters_shift_jis_lacks():
    # 髙 and ① exist in CP932 (the NEC/IBM extensions) but not in plain Shift_JIS.
    text = "stop_name,day_type,band_start,band_end,boardings,備考\n髙須,平日,07:00,08:00,50,①\n"
    with pytest.raises(UnicodeEncodeError):
        text.encode("shift_jis")
    result = _parse(text, encoding="cp932")
    assert result.encoding == "cp932"
    assert [o.stop_id for o in result.observations] == ["S5"]


def test_bytes_neither_utf8_nor_cp932_are_refused():
    with pytest.raises(UploadError) as err:
        parse_upload(b"stop_id\n\x81\x00\xff\xfe", _CATALOG, period_start=_START, period_end=_END)
    assert err.value.code == "encoding"


def test_a_stop_name_matches_after_nfkc_folding():
    text = _BY_NAME + "ABC前,weekday,07:00,08:00,50\n 八丁堀 ,weekday,07:00,08:00,50\n"
    result = _parse(text)
    assert [o.stop_id for o in result.observations] == ["S4", "S2"]


def test_search_key_folds_width_case_and_surrounding_space():
    assert search_key("　ＡＢＣ前 ") == search_key("abc前")


def test_a_name_two_stops_share_is_rejected_as_ambiguous_with_its_row():
    text = _BY_NAME + "広島駅,weekday,07:00,08:00,50\n紙屋町,weekday,07:00,08:00,50\n"
    result = _parse(text)
    assert _codes(result) == [(3, "ambiguous_stop")]
    assert result.rejections[0].column == "stop_name"
    assert result.rejections[0].value == "紙屋町"


def test_an_unknown_stop_is_rejected_with_its_row():
    result = _parse(_HEADER + "S1,29,weekday,07:00,08:00,50,\nNOPE,29,weekday,07:00,08:00,50,\n")
    assert _codes(result) == [(3, "unknown_stop")]
    assert (result.accepted, result.rejected) == (1, 1)


def test_a_stop_id_wins_over_a_stop_name_on_the_same_row():
    text = "stop_id,stop_name,day_type,band_start,band_end,boardings\nS3b,紙屋町,weekday,07:00,08:00,50\n"
    assert [o.stop_id for o in _parse(text).observations] == ["S3b"]


def test_a_route_matches_its_code_or_its_short_name_and_unknown_or_shared_names_are_rejected():
    text = (
        _HEADER
        + "S1,２９,weekday,07:00,08:00,50,\n"
        + "S2,30号線,weekday,07:00,08:00,50,\n"
        + "S3b,99,weekday,07:00,08:00,50,\n"
        + "S4,環状,weekday,07:00,08:00,50,\n"
    )
    result = _parse(text)
    assert [o.route_code for o in result.observations] == ["29", "30"]
    assert _codes(result) == [(4, "unknown_route"), (5, "ambiguous_route")]


def test_a_band_may_run_past_midnight_on_the_timetable_clock():
    (obs,) = _parse(_HEADER + "S1,29,weekday,23:30,25:00,50,\n").observations
    assert (obs.band_start_min, obs.band_end_min) == (1410, 1500)


def test_a_full_width_colon_is_read():
    (obs,) = _parse(_HEADER + "S1,29,weekday,７：００,８：００,50,\n").observations
    assert obs.band_start_min == 420


@pytest.mark.parametrize(
    ("start", "end", "code"),
    [
        ("08:00", "07:00", "bad_band"),
        ("08:00", "08:00", "bad_band"),
        ("7", "08:00", "bad_time"),
        ("07:60", "08:00", "bad_time"),
        ("", "08:00", "bad_time"),
        ("01:00", "02:00", "band_before_service_day"),
        ("27:00", "29:00", "band_after_service_day"),
    ],
)
def test_a_malformed_band_is_rejected(start, end, code):
    result = _parse(_HEADER + f"S1,29,weekday,{start},{end},50,\n")
    assert _codes(result) == [(2, code)]


@pytest.mark.parametrize("count", ["-1", "12.5", "abc", "", "99999999999"])
def test_a_malformed_boardings_count_is_rejected(count):
    result = _parse(_HEADER + f"S1,29,weekday,07:00,08:00,{count},\n")
    assert [r.code for r in result.rejections] == ["bad_count"]


def test_a_thousands_separator_is_read():
    (obs,) = _parse(_HEADER + 'S1,29,weekday,07:00,08:00,"1,234",\n').observations
    assert obs.boardings == 1234


@pytest.mark.parametrize(
    ("label", "day_type"),
    [
        ("平日", "weekday"),
        ("土曜", "saturday"),
        ("日祝", "sunday_holiday"),
        ("土日祝", "weekend_holiday"),
        ("saturday", "saturday"),
    ],
)
def test_a_day_type_reads_the_apps_vocabulary_in_either_language(label, day_type):
    (obs,) = _parse(_HEADER + f"S1,29,{label},07:00,08:00,50,\n").observations
    assert obs.day_type == day_type


def test_an_unknown_day_type_is_rejected():
    assert [r.code for r in _parse(_HEADER + "S1,29,holiday-ish,07:00,08:00,50,\n").rejections] == ["bad_day_type"]


def test_a_date_range_equal_to_the_imports_period_covers_the_whole_period():
    text = (
        "stop_id,date_from,date_to,band_start,band_end,boardings\n"
        "S1,2026-06-01,2026-06-30,07:00,08:00,50\n"
        "S1,2026/06/01,2026/06/15,08:00,09:00,50\n"
    )
    result = _parse(text)
    assert [(o.day_type, o.band_start_min) for o in result.observations] == [(None, 420)]
    assert _codes(result) == [(3, "period_mismatch")]


def test_a_file_without_a_stop_band_count_or_period_column_is_refused():
    with pytest.raises(UploadError) as err:
        _parse("stop_id,band_start,band_end,boardings\nS1,07:00,08:00,50\n")
    assert err.value.code == "missing_columns"
    assert err.value.columns == ["day_type"]


def test_a_second_row_for_the_same_cell_is_rejected_rather_than_summed():
    # Two counts of 6 would sum past k; refusing the repeat keeps both unknown.
    result = _parse(_HEADER + "S1,29,weekday,07:00,08:00,6,\nS1,29,weekday,07:00,08:00,6,\n")
    assert _codes(result) == [(3, "duplicate")]
    assert [o.boardings for o in result.observations] == [None]


def test_blank_lines_are_skipped_and_rows_keep_their_spreadsheet_numbers():
    result = _parse(_HEADER + "\nS1,29,weekday,07:00,08:00,50,\n,,,,,,\nNOPE,29,weekday,07:00,08:00,50,\n")
    assert _codes(result) == [(5, "unknown_stop")]


def test_a_row_with_more_cells_than_the_header_is_rejected():
    result = _parse(_HEADER + "S1,29,weekday,07:00,08:00,50,40,extra\n")
    assert _codes(result) == [(2, "malformed_row")]


def test_the_counts_add_up_to_the_data_rows_and_only_the_first_rejections_are_kept():
    rows = "".join(f"NOPE{i},29,weekday,07:00,08:00,50,\n" for i in range(80))
    result = _parse(_HEADER + "S1,29,weekday,07:00,08:00,50,\nS2,29,weekday,07:00,08:00,5,\n" + rows)
    assert (result.accepted, result.suppressed, result.rejected) == (1, 1, 80)
    assert len(result.rejections) == 50
    assert result.rejections[0].row == 4


def test_an_empty_file_is_refused():
    with pytest.raises(UploadError) as err:
        _parse("")
    assert err.value.code == "empty"


def test_too_many_rows_are_refused():
    rows = "S1,29,weekday,07:00,08:00,50,\n" * (MAX_DATA_ROWS + 1)
    with pytest.raises(UploadError) as err:
        _parse(_HEADER + rows)
    assert err.value.code == "too_many_rows"


def test_too_many_bytes_are_refused():
    with pytest.raises(UploadError) as err:
        parse_upload(b"x" * (MAX_UPLOAD_BYTES + 1), _CATALOG, period_start=_START, period_end=_END)
    assert err.value.code == "too_large"


_FOLDING = Catalog.build(
    stops=[("ｱ1", "甲"), ("1", "乙"), ("１", "丙")],
    routes=[("A1", None), ("a1", None), ("Ｂ2", None)],
)


def _parse_folding(rows: str):
    header = "stop_id,route,day_type,band_start,band_end,boardings\n"
    return parse_upload((header + rows).encode(), _FOLDING, period_start=_START, period_end=_END)


def test_a_stop_id_matches_after_nfkc_folding_and_stores_the_feeds_own_id():
    result = _parse_folding("ア1,,weekday,07:00,08:00,50\n")
    assert [o.stop_id for o in result.observations] == ["ｱ1"]


def test_a_stop_id_spelled_exactly_wins_and_two_ids_folding_alike_are_otherwise_ambiguous():
    rows = "1,,weekday,07:00,08:00,50\n１,,weekday,08:00,09:00,50\n𝟏,,weekday,09:00,10:00,50\n"
    assert [o.stop_id for o in _parse_folding(rows).observations] == ["1", "１", "1"]
    catalog = Catalog.build(stops=[("ｱ1", "甲"), ("ｱ１", "乙")], routes=[])
    text = "stop_id,day_type,band_start,band_end,boardings\nｱ１,weekday,07:00,08:00,50\nア1,weekday,07:00,08:00,50\n"
    result = parse_upload(text.encode(), catalog, period_start=_START, period_end=_END)
    assert [o.stop_id for o in result.observations] == ["ｱ１"]
    assert [(r.row, r.code, r.column) for r in result.rejections] == [(3, "ambiguous_stop", "stop_id")]


def test_route_codes_differing_only_in_case_stay_distinct():
    rows = "1,a1,weekday,07:00,08:00,50\n1,A1,weekday,08:00,09:00,50\n1,B2,weekday,09:00,10:00,50\n"
    assert [o.route_code for o in _parse_folding(rows).observations] == ["a1", "A1", "Ｂ2"]
