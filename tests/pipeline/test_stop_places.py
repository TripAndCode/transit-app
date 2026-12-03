"""The places built over the stops in Postgres: which stops PostGIS puts in one
place, that a rebuild leaves the ids where they were, and how many of the
Hiroshima fixtures' stops near another operator's share a place with it."""

import csv
import io
import zipfile
from pathlib import Path

from pipeline import stop_places

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
_HIROSHIMA = ("geiyo", "hirobus", "hiroden", "hirokoh")
# Forty metres north, at Hiroshima's latitude.
_NORTH_40M = 40 / 111_320


def _agency(conn, name: str) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url) VALUES (%s, %s) RETURNING agency_id",
            (name, f"http://example.com/{name}.pb"),
        )
        return cur.fetchone()[0]


def _stops(conn, agency_id: int, rows) -> None:
    with conn.cursor() as cur:
        for stop_id, name, lat, lon in rows:
            cur.execute(
                "INSERT INTO static_stops (agency_id, stop_id, stop_name, stop_lat, stop_lon, geom) "
                "VALUES (%s, %s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326))",
                (agency_id, stop_id, name, lat, lon, lon, lat),
            )


def _places(conn) -> dict[tuple[int, str], str]:
    with conn.cursor() as cur:
        cur.execute("SELECT agency_id, stop_id, place_id FROM stop_place_members")
        return {(a, s): p for a, s, p in cur.fetchall()}


def _rebuilt(conn, **kwargs) -> bool:
    rewritten = stop_places.rebuild(conn, **kwargs)
    conn.commit()
    return rewritten


def test_two_operators_stops_forty_metres_apart_with_one_name_are_one_place(pg_conn):
    a, b = _agency(pg_conn, "A"), _agency(pg_conn, "B")
    _stops(pg_conn, a, [("K1", "紙屋町", 34.3955, 132.4558)])
    _stops(pg_conn, b, [("50020 0", "紙屋町", 34.3955 + _NORTH_40M, 132.4558)])
    _rebuilt(pg_conn)
    places = _places(pg_conn)
    assert places[(a, "K1")] == places[(b, "50020 0")] == stop_places.place_id(a, "K1")


def test_one_name_joins_platforms_across_a_junction_but_not_the_next_stop_down_the_road(pg_conn):
    a, b = _agency(pg_conn, "A"), _agency(pg_conn, "B")
    _stops(pg_conn, a, [("K1", "紙屋町", 34.3955, 132.4558), ("H1", "八丁堀", 34.3940, 132.4617)])
    _stops(pg_conn, b, [("K2", "紙屋町", 34.3955 + 5 * _NORTH_40M, 132.4558)])
    _stops(pg_conn, b, [("H2", "八丁堀", 34.3940 + 10 * _NORTH_40M, 132.4617)])
    _rebuilt(pg_conn)
    places = _places(pg_conn)
    assert places[(a, "K1")] == places[(b, "K2")]
    assert places[(a, "H1")] != places[(b, "H2")]


def test_two_operators_stops_forty_metres_apart_with_unrelated_names_are_two_places(pg_conn):
    a, b = _agency(pg_conn, "A"), _agency(pg_conn, "B")
    _stops(pg_conn, a, [("H1", "八丁堀", 34.3940, 132.4617)])
    _stops(pg_conn, b, [("T1", "立町", 34.3940 + _NORTH_40M, 132.4617)])
    _rebuilt(pg_conn)
    places = _places(pg_conn)
    assert places[(a, "H1")] != places[(b, "T1")]
    with pg_conn.cursor() as cur:
        cur.execute("SELECT name_ja FROM stop_places ORDER BY name_ja")
        assert [r[0] for r in cur.fetchall()] == ["八丁堀", "立町"]


def test_a_rebuild_with_unchanged_members_keeps_every_id_and_writes_nothing(pg_conn):
    a, b = _agency(pg_conn, "A"), _agency(pg_conn, "B")
    _stops(pg_conn, a, [("K1", "紙屋町", 34.3955, 132.4558), ("H1", "八丁堀", 34.3940, 132.4617)])
    _stops(pg_conn, b, [("K9", "紙屋町", 34.3956, 132.4559), ("X", None, 34.40, 132.46)])
    assert _rebuilt(pg_conn)
    first = _places(pg_conn)
    assert _rebuilt(pg_conn) is False
    assert _rebuilt(pg_conn, force=True)
    assert _places(pg_conn) == first
    # A platform joining a place leaves its id alone.
    _stops(pg_conn, b, [("K99", "紙屋町", 34.3957, 132.4560)])
    assert _rebuilt(pg_conn)
    grown = _places(pg_conn)
    assert grown[(b, "K99")] == grown[(a, "K1")] == first[(a, "K1")]
    assert {k: v for k, v in grown.items() if k != (b, "K99")} == first


