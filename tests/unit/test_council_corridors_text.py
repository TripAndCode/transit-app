"""The council report's corridor section, as text and as CSV rows."""

import pytest

from pipeline.query.formatter import (
    format_council_corridors,
    format_council_corridors_csv,
    format_council_summary_text,
)
from pipeline.reports.definition import resolve_definition_meta

_REPORT = resolve_definition_meta("council_summary", None, None)
_CORRIDOR_STAMP = resolve_definition_meta("on_time", None, None)


def _point(position, name, state="ok"):
    return {"position": position, "place_id": None if name is None else f"p{position}", "state": state, "name": name}


def _shown(**overrides):
    seen = {
        "samples": 1200,
        "days": 20,
        "shown": True,
        "reason": None,
        "on_time": 960,
        "on_time_pct": 80.0,
        "ci_low": 77.6,
        "ci_high": 82.2,
        "ci_half_width": 2.3,
        "avg_delay_min": 1.4,
        "observed_trips": 1200,
        "coverage_planned_trips": 1500,
        "planned_trips": 1600,
        "delivered_missing": None,
        "coverage_pct": 80.0,
        "clamp_pct": 0.0,
    }
    seen.update(overrides)
    return seen


def _day(day_type, trips, own, share, not_read=()):
    return {"day_type": day_type, "trips": trips, "own_trips": own, "own_share_pct": share, "not_read": list(not_read)}


def _corridor(**overrides):
    corridor = {
        "id": 1,
        "name": "広島駅–紙屋町",
        "points": [_point(0, "広島駅"), _point(1, "八丁堀"), _point(2, "紙屋町")],
        "broken": False,
        "planned": [
            _day("weekday", 14, 12, 85.7),
            _day("saturday", 0, 0, None),
            _day(
                "sunday_holiday", None, None, None, [{"agency_id": 7, "agency_name": "A交通", "status": "read_failed"}]
            ),
        ],
        "observed": [{"position": 0, "place_id": "p0", "observed": _shown()}],
        "others": [{"agency_id": 8, "agency_name": "B電鉄"}],
    }
    corridor.update(overrides)
    return corridor


def _section(corridors, definition=_CORRIDOR_STAMP):
    return {"date": "2026-02-27", "min_consecutive_places": 2, "corridors": corridors, "definition": definition}


@pytest.mark.parametrize(
    ("locale", "expected"),
    [
        (
            "ja",
            [
                "【この事業者が走る路線軸（時刻表は2026-02-27に有効なもの、代表日）】",
                "広島駅–紙屋町：広島駅 → 八丁堀 → 紙屋町",
                "平日の計画便数：全事業者 14便、うちこの事業者 12便（85.7%）",
                "土曜の計画便数：全事業者 0便、うちこの事業者 0便",
                "日祝の計画便数：全事業者 不明、うちこの事業者 不明"
                "。時刻表を読めない事業者があるため割合は出しません：A交通（時刻表をいま読み込めませんでした）",
                "広島駅でのこの事業者の実績：定時率 80.0%（95%区間 77.6〜82.2%）、平均遅延 1.4分、"
                "観測 1,200件、観測カバー率 80.0%",
                "ほかにこの路線軸を走る事業者：B電鉄",
            ],
        ),
        (
            "en",
            [
                "[Corridors this operator runs along (timetables in force on 2026-02-27, typical days)]",
                "広島駅–紙屋町: 広島駅 → 八丁堀 → 紙屋町",
                "Weekday planned trips: 14 by all operators, 12 by this operator (85.7%)",
                "Saturday planned trips: 0 by all operators, 0 by this operator",
                "Sunday & holiday planned trips: unknown by all operators, unknown by this operator"
                "; no share is given, since these operators' timetables were not read: "
                "A交通 (its timetable could not be read just now)",
                "This operator at 広島駅: on time 80.0% (95% interval 77.6–82.2%), mean delay 1.4 min, "
                "1,200 departures observed, coverage 80.0%",
                "Other operators running along it: B電鉄",
            ],
        ),
    ],
)
def test_a_corridor_reads_its_plan_by_day_type_and_its_own_figures_by_place(locale, expected):
    lines, _notes = format_council_corridors(_section([_corridor()]), _REPORT, {}, locale)
    assert lines == expected


