"""The council report downloaded as a workbook or slides, live
(GET /api/{agency}/reports/council_summary?format=xlsx|pptx) and from a
snapshot (GET /api/snapshots/{id}/export), on tests.api.test_council_corridors's
operators."""

from __future__ import annotations

import io

import pytest
from openpyxl import load_workbook
from pptx import Presentation

from pipeline.agg_registry import METHOD_VERSION
from tests.api.test_corridors import api  # noqa: F401 -- a fixture
from tests.api.test_council_corridors import _FROM, _TO, corridor, corridors  # noqa: F401 -- fixtures
from tests.api.test_report_csv_credit import AOMORI, CREDIT_LINES, _set_feed
from tests.fixtures.users import seed_session

_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


async def _live(api, agency_id, fmt, **params):  # noqa: F811
    return await api.get(
        f"/api/{agency_id}/reports/council_summary", params={"from": _FROM, "to": _TO, "format": fmt, **params}
    )


def _header(ws) -> dict:
    block = {}
    for row in ws.iter_rows(min_col=1, max_col=2, values_only=True):
        if row[0] is None:
            break
        block[row[0]] = row[1]
    return block


def _slide_texts(slide) -> list[str]:
    texts = [shape.text_frame.text for shape in slide.shapes if shape.has_text_frame]
    for shape in slide.shapes:
        if shape.has_table:
            texts += [cell.text for row in shape.table.rows for cell in row.cells]
    return texts


def _rename(pg_conn, corridor_id: int, name: str) -> None:
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE corridors SET name = %s WHERE id = %s", (name, corridor_id))
    pg_conn.commit()


async def test_the_workbook_carries_the_reports_sheets_figures_and_stamp(corridors, api):  # noqa: F811
    response = await _live(api, corridors["a"], "xlsx")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == _XLSX
    assert f'filename="council_summary_{_FROM}_{_TO}.xlsx"' in response.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(response.content))
    assert wb.sheetnames == ["summary", "corridors", "definitions", "comparability"]
    for ws in wb.worksheets:
        header = _header(ws)
        assert header["事業者"] == "A交通"
        assert header["算出方法"] == METHOD_VERSION
    json_report = (
        await api.get(f"/api/{corridors['a']}/reports/council_summary", params={"from": _FROM, "to": _TO})
    ).json()
    figures = {row[0]: row[1] for row in wb["summary"].iter_rows(values_only=True) if row[0]}
    assert figures["観測数"] == json_report["rows"][0][2]
    assert figures["定時率"] == json_report["rows"][0][0]
    weekday = {r[0]: r for r in wb["corridors"].iter_rows(values_only=True) if r[3] == "平日"}
    assert weekday["B 広島駅–紙屋町"][4:7] == (14, 12, 85.7)


async def test_a_formula_shaped_corridor_name_stays_inert_text(corridors, pg_conn, api):  # noqa: F811
    _rename(pg_conn, corridors["id"], '=HYPERLINK("http://example.invalid","B")')
    wb = load_workbook(io.BytesIO((await _live(api, corridors["a"], "xlsx")).content))
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                assert cell.data_type != "f", (ws.title, cell.coordinate)
                assert cell.hyperlink is None
    names = {r[0] for r in wb["corridors"].iter_rows(values_only=True) if r[3] == "平日"}
    assert names == {'\'=HYPERLINK("http://example.invalid","B")', "A 八丁堀–紙屋町"}


async def test_the_workbook_is_english_on_request(corridors, api):  # noqa: F811
    wb = load_workbook(io.BytesIO((await _live(api, corridors["a"], "xlsx", lang="en")).content))
    assert _header(wb["summary"])["Method version"] == METHOD_VERSION
    assert any(r[3] == "Weekday" for r in wb["corridors"].iter_rows(values_only=True))


async def test_the_files_credit_is_in_the_files_language_not_the_browsers(corridors, pg_conn, api):  # noqa: F811
    _set_feed(pg_conn, corridors["a"], AOMORI)
    response = await api.get(
        f"/api/{corridors['a']}/reports/council_summary",
        params={"from": _FROM, "to": _TO, "format": "xlsx"},
        headers={"Accept-Language": "en"},
    )
    header = _header(load_workbook(io.BytesIO(response.content))["summary"])
    assert header["事業者"] == "A交通"
    assert header["データ出典"] == CREDIT_LINES[AOMORI]["ja"]


async def test_the_slides_are_three_each_footed_with_the_method_version(corridors, api):  # noqa: F811
    response = await _live(api, corridors["a"], "pptx")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == _PPTX
    deck = Presentation(io.BytesIO(response.content))
    assert len(deck.slides) == 3
    for slide in deck.slides:
        assert any(f"算出方法: {METHOD_VERSION}" in text for text in _slide_texts(slide))
    assert "B 広島駅–紙屋町" in _slide_texts(deck.slides[1])