def test_every_stop_with_a_position_has_one_place_and_a_deleted_agency_none(pg_conn):
    a, b = _agency(pg_conn, "A"), _agency(pg_conn, "B")
    _stops(pg_conn, a, [("S1", "江熊", 34.41, 132.73), ("S2", None, 34.42, 132.74)])
    _stops(pg_conn, b, [("S1", "江熊", 34.41, 132.73)])
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO static_stops (agency_id, stop_id, stop_name) VALUES (%s, 'nowhere', '江熊')", (a,))
    _rebuilt(pg_conn)
    assert set(_places(pg_conn)) == {(a, "S1"), (a, "S2"), (b, "S1")}
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE agencies SET deleted_at = now() WHERE agency_id = %s", (b,))
    assert _rebuilt(pg_conn)
    assert set(_places(pg_conn)) == {(a, "S1"), (a, "S2")}


def test_stops_named_only_with_spaces_are_unnamed_and_merge_with_nothing(pg_conn):
    a, b = _agency(pg_conn, "A"), _agency(pg_conn, "B")
    _stops(pg_conn, a, [("W1", "  ", 34.41, 132.73)])
    _stops(pg_conn, b, [("W2", "\u3000", 34.41 + _NORTH_40M / 4, 132.73)])
    _rebuilt(pg_conn)
    places = _places(pg_conn)
    assert places[(a, "W1")] != places[(b, "W2")]
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM stop_places WHERE name_ja IS NULL")
        assert cur.fetchone()[0] == 2


def test_the_lowest_member_is_lowest_in_code_point_order(pg_conn):
    a = _agency(pg_conn, "A")
    _stops(pg_conn, a, [("a1", "紙屋町", 34.3955, 132.4558), ("B1", "紙屋町", 34.3956, 132.4558)])
    _rebuilt(pg_conn)
    assert set(_places(pg_conn).values()) == {stop_places.place_id(a, "B1")}


def _runs(conn) -> list[tuple[str, int | None]]:
    with conn.cursor() as cur:
        cur.execute("SELECT status, rows FROM pipeline_runs WHERE kind = 'places' ORDER BY run_id")
        return cur.fetchall()


def test_a_refresh_that_rebuilds_is_recorded_as_a_places_run_and_one_that_does_not_is_not(pg_conn):
    a = _agency(pg_conn, "A")
    _stops(pg_conn, a, [("S1", "江熊", 34.41, 132.73), ("S2", "宝町", 34.39, 132.47)])
    pg_conn.commit()
    assert stop_places.refresh(pg_conn)
    assert stop_places.refresh(pg_conn) is False
    assert _runs(pg_conn) == [("ok", 2)]


def test_refresh_leaves_the_last_places_standing_when_a_rebuild_fails(pg_conn, monkeypatch):
    a = _agency(pg_conn, "A")
    _stops(pg_conn, a, [("S1", "江熊", 34.41, 132.73)])
    # A refresh runs in a transaction of its own, after the caller's commit.
    pg_conn.commit()
    assert stop_places.refresh(pg_conn)
    before = _places(pg_conn)
    _stops(pg_conn, a, [("S2", "宝町", 34.39, 132.47)])
    pg_conn.commit()

    def broken(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(stop_places, "build_places", broken)
    assert stop_places.refresh(pg_conn) is False
    assert _places(pg_conn) == before
    # The board shows the failure, not only the log.
    with pg_conn.cursor() as cur:
        cur.execute("SELECT status, error FROM pipeline_runs WHERE kind = 'places' ORDER BY run_id")
        assert [(status, "boom" in (error or "")) for status, error in cur.fetchall()] == [
            ("ok", False),
            ("error", True),
        ]


def _load_fixture_stops(conn, name: str) -> int:
    agency_id = _agency(conn, name)
    with zipfile.ZipFile(_FIXTURES / f"{name}_static.zip") as zf:
        text = io.TextIOWrapper(zf.open("stops.txt"), encoding="utf-8-sig")
        rows = [
            (r["stop_id"], r["stop_name"], float(r["stop_lat"]), float(r["stop_lon"]))
            for r in csv.DictReader(text)
            if r["stop_lat"] and r["stop_lon"]
        ]
    _stops(conn, agency_id, rows)
    return agency_id


# Each stop with another operator's stop within the radius, and whether one
# of those shares its place.
_SHARED_SQL = """
    SELECT bool_or(mb.place_id = ma.place_id)
    FROM static_stops a
    JOIN static_stops b ON b.agency_id <> a.agency_id AND ST_DWithin(a.geom, b.geom, 0.001)
     AND ST_DWithin(a.geom::geography, b.geom::geography, %s)
    JOIN stop_place_members ma ON ma.agency_id = a.agency_id AND ma.stop_id = a.stop_id
    JOIN stop_place_members mb ON mb.agency_id = b.agency_id AND mb.stop_id = b.stop_id
    GROUP BY a.agency_id, a.stop_id
"""


def test_most_hiroshima_stops_near_another_operators_share_its_place(pg_conn):
    for name in _HIROSHIMA:
        _load_fixture_stops(pg_conn, name)
    _rebuilt(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute(_SHARED_SQL, (50,))
        shared = [r[0] for r in cur.fetchall()]
        cur.execute(
            "SELECT count(*) FROM static_stops s LEFT JOIN stop_place_members m USING (agency_id, stop_id) "
            "WHERE m.place_id IS NULL"
        )
        unplaced = cur.fetchone()[0]
    assert unplaced == 0
    assert len(shared) > 1000
    assert sum(shared) / len(shared) >= 0.9
