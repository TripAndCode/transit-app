"""Service Alerts stored in Postgres: the routes they resolve to, the history
they keep, and which agencies' feeds are read."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from pipeline import service_alerts as sa

_FIXTURE = (Path(__file__).parents[1] / "fixtures" / "service_alerts.pb").read_bytes()
_JST = ZoneInfo("Asia/Tokyo")
_FIRST = datetime(2026, 8, 6, 10, tzinfo=_JST)
_LATER = datetime(2026, 8, 8, 10, tzinfo=_JST)


def _timetable(conn, agency_id: int) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO static_trips (agency_id, trip_id, route_id) VALUES (%s, %s, %s)",
            [(agency_id, "T1", "R1"), (agency_id, "T2", "R1"), (agency_id, "T9", "国道・古川線(1021)")],
        )
    conn.commit()


def _rows(conn, agency_id: int) -> dict[str, tuple]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT entity_id, scope, route_codes, first_seen, last_seen, header, description, cause, effect "
            "FROM service_alerts WHERE agency_id = %s",
            (agency_id,),
        )
        return {r[0]: r[1:] for r in cur.fetchall()}


def test_alerts_are_scoped_to_the_routes_their_trips_and_routes_resolve_to(pg_conn, agency_id):
    _timetable(pg_conn, agency_id)
    assert sa.store_alerts(pg_conn, agency_id, sa.parse_alerts(_FIXTURE), _FIRST) == 7
    rows = _rows(pg_conn, agency_id)
    assert {k: (v[0], v[1]) for k, v in rows.items()} == {
        "kure-t1": ("route", ["R1"]),
        "kure-t2": ("route", ["R1"]),
        "detour-r2": ("route", ["R2"]),
        "weather-all": ("agency", []),
        "stop-moved": ("agency", []),
        "ghost-trip": ("route", []),
        "hostile": ("route", ["R1"]),
    }
    assert rows["detour-r2"][6:] == ("CONSTRUCTION", "DETOUR")
    assert len(rows["hostile"][4]) == sa.HEADER_MAX
    assert len(rows["hostile"][5]) == sa.DESCRIPTION_MAX


def test_route_codes_follow_the_one_route_code_rule(pg_conn, agency_id):
    _timetable(pg_conn, agency_id)
    alerts = [
        sa.ParsedAlert("a", [], "UNKNOWN_CAUSE", "DETOUR", "h", "", trip_ids=["T9"]),
        sa.ParsedAlert("b", [], "UNKNOWN_CAUSE", "DETOUR", "h", "", route_ids=["線(77)"]),
    ]
    sa.store_alerts(pg_conn, agency_id, alerts, _FIRST)
    rows = _rows(pg_conn, agency_id)
    assert (rows["a"][1], rows["b"][1]) == (["1021"], ["77"])


def test_an_alert_that_leaves_the_feed_keeps_its_row_and_its_last_sighting(pg_conn, agency_id):
    _timetable(pg_conn, agency_id)
    alerts = sa.parse_alerts(_FIXTURE)
    sa.store_alerts(pg_conn, agency_id, alerts, _FIRST)
    sa.store_alerts(pg_conn, agency_id, [a for a in alerts if a.entity_id != "kure-t2"], _LATER)
    rows = _rows(pg_conn, agency_id)
    assert len(rows) == 7
    assert (rows["kure-t2"][2], rows["kure-t2"][3]) == (_FIRST, _FIRST)
    assert (rows["kure-t1"][2], rows["kure-t1"][3]) == (_FIRST, _LATER)


def test_the_same_alert_under_a_fresh_entity_id_each_poll_stays_one_row(pg_conn, agency_id):
    alerts = [a for a in sa.parse_alerts(_FIXTURE) if a.entity_id == "kure-t1"]
    sa.store_alerts(pg_conn, agency_id, alerts, _FIRST)
    alerts[0].entity_id = "31171bf4-3463-46a7-a11a-930b629d4396"
    sa.store_alerts(pg_conn, agency_id, alerts, _LATER)
    rows = _rows(pg_conn, agency_id)
    assert list(rows) == ["31171bf4-3463-46a7-a11a-930b629d4396"]
    assert rows["31171bf4-3463-46a7-a11a-930b629d4396"][2:4] == (_FIRST, _LATER)


def test_a_later_sighting_resolves_a_trip_the_timetable_gained(pg_conn, agency_id):
    alerts = [a for a in sa.parse_alerts(_FIXTURE) if a.entity_id == "kure-t1"]
    sa.store_alerts(pg_conn, agency_id, alerts, _FIRST)
    assert _rows(pg_conn, agency_id)["kure-t1"][1] == []
    _timetable(pg_conn, agency_id)
    sa.store_alerts(pg_conn, agency_id, alerts, _LATER)
    assert _rows(pg_conn, agency_id)["kure-t1"][1] == ["R1"]


def test_only_live_agencies_with_an_alerts_url_are_read(pg_conn, agency_id):
    with pg_conn.cursor() as cur:
        cur.execute(
            "UPDATE agencies SET alerts_url = 'https://a.example/alerts.bin' WHERE agency_id = %s", (agency_id,)
        )
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url, alerts_url, deleted_at) "
            "VALUES ('gone', 'http://g/rt', 'https://gone.example/alerts.bin', now())"
        )
        cur.execute("INSERT INTO agencies (agency_name, feed_url) VALUES ('no alerts', 'http://n/rt')")
    pg_conn.commit()
    fetched: list[str] = []

    def fetch(url: str) -> bytes:
        fetched.append(url)
        return _FIXTURE

    outcome = sa.ingest_all_alerts(pg_conn, fetch=fetch, clock=lambda: _FIRST)
    assert fetched == ["https://a.example/alerts.bin"]
    assert outcome.stored == {agency_id: 7}
    assert len(_rows(pg_conn, agency_id)) == 7


def test_a_store_that_fails_leaves_the_connection_usable_for_the_next_agency(pg_conn, agency_id, monkeypatch):
    with pg_conn.cursor() as cur:
        cur.execute(
            "UPDATE agencies SET alerts_url = 'https://a.example/alerts.bin' WHERE agency_id = %s", (agency_id,)
        )
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url, alerts_url) "
            "VALUES ('second', 'http://s/rt', 'https://b.example/alerts.bin') RETURNING agency_id"
        )
        second = cur.fetchone()[0]
    pg_conn.commit()
    bad = sa.ParsedAlert("x" * 300, [], "UNKNOWN_CAUSE", "DETOUR", "h", "")
    parse = sa.parse_alerts
    monkeypatch.setattr(sa, "parse_alerts", lambda raw: [bad] if raw == b"bad" else parse(raw))
    outcome = sa.ingest_all_alerts(
        pg_conn, fetch=lambda url: b"bad" if "a.example" in url else _FIXTURE, clock=lambda: _FIRST
    )
    assert outcome.failed == [agency_id]
    assert outcome.stored == {second: 7}


def test_a_sighting_after_a_timetable_rollover_keeps_the_routes_found_before(pg_conn, agency_id):
    _timetable(pg_conn, agency_id)
    alerts = [a for a in sa.parse_alerts(_FIXTURE) if a.entity_id == "kure-t1"]
    sa.store_alerts(pg_conn, agency_id, alerts, _FIRST)
    with pg_conn.cursor() as cur:
        cur.execute("DELETE FROM static_trips WHERE agency_id = %s", (agency_id,))
    pg_conn.commit()
    sa.store_alerts(pg_conn, agency_id, alerts, _LATER)
    row = _rows(pg_conn, agency_id)["kure-t1"]
    assert (row[1], row[3]) == (["R1"], _LATER)


def _reach(conn, agency_id: int) -> dict[str, object]:
    """Each alert's reach_to, None where it is unbounded."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT entity_id, NULLIF(reach_to, 'infinity') FROM service_alerts WHERE agency_id = %s", (agency_id,)
        )
        return dict(cur.fetchall())


def test_each_alert_reaches_to_its_last_period_end_or_sighting(pg_conn, agency_id):
    alerts = sa.parse_alerts(_FIXTURE)
    sa.store_alerts(pg_conn, agency_id, alerts, _FIRST)
    sa.store_alerts(pg_conn, agency_id, alerts, _LATER)
    reach = _reach(pg_conn, agency_id)
    assert reach["kure-t1"] == datetime(2026, 8, 7, tzinfo=_JST)
    assert reach["detour-r2"] == datetime(2026, 8, 12, tzinfo=_JST)
    assert reach["weather-all"] == _LATER
    assert reach["stop-moved"] is None


def test_one_batch_stores_each_distinct_alert_once(pg_conn, agency_id):
    alerts = sa.parse_alerts(_FIXTURE)
    assert sa.store_alerts(pg_conn, agency_id, alerts + alerts, _FIRST) == 7
    assert sa.store_alerts(pg_conn, agency_id, [], _FIRST) == 0
    assert len(_rows(pg_conn, agency_id)) == 7
