"""A report CSV's annotation rows: the chart's own wording for each day
(pipeline.reports.annotation_text), and the preamble block around them
(pipeline.query.formatter.format_annotation_footnotes)."""

import re
from datetime import date
from pathlib import Path

from pipeline.query.formatter import format_annotation_footnotes
from pipeline.reports import annotation_text
from pipeline.reports.annotation_text import annotation_line, annotation_name, rule_text
from pipeline.reports.annotations import Annotation
from pipeline.weather import attribution

FROM, TO = date(2026, 7, 1), date(2026, 7, 31)
LEAD_JA = (
    "注釈：2026-07-01〜2026-07-31に重なる出来事{count}件（日付順）。数値はこれらの日を除いたり補正したりしていません。"
)
NO_ROUTE_JA = "系統ごとのメモ・運行情報は、系統を1つ選んだときに載ります。"


def _alert(title: str | None, body: str | None, cause: str | None = None, effect: str | None = None) -> Annotation:
    d = date(2026, 7, 20)
    return Annotation("service_alert", d, d, title=title, body=body, cause=cause, effect=effect)


def _footnotes(annotations: list[Annotation], failed=(), **kwargs) -> list[str]:
    args = {"from_date": FROM, "to_date": TO, "route": None, "filtered": False} | kwargs
    return format_annotation_footnotes(annotations, list(failed), **args)


def test_rainfall_prints_as_the_chart_prints_a_number():
    d = date(2026, 7, 21)
    assert annotation_name(Annotation("weather_extreme", d, d, value=35.0), "ja") == "大雨（35mm）"
    assert annotation_name(Annotation("weather_extreme", d, d, value=32.5), "ja") == "大雨（32.5mm）"


def test_a_partly_collected_day_just_under_the_rule_never_prints_as_the_rule():
    d = date(2026, 7, 21)
    assert annotation_name(Annotation("feed_outage", d, d, value=49.9), "ja") == "欠測あり（通常日の49%）"


def test_an_alert_whose_header_says_nothing_of_its_own_is_named_by_its_description():
    assert (
        annotation_name(_alert("お知らせ", "大雨のため 一部運休", effect="UNKNOWN_EFFECT"), "ja")
        == "大雨のため 一部運休"
    )
    assert annotation_name(_alert(None, "大雨のため 一部運休", effect="REDUCED_SERVICE"), "ja") == "大雨のため 一部運休"


def test_an_alert_that_states_what_happened_keeps_its_header():
    assert annotation_name(_alert("お知らせ", "大雨のため 一部運休", effect="REDUCED_SERVICE"), "ja") == "お知らせ"
    assert annotation_name(_alert(None, None, effect="DETOUR"), "ja") == "迂回"


def test_an_alert_name_cuts_a_long_description():
    name = annotation_name(_alert(None, "あ" * 100), "ja")
    assert name == "あ" * (annotation_text.ALERT_NAME_CHARS - 1) + "…"


def test_an_alert_line_gives_its_description_cause_and_effect():
    alert = _alert("お知らせ", "大雨のため\n一部運休", cause="WEATHER", effect="REDUCED_SERVICE")
    assert (
        annotation_line(alert, "2026-07-20", "ja")
        == "運行情報: お知らせ「大雨のため 一部運休」（気象・減便、2026-07-20）"
    )
    assert annotation_line(_alert(None, None, effect="DETOUR"), "2026-07-20", "ja") == (
        "運行情報: 迂回（原因の記載なし・迂回、2026-07-20）"
    )


def test_the_rules_print_their_thresholds():
    assert rule_text("weather_extreme", "ja") == "事業者の気象観測地点で日降水量が20mm以上の日"
    assert "50%未満" in rule_text("feed_outage", "ja")
    assert "50%" in rule_text("feed_outage", "en")


def test_the_cut_lengths_are_the_charts():
    source = (Path(__file__).resolve().parents[2] / "frontend/src/components/charts/chartAnnotations.ts").read_text()
    for name in ("ALERT_NAME_CHARS", "ALERT_BODY_CHARS"):
        match = re.search(rf"const {name} = (\d+);", source)
        assert match is not None, name
        assert int(match.group(1)) == getattr(annotation_text, name)


def test_nothing_to_say_adds_no_rows():
    assert _footnotes([]) == []


def test_each_annotation_is_one_row_in_date_order_with_its_rule_after():
    note = Annotation("note", date(2026, 7, 19), date(2026, 7, 19), title="祭り\n交通規制")
    holiday = Annotation("holiday", date(2026, 7, 20), date(2026, 7, 20), title="海の日")
    rain = Annotation("weather_extreme", date(2026, 7, 20), date(2026, 7, 20), value=35.0)
    alert = Annotation(
        "service_alert",
        date(2026, 7, 20),
        date(2026, 7, 26),
        title="お知らせ",
        body="大雨のため 一部運休",
        cause="WEATHER",
        effect="REDUCED_SERVICE",
    )
    assert _footnotes([rain, holiday, alert, note]) == [
        LEAD_JA.format(count=4) + NO_ROUTE_JA,
        "メモ：祭り 交通規制（2026-07-19）",
        "運行情報: お知らせ「大雨のため 一部運休」（気象・減便、2026-07-20〜2026-07-26）",
        "祝日：海の日（2026-07-20）",
        "大雨：大雨（35mm）（2026-07-20）",
        "注釈の基準（メモ）：管理者が事業者・系統について登録したメモ",
        f"注釈の基準（運行情報）：{rule_text('service_alert', 'ja')}",
        "注釈の基準（祝日）：国民の祝日",
        "注釈の基準（大雨）：事業者の気象観測地点で日降水量が20mm以上の日",
        attribution("ja"),
    ]


