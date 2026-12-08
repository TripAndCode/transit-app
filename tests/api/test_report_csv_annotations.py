"""The annotations a report CSV's preamble lists: the holidays, heavy rain and
notes of the period's days, between the definition line and the source
credit, so a reader citing the file sees what the chart marks."""

import json
from datetime import date
from pathlib import Path

import pytest

from tests.fixtures.report_csv import read_report_csv

HIROSHIMA = "https://ajt-mobusta-gtfs.mcapps.jp/realtime/8/trip_updates.bin"
CREDIT = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures" / "data_source_credit_lines.json").read_text(encoding="utf-8")
)[HIROSHIMA]["ja"]
# 2026-07-20 is 海の日.
RANGE = "from=2026-07-18&to=2026-07-21"
LEAD = (
    "注釈：2026-07-18〜2026-07-21に重なる出来事{count}件（日付順）。数値はこれらの日を除いたり補正したりしていません。"
)


@pytest.fixture
def seeded(pg_conn, agency_id, ch_async_client) -> int:
    from api.main import app

    app.state.ch_client = ch_async_client
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE agencies SET feed_url=%s WHERE agency_id=%s", (HIROSHIMA, agency_id))
        cur.execute(
            "INSERT INTO agency_weather_stations (agency_id, station_id, station_name) VALUES (%s, '67437', '広島')",
            (agency_id,),
        )
        cur.execute(
            "INSERT INTO weather_daily_observations (station_id, obs_date, precip_mm, source) "
            "VALUES ('67437', '2026-07-19', 30.0, 'jma_amedas'), ('67437', '2026-07-21', 4.0, 'jma_amedas')"
        )
        cur.executemany(
            "INSERT INTO annotations (agency_id, scope, scope_id, start_date, end_date, title, body) "
            "VALUES (%s, %s, %s, %s, %s, %s, '')",
            [
                (agency_id, "agency", None, date(2026, 7, 18), date(2026, 7, 18), "祭り 交通規制"),
                (agency_id, "route", "R1", date(2026, 7, 21), date(2026, 7, 21), "R1 迂回"),
                (agency_id, "agency", None, date(2026, 6, 1), date(2026, 6, 2), "範囲外"),
            ],
        )
    pg_conn.commit()
    return agency_id


async def _preamble(client, agency_id: int, report_type: str, query: str = "") -> list[str]:
    resp = await client.get(f"/api/{agency_id}/reports/{report_type}?{RANGE}&format=csv{query}")
    assert resp.status_code == 200, resp.text
    return read_report_csv(resp.text).preamble


@pytest.mark.asyncio
async def test_the_period_annotations_sit_between_the_definition_and_the_credit(client, seeded):
    preamble = await _preamble(client, seeded, "ranking")
    lead = preamble.index(LEAD.format(count=3) + "系統ごとのメモ・運行情報は、系統を1つ選んだときに載ります。")
    assert lead >= 1  # after the definition line
    assert preamble[lead + 1 : lead + 4] == [
        "メモ：祭り 交通規制（2026-07-18）",
        "大雨：大雨（30mm）（2026-07-19）",
        "祝日：海の日（2026-07-20）",
    ]
    assert preamble[-1] == CREDIT
    assert not any("範囲外" in row or "R1 迂回" in row for row in preamble)


@pytest.mark.asyncio
async def test_one_route_brings_its_own_notes(client, seeded):
    preamble = await _preamble(client, seeded, "ranking", "&routes=R1&dow=weekday")
    lead = next(i for i, row in enumerate(preamble) if row.startswith("注釈："))
    assert preamble[lead] == (
        LEAD.format(count=4)
        + "系統R1のメモ・運行情報を含みます。"
        + "曜日・時間帯などの絞り込みにかかわらず、期間内の日付で選んでいます。"
    )
    assert "メモ：R1 迂回（2026-07-21）" in preamble


@pytest.mark.asyncio
async def test_the_council_csv_gains_no_annotations(client, seeded):
    preamble = await _preamble(client, seeded, "council_summary")
    assert not any(row.startswith(("注釈", "メモ：", "祝日：", "大雨：")) for row in preamble)
