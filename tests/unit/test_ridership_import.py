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


def _build(stops, routes, served=None):
    """A catalog from ``(stop_id, name[, group])`` and ``(code, short[, long])``
    rows; unless *served* names the (route_code, stop_id) pairs, every stop is
    served by every route."""
    stop_rows = [(st[0], st[1], st[2] if len(st) > 2 else None) for st in stops]
    route_rows = [(r[0], r[1], r[2] if len(r) > 2 else None) for r in routes]
    if served is None:
        served = [(r[0], st[0]) for r in route_rows for st in stop_rows] + [(None, st[0]) for st in stop_rows]
    return Catalog.build(stops=stop_rows, served=served, routes=route_rows)


_CATALOG = _build(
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
    assert (obs.stop_ids, obs.stop_label, obs.route_code, obs.day_type) == (("S1",), "S1", "29", "weekday")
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


# The headers the import reads, in English and as a Japanese spreadsheet writes
# them; written out here rather than read from the module, so a dropped alias
# fails.
_ALIASES = [
    ("停留所ID", "stop_id"),
    ("停留所コード", "stop_id"),
    ("停留所名", "stop_name"),
    ("停留所", "stop_name"),
    ("系統", "route"),
    ("系統名", "route"),
    ("路線", "route"),
    ("日種別", "day_type"),
    ("曜日", "day_type"),
    ("曜日区分", "day_type"),
    ("開始日", "date_from"),
    ("終了日", "date_to"),
    ("開始", "band_start"),
    ("開始時刻", "band_start"),
    ("終了", "band_end"),
    ("終了時刻", "band_end"),
    ("乗車人数", "boardings"),
    ("乗車数", "boardings"),
    ("乗車", "boardings"),
    ("乗車人員", "boardings"),
    ("降車人数", "alightings"),
    ("降車数", "alightings"),
    ("降車", "alightings"),
    ("降車人員", "alightings"),
    ("STOP_ID", "stop_id"),
    ("Ｒｏｕｔｅ", "route"),
]

_FULL = {
    "stop_id": "S1",
    "route": "29",
    "day_type": "weekday",
    "date_from": "",
    "date_to": "",
    "band_start": "07:00",
    "band_end": "08:00",
    "boardings": "50",
    "alightings": "40",
}


@pytest.mark.parametrize(("alias", "column"), _ALIASES)
def test_every_alias_names_its_column(alias, column):
    cells = dict(_FULL)
    if column == "stop_name":
        del cells["stop_id"]
        cells[alias] = "広島駅"
    else:
        cells[alias] = cells.pop(column)
    text = ",".join(cells) + "\n" + ",".join(cells.values()) + "\n"
    result = _parse(text)
    assert (result.accepted, result.rejected) == (1, 0)
    (obs,) = result.observations
    assert (obs.stop_ids, obs.route_code, obs.boardings, obs.alightings) == (("S1",), "29", 50, 40)


@pytest.mark.parametrize(
    "header",
    ["個人番号", "カードNo", "会員コード", "顧客ID", "利用者名", "full_name", "card_id", "email", "停留所住所", "備考"],
)
def test_any_column_the_import_does_not_read_refuses_the_whole_file(header):
    text = f"stop_id,day_type,band_start,band_end,boardings,{header}\nS1,weekday,07:00,08:00,50,x\n"
    with pytest.raises(UploadError) as err:
        _parse(text)
    assert err.value.code == "unknown_columns"
    assert err.value.columns == [header]


def test_every_unread_column_is_named_and_a_repeated_column_is_one_of_them():
    text = "stop_id,氏名,day_type,band_start,band_end,乗車,乗車人数,email\nS1,x,weekday,07:00,08:00,50,50,x\n"
    with pytest.raises(UploadError) as err:
        _parse(text)
    assert (err.value.code, err.value.columns) == ("unknown_columns", ["氏名", "乗車人数", "email"])


def test_an_empty_header_cell_is_no_column():
    result = _parse("stop_id,day_type,band_start,band_end,boardings,, \nS1,weekday,07:00,08:00,50,,\n")
    assert result.accepted == 1


def test_data_under_an_empty_header_cell_refuses_the_file_naming_its_position():
    # Deleting a column's header, not the column, must not carry it past the allow-list.
    with pytest.raises(UploadError) as exc:
        _parse("stop_id,day_type,band_start,band_end,boardings,\nS1,weekday,07:00,08:00,50,4111111111111111\n")
    assert (exc.value.code, exc.value.columns) == ("unknown_columns", ["#6"])


def test_utf8_with_a_bom_is_read():
    result = parse_upload(
        ("﻿" + _HEADER + "S1,29,weekday,07:00,08:00,120,95\n").encode("utf-8"),
        _CATALOG,
        period_start=_START,
        period_end=_END,
    )
    assert (result.encoding, result.accepted) == ("utf-8", 1)


def test_cp932_is_read_including_the_characters_shift_jis_lacks():
    # 髙 exists in CP932 (the NEC/IBM extensions) but not in plain Shift_JIS.
    text = "stop_name,day_type,band_start,band_end,boardings\n髙須,平日,07:00,08:00,50\n"
    with pytest.raises(UnicodeEncodeError):
        text.encode("shift_jis")
    result = _parse(text, encoding="cp932")
    assert result.encoding == "cp932"
    assert [o.stop_ids for o in result.observations] == [("S5",)]


def test_bytes_neither_utf8_nor_cp932_are_refused():
    with pytest.raises(UploadError) as err:
        parse_upload(b"stop_id\n\x81\x00\xff\xfe", _CATALOG, period_start=_START, period_end=_END)
    assert err.value.code == "encoding"


def test_a_stop_name_matches_after_nfkc_folding():
    text = _BY_NAME + "ABC前,weekday,07:00,08:00,50\n 八丁堀 ,weekday,07:00,08:00,50\n"
    result = _parse(text)
    assert [o.stop_ids for o in result.observations] == [("S4",), ("S2",)]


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
    assert [o.stop_ids for o in _parse(text).observations] == [("S3b",)]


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


_FOLDING = _build(
    stops=[("ｱ1", "甲"), ("1", "乙"), ("１", "丙")],
    routes=[("A1", None), ("a1", None), ("Ｂ2", None)],
)


def _parse_folding(rows: str):
    header = "stop_id,route,day_type,band_start,band_end,boardings\n"
    return parse_upload((header + rows).encode(), _FOLDING, period_start=_START, period_end=_END)


def test_a_stop_id_matches_after_nfkc_folding_and_stores_the_feeds_own_id():
    result = _parse_folding("ア1,,weekday,07:00,08:00,50\n")
    assert [o.stop_ids for o in result.observations] == [("ｱ1",)]


def test_a_stop_id_spelled_exactly_wins_and_two_ids_folding_alike_are_otherwise_ambiguous():
    rows = "1,,weekday,07:00,08:00,50\n１,,weekday,08:00,09:00,50\n𝟏,,weekday,09:00,10:00,50\n"
    assert [o.stop_ids for o in _parse_folding(rows).observations] == [("1",), ("１",), ("1",)]
    catalog = _build(stops=[("ｱ1", "甲"), ("ｱ１", "乙")], routes=[])
    text = "stop_id,day_type,band_start,band_end,boardings\nｱ１,weekday,07:00,08:00,50\nア1,weekday,07:00,08:00,50\n"
    result = parse_upload(text.encode(), catalog, period_start=_START, period_end=_END)
    assert [o.stop_ids for o in result.observations] == [("ｱ１",)]
    assert [(r.row, r.code, r.column) for r in result.rejections] == [(3, "ambiguous_stop", "stop_id")]


def test_route_codes_differing_only_in_case_stay_distinct():
    rows = "1,a1,weekday,07:00,08:00,50\n1,A1,weekday,08:00,09:00,50\n1,B2,weekday,09:00,10:00,50\n"
    assert [o.route_code for o in _parse_folding(rows).observations] == ["a1", "A1", "Ｂ2"]


# 広島駅 as GTFS often writes it: a parent station no trip calls at, and two
# same-named poles that stop_clusters puts in one 停留所 group. 紙屋町's two
# poles stand far apart, in two groups.
_STATION = _build(
    stops=[
        ("P", "広島駅"),
        ("P1", "広島駅", ("広島駅", 0)),
        ("P2", "広島駅", ("広島駅", 0)),
        ("K1", "紙屋町", ("紙屋町", 0)),
        ("K2", "紙屋町", ("紙屋町", 1)),
        ("H1", "八丁堀", ("八丁堀", 0)),
        ("H2", "八丁堀"),
        ("X", "旧停留所"),
    ],
    routes=[("29", "29号", "広島駅–横川線"), ("30", "30号", "広島駅–己斐線"), ("40", "40号", "広島駅–横川線")],
    served=[("29", "P1"), ("30", "P2"), ("29", "K1"), ("30", "K2"), ("29", "H1"), ("29", "H2"), (None, "P1")],
)


def _parse_station(rows: str, header: str = _HEADER):
    return parse_upload((header + rows).encode(), _STATION, period_start=_START, period_end=_END)


def test_a_name_whose_poles_share_one_stop_group_stands_for_the_whole_group():
    result = _parse_station("", header=_BY_NAME + "広島駅,weekday,07:00,08:00,50\n")
    (obs,) = result.observations
    assert (obs.stop_ids, obs.stop_label) == (("P1", "P2"), "広島駅")


def test_a_name_whose_poles_lie_in_different_groups_or_none_stays_ambiguous():
    result = _parse_station("", header=_BY_NAME + "紙屋町,weekday,07:00,08:00,50\n八丁堀,weekday,07:00,08:00,50\n")
    assert _codes(result) == [(2, "ambiguous_stop"), (3, "ambiguous_stop")]


def test_a_stop_no_trip_calls_at_is_refused_and_pointed_to_its_name():
    result = _parse_station("P,,weekday,07:00,08:00,50,\nP1,,weekday,07:00,08:00,50,\n")
    assert _codes(result) == [(2, "unserved_stop")]
    assert [o.stop_ids for o in result.observations] == [("P1",)]


def test_a_name_only_an_unserved_stop_carries_is_unknown():
    assert _codes(_parse_station("", header=_BY_NAME + "旧停留所,weekday,07:00,08:00,50\n")) == [(2, "unknown_stop")]


def test_a_route_must_serve_one_of_the_cells_poles():
    rows = "P1,30,weekday,07:00,08:00,50,\nK1,29,weekday,07:00,08:00,50,\n"
    result = _parse_station(rows)
    assert _codes(result) == [(2, "route_not_at_stop")]
    by_name = _parse_station(
        "", header="stop_name,route,day_type,band_start,band_end,boardings\n広島駅,30,weekday,07:00,08:00,50\n"
    )
    assert [(o.stop_ids, o.route_code) for o in by_name.observations] == [(("P1", "P2"), "30")]


def test_one_stop_named_by_id_and_by_name_is_one_cell():
    text = (
        "stop_id,stop_name,day_type,band_start,band_end,boardings\n"
        "K1,,weekday,07:00,08:00,50\n"
        ",紙屋町,weekday,07:00,08:00,50\n"
    )
    single = _build(stops=[("K1", "紙屋町")], routes=[])
    result = parse_upload(text.encode(), single, period_start=_START, period_end=_END)
    assert _codes(result) == [(3, "duplicate")]


def test_a_route_matches_its_long_name_unless_another_route_shares_it():
    rows = "P2,広島駅–己斐線,weekday,07:00,08:00,50,\nP1,広島駅–横川線,weekday,07:00,08:00,50,\n"
    result = _parse_station(rows)
    assert [o.route_code for o in result.observations] == ["30"]
    assert _codes(result) == [(3, "ambiguous_route")]


def test_japanese_headers_are_read():
    header = "停留所名,系統,曜日区分,開始時刻,終了時刻,乗車人員,降車人員\n"
    result = parse_upload(
        (header + "広島駅,29,平日,07:00,08:00,50,40\n").encode(), _CATALOG, period_start=_START, period_end=_END
    )
    (obs,) = result.observations
    assert (obs.stop_ids, obs.route_code, obs.boardings, obs.alightings) == (("S1",), "29", 50, 40)
    header = "停留所ID,路線,開始日,終了日,開始,終了,乗車\n"
    result = parse_upload(
        (header + "S1,29,2026-06-01,2026-06-30,07:00,08:00,50\n").encode(),
        _CATALOG,
        period_start=_START,
        period_end=_END,
    )
    assert [(o.stop_ids, o.day_type) for o in result.observations] == [(("S1",), None)]


def test_a_band_time_with_whole_seconds_is_read_and_other_seconds_are_refused():
    result = _parse(_HEADER + "S1,29,weekday,07:00:00,08:00:00,50,\nS2,29,weekday,07:00:30,08:00,50,\n")
    assert [o.band_start_min for o in result.observations] == [420]
    assert _codes(result) == [(3, "bad_time")]


def test_an_id_too_long_to_store_is_refused_rather_than_failing_the_write():
    long_id = "S" * 300
    catalog = _build(stops=[(long_id, "長い"), ("S1", "短い")], routes=[("R" * 300, None), ("29", None)])
    text = _HEADER + f"{long_id},,weekday,07:00,08:00,50,\nS1,{'R' * 300},weekday,07:00,08:00,50,\n"
    result = parse_upload(text.encode(), catalog, period_start=_START, period_end=_END)
    assert _codes(result) == [(2, "id_too_long"), (3, "id_too_long")]


def test_the_stop_label_is_the_stop_as_written_folded_trimmed_and_capped():
    long_name = "長" * 300
    catalog = _build(stops=[("S1", long_name), ("S4", "ＡＢＣ前")], routes=[])
    text = _BY_NAME + f"{long_name},weekday,07:00,08:00,50\n ABC前 ,weekday,07:00,08:00,50\n"
    labels = [
        o.stop_label for o in parse_upload(text.encode(), catalog, period_start=_START, period_end=_END).observations
    ]
    assert labels == ["長" * 255, "ABC前"]