def test_the_lead_names_the_route_whose_notes_it_includes_and_any_other_filter():
    holiday = Annotation("holiday", date(2026, 7, 20), date(2026, 7, 20), title="海の日")
    lead = _footnotes([holiday], route="R1", filtered=True)[0]
    assert lead == (
        LEAD_JA.format(count=1)
        + "系統R1のメモ・運行情報を含みます。"
        + "曜日・時間帯などの絞り込みにかかわらず、期間内の日付で選んでいます。"
    )


def test_a_run_of_live_sampled_days_is_one_row():
    days = [date(2026, 7, 1), date(2026, 7, 2), date(2026, 7, 3), date(2026, 7, 5)]
    rows = _footnotes([Annotation("live_sampled_day", d, d) for d in days])
    assert rows[:3] == [
        LEAD_JA.format(count=2) + NO_ROUTE_JA,
        "ライブ取得の日：ライブ取得の日（2026-07-01〜2026-07-03）",
        "ライブ取得の日：ライブ取得の日（2026-07-05）",
    ]


def test_past_the_limit_the_typed_kinds_stay_and_the_rest_are_counted():
    live = Annotation("live_sampled_day", date(2026, 7, 2), date(2026, 7, 2))
    rain = Annotation("weather_extreme", date(2026, 7, 10), date(2026, 7, 10), value=21.0)
    alert = _alert(None, None, effect="DETOUR")
    note = Annotation("note", date(2026, 7, 25), date(2026, 7, 25), title="迂回")
    rows = _footnotes([live, rain, alert, note], limit=2)
    assert rows == [
        LEAD_JA.format(count=4) + NO_ROUTE_JA,
        "運行情報: 迂回（原因の記載なし・迂回、2026-07-20）",
        "メモ：迂回（2026-07-25）",
        "ほか2件の注釈は載せていません（大雨・ライブ取得の日）。期間を短くすると載ります。",
        "注釈の基準（メモ）：管理者が事業者・系統について登録したメモ",
        f"注釈の基準（運行情報）：{rule_text('service_alert', 'ja')}",
    ]
    assert attribution("ja") not in rows


def test_a_kind_that_could_not_be_read_is_named():
    assert _footnotes([], failed=["weather_extreme", "service_alert"]) == [
        LEAD_JA.format(count=0) + NO_ROUTE_JA,
        "次の種類の注釈は読み込めず、載せていません：運行情報・大雨",
    ]


def test_the_rows_read_in_english_too():
    holiday = Annotation("holiday", date(2026, 7, 20), date(2026, 7, 20), title="海の日")
    assert _footnotes([holiday], locale="en")[:2] == [
        "Annotations overlapping 2026-07-01 to 2026-07-31: 1, listed by date. The figures neither leave these "
        "days out nor adjust for them. A route's own notes and operator alerts are listed when one route is "
        "selected.",
        "Public holiday: 海の日 (2026-07-20)",
    ]


def test_a_file_spanning_every_route_says_route_notes_are_left_out():
    holiday = Annotation("holiday", date(2026, 7, 20), date(2026, 7, 20), title="海の日")
    lead = _footnotes([holiday], route_choice=False)[0]
    assert lead == LEAD_JA.format(count=1) + "系統ごとのメモ・運行情報は含みません。"


def test_the_lead_names_the_operator_when_the_file_spans_two():
    holiday = Annotation("holiday", date(2026, 7, 20), date(2026, 7, 20), title="海の日")
    lead = _footnotes([holiday], route="R1", agency="市電")[0]
    assert lead.startswith("注釈（市電）：2026-07-01〜2026-07-31に重なる出来事1件（日付順）。")
    assert lead.endswith("系統R1のメモ・運行情報を含みます。")


def test_annotations_read_for_two_routes_are_written_once_each():
    holiday = Annotation("holiday", date(2026, 7, 20), date(2026, 7, 20), title="海の日")
    note_a = Annotation("note", date(2026, 7, 21), date(2026, 7, 21), scope="route", scope_id="R1", title="工事")
    note_b = Annotation("note", date(2026, 7, 22), date(2026, 7, 22), scope="route", scope_id="R2", title="迂回")
    live = [Annotation("live_sampled_day", d, d) for d in (date(2026, 7, 1), date(2026, 7, 2))]
    rows = _footnotes([holiday, *live, note_a, holiday, *live, note_b], route="R1・R2")
    assert rows[:5] == [
        LEAD_JA.format(count=4) + "系統R1・R2のメモ・運行情報を含みます。",
        "ライブ取得の日：ライブ取得の日（2026-07-01〜2026-07-02）",
        "祝日：海の日（2026-07-20）",
        "メモ：工事（2026-07-21）",
        "メモ：迂回（2026-07-22）",
    ]


def test_two_notes_a_reader_cannot_tell_apart_are_one_row_and_one_count():
    d = date(2026, 7, 21)
    first = Annotation("note", d, d, title="工事", body="北側", id=1)
    second = Annotation("note", d, d, title="工事", body="南側", id=2)
    rows = _footnotes([first, second])
    assert rows[0] == LEAD_JA.format(count=1) + NO_ROUTE_JA
    assert rows.count("メモ：工事（2026-07-21）") == 1
