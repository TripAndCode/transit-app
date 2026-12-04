"""Service Alerts parsing and the ingest loop, apart from the database.

``service_alerts.pb`` is written by Google's bindings
(tests/fixtures/build_service_alerts_pb.py), so these hold the hand-rolled
decoder to an independent encoder."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from pipeline import service_alerts as sa
from pipeline.reports.annotations import alert_dates
from pipeline.url_guard import FeedURLError
from tests.fixtures.gtfs_rt import _len_delimited, _string, _uint, header_only_feed

_FIXTURE = (Path(__file__).parents[1] / "fixtures" / "service_alerts.pb").read_bytes()
_JST = ZoneInfo("Asia/Tokyo")


def _by_id() -> dict[str, sa.ParsedAlert]:
    return {a.entity_id: a for a in sa.parse_alerts(_FIXTURE)}


def test_the_fixtures_alerts_decode_as_the_bindings_wrote_them():
    alerts = _by_id()
    assert list(alerts) == ["kure-t1", "kure-t2", "detour-r2", "weather-all", "stop-moved", "ghost-trip", "hostile"]
    kure = alerts["kure-t1"]
    day = int(datetime(2026, 8, 6, tzinfo=_JST).timestamp())
    assert kure.periods == [(day, day + 86400)]
    assert (kure.cause, kure.effect) == ("OTHER_CAUSE", "OTHER_EFFECT")
    assert kure.header == "お知らせ（呉）"
    assert kure.description == "呉駅の工事に伴い、8番のりばから発車します。"
    assert (kure.route_ids, kure.trip_ids) == ([], ["T1"])
    detour = alerts["detour-r2"]
    assert (detour.cause, detour.effect, detour.route_ids, len(detour.periods)) == ("CONSTRUCTION", "DETOUR", ["R2"], 2)


def test_japanese_is_preferred_then_english_then_the_first_translation():
    alerts = _by_id()
    assert alerts["detour-r2"].header == "迂回運行"
    assert alerts["detour-r2"].description == "Route 2 detours via the bridge."
    assert alerts["weather-all"].header == "大雨による遅れ"
    assert alerts["stop-moved"].header == "のりば変更"


def test_an_alert_naming_no_route_or_trip_is_agency_wide_and_one_naming_a_trip_is_not():
    alerts = _by_id()
    assert not alerts["weather-all"].names_routes
    assert not alerts["stop-moved"].names_routes
    assert alerts["kure-t1"].names_routes
    assert alerts["ghost-trip"].names_routes
    assert alerts["hostile"].route_ids == ["R1"]


def test_missing_cause_and_effect_read_as_the_proto_defaults_and_an_open_period_side_as_none():
    alerts = _by_id()
    assert alerts["weather-all"].periods == []
    assert alerts["stop-moved"].cause == "UNKNOWN_CAUSE"
    assert alerts["stop-moved"].periods[0][1] is None


def test_a_deleted_entity_is_skipped():
    assert "withdrawn" not in _by_id()


def test_hostile_text_is_stored_as_bounded_plain_text():
    hostile = _by_id()["hostile"]
    assert len(hostile.header) == sa.HEADER_MAX
    assert hostile.header.startswith("<script>alert(1)</script><b>bold</b>")
    assert "\x00" not in hostile.header and "‮" not in hostile.header
    assert hostile.header.endswith("…")
    assert len(hostile.description) == sa.DESCRIPTION_MAX
    assert hostile.description.startswith("line one line two D")


def test_plain_text_replaces_bad_utf8_and_control_characters():
    assert sa.plain_text(b"ok\xff\x00\x07go", 50) == "ok� go"
    assert sa.plain_text("abcdef", 4) == "abc…"


def _alert(
    entity_id: bytes | None, *, header: str = "h", cause: int | None = None, routes: int = 0, periods: int = 0
) -> bytes:
    alert = b"".join(_len_delimited(1, _uint(1, 1000 + i) + _uint(2, 2000 + i)) for i in range(periods))
    alert += b"".join(_len_delimited(5, _string(2, f"R{i}")) for i in range(routes))
    if cause is not None:
        alert += _uint(6, cause)
    alert += _len_delimited(10, _len_delimited(1, _string(1, header)))
    entity = (_string(1, entity_id.decode()) if entity_id is not None else b"") + _len_delimited(5, alert)
    return _len_delimited(2, entity)


def test_an_unknown_cause_reads_as_unknown_and_counts_are_capped():
    feed = header_only_feed(1) + _alert(b"x", cause=99, periods=sa.MAX_PERIODS + 5)
    [parsed] = sa.parse_alerts(feed)
    assert parsed.cause == "UNKNOWN_CAUSE"
    assert len(parsed.periods) == sa.MAX_PERIODS


def test_an_alert_is_what_it_says_whatever_entity_id_carries_it(monkeypatch):
    monkeypatch.setattr(sa, "MAX_ALERTS", 3)
    feed = (
        header_only_feed(1)
        + _alert(None, header="a")
        + _alert(b"fresh-uuid", header="a")
        + b"".join(_alert(f"n{i}".encode(), header=f"n{i}") for i in range(5))
    )
    assert [(a.entity_id, a.header) for a in sa.parse_alerts(feed)] == [("", "a"), ("n0", "n0"), ("n1", "n1")]
    [first] = sa.parse_alerts(header_only_feed(1) + _alert(b"uuid-1", header="運休"))
    [again] = sa.parse_alerts(header_only_feed(2) + _alert(b"uuid-2", header="運休"))
    [edited] = sa.parse_alerts(header_only_feed(2) + _alert(b"uuid-2", header="運休（終日）"))
    assert first.key == again.key != edited.key


def test_a_body_that_is_not_a_feed_is_refused_and_an_empty_feed_holds_nothing():
    with pytest.raises(sa.NotAFeed):
        sa.parse_alerts(b"<?xml version='1.0'?><Error><Code>AccessDenied</Code></Error>")
    assert sa.parse_alerts(header_only_feed(1)) == []


def _midnight(y: int, m: int, d: int) -> datetime:
    return datetime(y, m, d, tzinfo=_JST)


def test_a_period_from_one_jst_midnight_to_the_next_is_that_one_day():
    seen = _midnight(2026, 8, 6) + timedelta(hours=10)
    start, end = _midnight(2026, 8, 6), _midnight(2026, 8, 7)
    assert alert_dates(start.astimezone(timezone.utc), end.astimezone(timezone.utc), seen, seen) == (
        start.date(),
        start.date(),
    )


def test_open_sides_run_to_the_sightings_and_never_end_before_they_start():
    first, last = _midnight(2026, 8, 2) + timedelta(hours=9), _midnight(2026, 8, 4) + timedelta(hours=9)
    assert alert_dates(None, None, first, last) == (first.date(), last.date())
    later = _midnight(2026, 8, 20)
    assert alert_dates(later, None, first, last) == (later.date(), later.date())


class _Cursor:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, sql, params=None):
        pass

    def fetchall(self):
        return self.rows

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Conn:
    def __init__(self, roster):
        self.roster = roster

    def cursor(self):
        return _Cursor(self.roster)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_one_agencys_failed_fetch_or_bad_body_leaves_the_others_stored(monkeypatch, caplog):
    roster = [
        (1, "https://a.example/alerts.bin?key=SECRET"),
        (2, "https://b.example/alerts.bin"),
        (3, "https://c.example/alerts.bin"),
    ]
    stored: list[int] = []
    monkeypatch.setattr(sa, "store_alerts", lambda conn, aid, alerts, seen: stored.append(aid) or len(alerts))

    def fetch(url: str) -> bytes:
        if "a.example" in url:
            raise FeedURLError(f"fetching {url} ran past its deadline")
        if "b.example" in url:
            return b"<html>403</html>"
        return _FIXTURE

    caplog.set_level(logging.WARNING, logger="pipeline.service_alerts")
    outcome = sa.ingest_all_alerts(_Conn(roster), fetch=fetch)
    assert outcome.failed == [1, 2]
    assert outcome.stored == {3: 7}
    assert stored == [3]
    assert "SECRET" not in caplog.text


def test_the_alerts_fetch_goes_through_the_ssrf_guard(monkeypatch):
    seen = {}

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b"feed"

    def guarded(url, **kwargs):
        seen.update(kwargs, url=url)
        return _Resp()

    monkeypatch.setattr(sa, "safe_urlopen", guarded)
    assert sa.fetch_alerts("https://a.example/alerts.bin") == b"feed"
    assert seen["max_bytes"] == sa.ALERTS_MAX_BYTES
    assert seen["deadline"] is not None


def test_an_alerts_url_pointing_inside_is_refused_before_any_connection(monkeypatch):
    def no_connection(*_args, **_kwargs):
        raise AssertionError("connected")

    monkeypatch.setattr("pipeline.url_guard._opener.open", no_connection)
    with pytest.raises(FeedURLError):
        sa.fetch_alerts("http://169.254.169.254/latest/meta-data")
    with pytest.raises(FeedURLError):
        sa.fetch_alerts("file:///etc/passwd")


def test_hiroshimas_real_alerts_feed_reads_as_one_notice_per_trip_with_stable_keys():
    """Two captures of 広島電鉄's alerts feed, minutes apart: the same 36
    notices, each naming one trip, under entity ids minted afresh per fetch."""
    fixtures = Path(__file__).parents[1] / "fixtures"
    first = sa.parse_alerts((fixtures / "hiroden_alerts_1.bin").read_bytes())
    second = sa.parse_alerts((fixtures / "hiroden_alerts_2.bin").read_bytes())
    assert len(first) == len(second) == 36
    assert {a.entity_id for a in first}.isdisjoint({a.entity_id for a in second})
    assert {a.key for a in first} == {a.key for a in second}
    alert = first[0]
    assert (alert.header, alert.cause, alert.effect) == ("お知らせ（広電）", "OTHER_CAUSE", "OTHER_EFFECT")
    assert alert.description.startswith("呉駅の工事に伴い")
    assert alert.route_ids == [] and len(alert.trip_ids) == 1
    assert len(alert.periods) == 1 and alert.periods[0][1] - alert.periods[0][0] == 86400


def test_a_cut_never_splits_a_character_or_drops_its_combining_mark():
    lead = "あ" * 8
    assert sa.plain_text(lead + "𠮷" + "い" * 5, 10) == lead + "𠮷…"
    assert sa.plain_text(lead + "が" + "い" * 5, 10) == lead + "が…"
    assert sa.plain_text((lead + "が").encode(), 20) == lead + "が"