@pytest.mark.parametrize(("report", "fmt"), [("route_table", "pptx"), ("ranking", "xlsx"), ("ranking", "pptx")])
async def test_only_the_council_report_makes_slides_and_only_it_and_the_route_table_workbooks(
    corridors,  # noqa: F811
    api,  # noqa: F811
    report,
    fmt,
):
    response = await api.get(f"/api/{corridors['a']}/reports/{report}", params={"format": fmt})
    assert response.status_code == 400
    assert "council_summary" in response.json()["detail"]


async def test_lang_still_refuses_the_json_response(corridors, api):  # noqa: F811
    response = await api.get(f"/api/{corridors['a']}/reports/council_summary", params={"lang": "en"})
    assert response.status_code == 400


async def _snapshot(api, aconn, agency_id, screen="council_report") -> str:  # noqa: F811
    sid = (await seed_session(aconn, role="admin")).sid
    created = await api.post(
        "/api/admin/snapshots",
        json={"screen": screen, "agency_id": agency_id, "query": {"from": _FROM, "to": _TO}},
        cookies={"sid": sid},
        headers={"Origin": "http://test"},
    )
    assert created.status_code == 201, created.text
    return created.json()["snapshot_id"]


async def test_a_snapshots_files_hold_its_frozen_figures_and_its_id(corridors, aconn, pg_conn, api):  # noqa: F811
    snapshot_id = await _snapshot(api, aconn, corridors["a"])
    _rename(pg_conn, corridors["id"], "B 改名後")

    response = await api.get(f"/api/snapshots/{snapshot_id}/export", params={"format": "xlsx"})
    assert response.status_code == 200, response.text
    assert snapshot_id in response.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(response.content))
    for ws in wb.worksheets:
        assert _header(ws)["スナップショットID"] == snapshot_id
        assert _header(ws)["算出方法"] == METHOD_VERSION
    names = {r[0] for r in wb["corridors"].iter_rows(values_only=True) if r[3] == "平日"}
    assert names == {"B 広島駅–紙屋町", "A 八丁堀–紙屋町"}

    deck = Presentation(
        io.BytesIO((await api.get(f"/api/snapshots/{snapshot_id}/export", params={"format": "pptx"})).content)
    )
    assert len(deck.slides) == 3
    for slide in deck.slides:
        assert any(snapshot_id in text for text in _slide_texts(slide))

    live = load_workbook(io.BytesIO((await _live(api, corridors["a"], "xlsx")).content))
    assert "B 改名後" in {r[0] for r in live["corridors"].iter_rows(values_only=True)}


async def test_a_snapshots_workbook_is_english_from_its_english_payload(corridors, aconn, api):  # noqa: F811
    snapshot_id = await _snapshot(api, aconn, corridors["a"])
    response = await api.get(f"/api/snapshots/{snapshot_id}/export", params={"format": "xlsx", "lang": "en"})
    assert _header(load_workbook(io.BytesIO(response.content))["summary"])["Snapshot ID"] == snapshot_id


async def test_another_screens_snapshot_and_an_unknown_id_have_no_office_file(corridors, aconn, api):  # noqa: F811
    snapshot_id = await _snapshot(api, aconn, corridors["a"], screen="route_table")
    other = await api.get(f"/api/snapshots/{snapshot_id}/export", params={"format": "xlsx"})
    unknown = await api.get("/api/snapshots/" + "x" * 22 + "/export", params={"format": "xlsx"})
    assert other.status_code == unknown.status_code == 404
    assert other.json() == unknown.json() == {"detail": "snapshot not found"}


async def test_a_snapshot_stored_in_a_shape_the_export_cannot_read_is_refused_not_a_crash(
    corridors,  # noqa: F811
    aconn,
    pg_conn,
    api,  # noqa: F811
):
    snapshot_id = await _snapshot(api, aconn, corridors["a"])
    with pg_conn.cursor() as cur:
        cur.execute(
            "UPDATE snapshots SET payloads = jsonb_set(payloads, '{report,ja,definition}', %s::jsonb) "
            "WHERE snapshot_id = %s",
            ('{"preset": null, "source": "estimated"}', snapshot_id),
        )
    pg_conn.commit()
    response = await api.get(f"/api/snapshots/{snapshot_id}/export", params={"format": "xlsx"})
    assert response.status_code == 422
    assert "cannot read" in response.json()["detail"]


@pytest.mark.parametrize("fmt", ["xlsx", "pptx"])
async def test_a_snapshot_whose_figures_are_of_an_unexpected_shape_is_refused_not_a_crash(
    corridors,  # noqa: F811
    aconn,
    pg_conn,
    api,  # noqa: F811
    fmt,
):
    snapshot_id = await _snapshot(api, aconn, corridors["a"])
    with pg_conn.cursor() as cur:
        cur.execute(
            "UPDATE snapshots SET payloads = jsonb_set(payloads, '{report,ja,rows}', '[5]'::jsonb) "
            "WHERE snapshot_id = %s",
            (snapshot_id,),
        )
    pg_conn.commit()
    response = await api.get(f"/api/snapshots/{snapshot_id}/export", params={"format": fmt})
    assert response.status_code == 422
    assert "cannot read" in response.json()["detail"]
