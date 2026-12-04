"""The automatic annotation kinds' rules, apart from the reads that feed them."""

from datetime import date, timedelta

from pipeline.reports.annotations import FEED_GAP_MIN_PEERS, HEAVY_RAIN_PRECIP_MM, feed_gap_days, holidays
from pipeline.reports.schedule_revision import ScheduleDays
from pipeline.reports.weather import RAIN_BUCKET_LABELS

_MON = date(2026, 8, 3)


def _weekday_rule(d: date) -> str:
    return "weekend" if d.isoweekday() >= 6 else "weekday"


def _weeks(n: int, count: int = 1000) -> dict[date, int]:
    return {_MON + timedelta(days=i): count for i in range(7 * n)}


def test_a_day_under_half_of_a_usual_day_of_its_type_is_a_gap_with_its_share():
    counts = _weeks(2)
    counts[_MON + timedelta(days=2)] = 499
    counts[_MON + timedelta(days=3)] = 500
    assert feed_gap_days(counts, _weekday_rule, _MON, _MON + timedelta(days=13)) == [(_MON + timedelta(days=2), 49.9)]


def test_a_quiet_weekend_is_judged_against_weekends_not_weekdays():
    counts = _weeks(2)
    for i in (5, 6, 12, 13):
        counts[_MON + timedelta(days=i)] = 300
    assert feed_gap_days(counts, _weekday_rule, _MON, _MON + timedelta(days=13)) == []


def test_no_gap_is_claimed_without_enough_peers_or_on_a_day_with_no_observation():
    counts = {_MON + timedelta(days=i): 1000 for i in range(FEED_GAP_MIN_PEERS)}
    counts[_MON + timedelta(days=FEED_GAP_MIN_PEERS)] = 10
    last = _MON + timedelta(days=FEED_GAP_MIN_PEERS)
    assert feed_gap_days(counts, lambda _d: "weekday", _MON, last) == [(last, 1.0)]
    del counts[_MON]
    assert feed_gap_days(counts, lambda _d: "weekday", _MON, last) == []
    counts[_MON] = 0
    assert feed_gap_days(counts, lambda _d: "weekday", _MON, _MON) == []


def test_heavy_rain_sits_at_the_edge_of_the_rain_comparisons_heaviest_bucket():
    assert RAIN_BUCKET_LABELS[-1] == f"{HEAVY_RAIN_PRECIP_MM:g}mm+"


def test_holidays_are_named_as_jpholiday_names_them():
    assert [(a.kind, a.start_date, a.title) for a in holidays(date(2026, 8, 1), date(2026, 8, 31))] == [
        ("holiday", date(2026, 8, 11), "山の日")
    ]


def test_a_boundary_carries_the_version_that_starts_on_it():
    rows = [(1, date(2026, 8, 1), "v1"), (1, date(2026, 8, 2), "v1"), (1, date(2026, 8, 3), "v2")]
    days = ScheduleDays(date(2026, 8, 2), date(2026, 8, 3), rows)
    assert days.boundary_versions() == [(date(2026, 8, 3), "v2")]
    assert days.boundaries() == ["2026-08-03"]
