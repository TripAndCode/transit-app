"""Writes ``tests/fixtures/service_alerts.pb`` with Google's GTFS-RT bindings,
so the fixture's bytes come from an encoder independent of the hand-rolled
decoder under test. The bindings are not a project dependency; run it as

    uv run --no-project --with gtfs-realtime-bindings python tests/fixtures/build_service_alerts_pb.py

The alerts mirror what Hiroshima's alerts feeds publish: one alert per trip
naming only its trip_id, Japanese-only text, periods from one JST midnight to
the next, the same notice repeated. The rest cover the other selector shapes
and hostile text.
"""

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from google.transit import gtfs_realtime_pb2 as g

JST = ZoneInfo("Asia/Tokyo")
DAY = datetime(2026, 8, 6, tzinfo=JST)
NEXT_DAY = datetime(2026, 8, 7, tzinfo=JST)


def _text(alert_field, *translations: tuple[str | None, str]) -> None:
    for language, text in translations:
        t = alert_field.translation.add()
        t.text = text
        if language is not None:
            t.language = language


def build() -> bytes:
    feed = g.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.timestamp = int(DAY.timestamp()) + 3600

    for alert_id, trip_id in (("kure-t1", "T1"), ("kure-t2", "T2")):
        e = feed.entity.add()
        e.id = alert_id
        a = e.alert
        p = a.active_period.add()
        p.start, p.end = int(DAY.timestamp()), int(NEXT_DAY.timestamp())
        a.cause, a.effect = g.Alert.OTHER_CAUSE, g.Alert.OTHER_EFFECT
        a.informed_entity.add().trip.trip_id = trip_id
        _text(a.header_text, ("ja", "お知らせ（呉）"))
        _text(a.description_text, ("ja", "呉駅の工事に伴い、8番のりばから発車します。"))

    e = feed.entity.add()
    e.id = "detour-r2"
    a = e.alert
    for start, end in (
        (datetime(2026, 8, 3, 9, tzinfo=JST), datetime(2026, 8, 3, 17, tzinfo=JST)),
        (datetime(2026, 8, 10, tzinfo=JST), datetime(2026, 8, 12, tzinfo=JST)),
    ):
        p = a.active_period.add()
        p.start, p.end = int(start.timestamp()), int(end.timestamp())
    a.cause, a.effect = g.Alert.CONSTRUCTION, g.Alert.DETOUR
    a.informed_entity.add().route_id = "R2"
    _text(a.header_text, ("en", "Detour"), ("ja", "迂回運行"))
    _text(a.description_text, ("en", "Route 2 detours via the bridge."))

    e = feed.entity.add()
    e.id = "weather-all"
    a = e.alert
    a.cause, a.effect = g.Alert.WEATHER, g.Alert.SIGNIFICANT_DELAYS
    a.informed_entity.add().agency_id = "hiroshima"
    _text(a.header_text, ("ja-JP", "大雨による遅れ"), ("en", "Delays from heavy rain"))

    e = feed.entity.add()
    e.id = "stop-moved"
    a = e.alert
    p = a.active_period.add()
    p.start = int(DAY.timestamp())
    a.effect = g.Alert.STOP_MOVED
    a.informed_entity.add().stop_id = "S9"
    _text(a.header_text, (None, "のりば変更"))

    e = feed.entity.add()
    e.id = "ghost-trip"
    a = e.alert
    a.informed_entity.add().trip.trip_id = "NOT-IN-TIMETABLE"
    a.effect = g.Alert.NO_SERVICE
    _text(a.header_text, ("ja", "運休"))

    e = feed.entity.add()
    e.id = "withdrawn"
    e.is_deleted = True
    e.alert.effect = g.Alert.NO_SERVICE
    _text(e.alert.header_text, ("ja", "取り消し"))

    e = feed.entity.add()
    e.id = "hostile"
    a = e.alert
    a.informed_entity.add().trip.route_id = "R1"
    _text(a.header_text, ("en", "<script>alert(1)</script><b>bold</b>\x00‮" + "H" * 300))
    _text(a.description_text, ("en", "line one\nline two\t" + "D" * 5000))

    return feed.SerializeToString()


if __name__ == "__main__":
    out = Path(__file__).with_name("service_alerts.pb")
    out.write_bytes(build())
    print(f"wrote {out}")