def test_an_unreadable_plan_reads_unknown_never_zero():
    day = _day("weekday", None, None, None, [{"agency_id": 7, "agency_name": "A交通", "status": "no_timetable"}])
    lines, _ = format_council_corridors(_section([_corridor(planned=[day])]), _REPORT, {}, "ja")
    planned = lines[2]
    assert planned.startswith("平日の計画便数：全事業者 不明、うちこの事業者 不明")
    assert "0便" not in planned
    rows = format_council_corridors_csv(_section([_corridor(planned=[day])]))
    assert rows[2][4:7] == ["不明", "不明", ""]


def test_withheld_figures_give_the_gate_reason_and_no_rate():
    seen = _shown(shown=False, reason="ci_wide", on_time_pct=None, ci_low=None, ci_high=None, avg_delay_min=None)
    lines, _ = format_council_corridors(
        _section([_corridor(observed=[{"position": 1, "place_id": "p1", "observed": seen}])]), _REPORT, {}, "en"
    )
    assert (
        "This operator at 八丁堀: not shown (On-time % interval ±2.3 points (wider than ±3)), 1,200 departures observed"
    ) in lines
    assert not any("80.0%" in line for line in lines)


def test_a_broken_corridor_says_so_and_names_the_lost_place():
    corridor = _corridor(points=[_point(0, "広島駅"), _point(1, None, "unresolved"), _point(2, "紙屋町")], broken=True)
    lines, _ = format_council_corridors(_section([corridor]), _REPORT, {}, "ja")
    assert lines[1] == "広島駅–紙屋町：広島駅 → （見つからなくなった停留所） → 紙屋町"
    assert lines[2] == "この路線軸は、見つからなくなった停留所か、前の地点と同じ場所になった停留所で途切れています。"


def test_no_corridor_is_one_line_and_an_unread_section_is_not_none():
    none_lines, none_notes = format_council_corridors(_section([]), _REPORT, {}, "en")
    assert none_lines[1:] == [
        "This operator runs along no corridor (calling at 2 or more of its neighbouring places in a row)."
    ]
    assert none_notes == []
    unread_lines, _ = format_council_corridors(_section(None), _REPORT, {}, "en")
    assert unread_lines[1:] == ["The corridors could not be read."]
    assert format_council_corridors_csv(_section(None))[1:] == [["路線軸を読み込めませんでした。"]]


def test_the_definition_note_appears_only_when_the_report_reads_another_window_or_a_filter():
    _, default = format_council_corridors(
        _section([_corridor()]), resolve_definition_meta("on_time", None, None), {}, "ja"
    )
    assert len(default) == 3
    _, legacy = format_council_corridors(
        _section([_corridor()]), resolve_definition_meta("council_summary", None, 60), {}, "ja"
    )
    _, filtered = format_council_corridors(
        _section([_corridor()]), resolve_definition_meta("on_time", None, None), {"filtered": True}, "ja"
    )
    for notes in (legacy, filtered):
        assert notes[-1] == (
            "路線軸の実績は、ここで選んだ定時の幅と系統・曜日・ダイヤ・時間帯の絞り込みによらず、"
            "期間のすべての発車を次の定義で読んでいます。定時の定義（業界標準）：定刻から5分以内の遅れと、1分以内の早発"
        )


def test_the_section_follows_the_report_after_its_only_blank_line():
    payload = {"on_time_pct": 80.0, "avg_delay_min": 1.4, "samples": 1200, "is_stale": False, "clamp_pct": 0}
    plain = format_council_summary_text(payload, _REPORT, "A交通", "2026-02-02", "2026-02-27", locale="ja")
    text = format_council_summary_text(
        payload, _REPORT, "A交通", "2026-02-02", "2026-02-27", locale="ja", corridors=_section([_corridor()])
    )
    head, section = text.split("\n\n")
    assert head == plain
    assert section.startswith("【この事業者が走る路線軸")
    assert section.split("\n")[-1].startswith("※ほかの事業者の実績は示さず")


def test_csv_rows_hold_a_plan_table_and_an_own_figures_table():
    rows = format_council_corridors_csv(_section([_corridor()]))
    assert rows[1][0] == "路線軸"
    assert rows[2] == ["広島駅–紙屋町", "広島駅 → 八丁堀 → 紙屋町", "いいえ", "平日", 14, 12, 85.7, "", "B電鉄"]
    blank = rows.index([])
    assert rows[blank + 1][:3] == ["路線軸", "停留所", "観測した発車"]
    assert rows[blank + 2] == ["広島駅–紙屋町", "広島駅", 1200, 80.0, 77.6, 82.2, 1.4, 80.0, ""]
