"""pipeline.reports.experiments' pure pieces: periods, the gated cell, the
treated-minus-control difference, gap time, and the interval helpers."""

from __future__ import annotations

import math
from datetime import date
from itertools import pairwise
from typing import get_args

import pytest

from api.routers.experiments import Preset
from pipeline.reports import experiments as ex
from pipeline.reports.monitoring import fold
from pipeline.reports.rankings import ON_TIME_PRESETS
from pipeline.reports.stop_supply import AgencyStatus
from pipeline.stats import combined_interval, ratio_mean_interval
from pipeline.stop_supply import HourCell

H = 3600


def test_periods_clip_to_the_last_closed_day():
    spans = ex.periods(date(2026, 3, 10), date(2026, 3, 20), 7, 5, last_closed=date(2026, 3, 15))
    assert [(p.key, p.first, p.last, p.requested_last, p.status, p.days) for p in spans] == [
        ("pre", date(2026, 3, 3), date(2026, 3, 9), date(2026, 3, 9), "ok", 7),
        ("during", date(2026, 3, 10), date(2026, 3, 15), date(2026, 3, 20), "partial", 6),
        ("post", date(2026, 3, 21), date(2026, 3, 15), date(2026, 3, 25), "not_started", 0),
    ]


def test_without_a_post_period_there_are_two():
    spans = ex.periods(date(2026, 3, 10), date(2026, 3, 20), 7, None, last_closed=date(2026, 12, 1))
    assert [p.key for p in spans] == ["pre", "during"]


def _days(*rows: tuple[int, int, int]) -> dict[date, ex.DayCounts]:
    return {date(2026, 3, i + 1): ex.DayCounts(*r) for i, r in enumerate(rows)}


def _cell(days, *, observed=100, planned=100, clamp=0.0, zero=False, strategy="static_join"):
    return ex.observed_cell(
        ingest_strategy=strategy,
        days=days,
        observed_trips=observed,
        planned_trips=planned,
        clamp_pct=clamp,
        zero_delay=zero,
    )


def test_a_cell_the_gate_passes_shows_its_figures():
    # 7 days, 100 observations each, 99 on time, 30 s each: 99.0%, 0.5 min.
    cell = _cell(_days(*[(100, 99, 3000)] * 7), observed=700, planned=700)
    assert (cell["shown"], cell["reason"], cell["on_time_pct"], cell["avg_delay_min"]) == (
        True,
        "predicted_basis",
        99.0,
        0.5,
    )
    assert cell["on_time_ci_low"] < 99.0 < cell["on_time_ci_high"]
    # Every day alike: no spread between days, an interval of the mean alone.
    assert (cell["avg_delay_ci_low"], cell["avg_delay_ci_high"]) == (0.5, 0.5)


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        pytest.param({"observed": 50, "planned": 100}, "coverage_low", id="coverage"),
        pytest.param({"observed": None, "planned": None}, "coverage_unknown", id="plan not split"),
        pytest.param({"observed": 10, "planned": 10}, "ci_wide", id="too few trips"),
        pytest.param({"clamp": 6.0}, "clamp_high", id="clamp"),
        pytest.param({"zero": True}, "zero_delay_feed", id="zero-delay feed"),
    ],
)
def test_a_cell_the_gate_stops_carries_no_figure(kwargs, reason):
    cell = _cell(_days(*[(100, 99, 3000)] * 7), **kwargs)
    assert (cell["shown"], cell["reason"]) == (False, reason)
    for field in (
        "on_time_pct",
        "on_time_ci_low",
        "on_time_ci_high",
        "avg_delay_min",
        "avg_delay_ci_low",
        "avg_delay_ci_high",
    ):
        assert cell[field] is None, field
    assert cell["samples"] == 700


def test_no_observation_is_no_data_never_zero():
    cell = _cell({}, observed=0, planned=100)
    assert (cell["samples"], cell["shown"], cell["reason"], cell["on_time_pct"], cell["avg_delay_min"]) == (
        0,
        False,
        "no_data",
        None,
        None,
    )


def test_a_mean_over_fewer_days_than_the_floor_has_no_interval():
    cell = _cell(_days(*[(1000, 990, 30000)] * 3), observed=3000, planned=3000)
    assert cell["avg_delay_min"] == 0.5
    assert (cell["avg_delay_ci_low"], cell["avg_delay_ci_high"]) == (None, None)


class _Route:
    def __init__(self, planned, delivered, observations=500, trips=500):
        self.planned_trips = planned
        self.service_delivered_pct = delivered
        self.observations = observations
        self.trips_observed = trips


def test_planned_trips_per_day_need_the_plan_split_on_every_day():
    known = ex.supply_cell(
        delivered_missing=None, split_known=True, plan_days=7, route=_Route(520, 98.0), zero_delay=False
    )
    assert (known["planned_trips"], known["planned_trips_per_day"], known["planned_reason"]) == (520, 74.3, None)
    assert known["service_delivered_pct"] == 98.0
    unsplit = ex.supply_cell(
        delivered_missing=None, split_known=False, plan_days=7, route=_Route(520, 98.0), zero_delay=False
    )
    assert (unsplit["planned_trips"], unsplit["planned_trips_per_day"], unsplit["planned_reason"]) == (
        None,
        None,
        "route_plan_unknown",
    )
    assert (unsplit["service_delivered_pct"], unsplit["service_delivered_reason"]) == (None, "route_plan_unknown")
    no_plan = ex.supply_cell(delivered_missing="no_plan", split_known=True, plan_days=0, route=None, zero_delay=False)
    assert (no_plan["planned_trips_per_day"], no_plan["planned_reason"]) == (None, "no_plan")
    unverified = ex.supply_cell(
        delivered_missing="feed_unverified", split_known=True, plan_days=7, route=_Route(520, 98.0), zero_delay=False
    )
    assert (unverified["service_delivered_pct"], unverified["service_delivered_reason"]) == (None, "feed_unverified")


def _figures(on_time, ci, delay, delay_ci, delivered=None, planned=60.0):
    return {
        "on_time_pct": on_time,
        "on_time_ci_low": None if on_time is None else on_time - ci[0],
        "on_time_ci_high": None if on_time is None else on_time + ci[1],
        "avg_delay_min": delay,
        "avg_delay_ci_low": None if delay is None else delay - delay_ci,
        "avg_delay_ci_high": None if delay is None else delay + delay_ci,
        "service_delivered_pct": delivered,
        "service_delivered_ci_low": None,
        "service_delivered_ci_high": None,
        "planned_trips_per_day": planned,
    }


def test_the_difference_of_differences_and_its_mover_interval():
    t_pre, t_after = _figures(90.0, (2.0, 1.0), 1.0, 0.2), _figures(95.0, (1.0, 1.0), 0.8, 0.1, planned=70.0)
    c_pre, c_after = _figures(92.0, (2.0, 2.0), 1.0, 0.2), _figures(91.0, (3.0, 1.0), 1.2, 0.2)
    out = ex.difference(t_pre, t_after, c_pre, c_after, same_operator=True)
    # (95 - 90) - (91 - 92) = 6. Down: sqrt(1² + 1² + 1² + 2²) = sqrt(7); up: sqrt(1² + 2² + 3² + 2²) = sqrt(18).
    on_time = out["on_time_pp"]
    assert on_time["value"] == 6.0 and on_time["reason"] is None
    assert on_time["ci_low"] == math.floor((6 - math.sqrt(7)) * 10) / 10
    assert on_time["ci_high"] == math.ceil((6 + math.sqrt(18)) * 10) / 10
    # (0.8 - 1.0) - (1.2 - 1.0) = -0.4, symmetric half-width sqrt(.1² + .2² + .2² + .2²) = 0.3606.
    assert out["avg_delay_min"]["value"] == -0.4
    assert (out["avg_delay_min"]["ci_low"], out["avg_delay_min"]["ci_high"]) == (-0.8, 0.0)
    # Planned trips are counts of the timetable: no interval.
    assert out["planned_trips_per_day"] == {"value": 10.0, "ci_low": None, "ci_high": None, "reason": None}
    assert out["service_delivered_pp"]["reason"] == "not_comparable"


def test_no_feed_based_difference_is_drawn_across_operators():
    figures = _figures(90.0, (1.0, 1.0), 1.0, 0.1, delivered=99.0)
    out = ex.difference(figures, figures, figures, figures, same_operator=False)
    for name in ("on_time_pp", "avg_delay_min", "service_delivered_pp"):
        assert out[name] == {"value": None, "ci_low": None, "ci_high": None, "reason": "cross_operator"}
    assert out["planned_trips_per_day"]["value"] == 0.0


def test_a_missing_period_or_withheld_figure_draws_no_difference():
    shown, withheld = _figures(90.0, (1.0, 1.0), 1.0, 0.1), _figures(None, (0, 0), None, 0)
    missing = ex.difference(None, shown, shown, shown, same_operator=True)
    assert {v["reason"] for v in missing.values()} == {"period_missing"}
    stopped = ex.difference(shown, withheld, shown, shown, same_operator=True)
    assert stopped["on_time_pp"] == {"value": None, "ci_low": None, "ci_high": None, "reason": "not_comparable"}
    assert stopped["avg_delay_min"]["reason"] == "not_comparable"


def _cells(*departures_sec: int) -> dict[int, HourCell]:
    by_hour: dict[int, list[int]] = {}
    for sec in departures_sec:
        by_hour.setdefault(sec // H, []).append(sec)
    return {
        hour: HourCell(len(secs), min(secs), max(secs), max((b - a for a, b in pairwise(secs)), default=None))
        for hour, secs in by_hour.items()
    }


def test_gap_time_counts_stretches_longer_than_an_hour():
    # 10:00, 11:00, 14:00, 15:00 at one stop and 12:00 at another over
    # 10:00-16:00: only 12:00-14:00 is longer than an hour.
    folded = fold([_cells(10 * H, 11 * H, 14 * H, 15 * H), _cells(12 * H)])
    assert ex.gap_seconds(folded, 10, 16) == 2 * H
    # Without the second stop: 11:00-14:00.
    assert ex.gap_seconds(fold([_cells(10 * H, 11 * H, 14 * H, 15 * H)]), 10, 16) == 3 * H
    # Edges count: 10:00-11:30, then 11:30-13:15 and 13:15-16:00.
    assert ex.gap_seconds(fold([_cells(11 * H + 1800, 13 * H + 900)]), 10, 16) == 5400 + 6300 + 9900
    assert ex.gap_seconds(fold([_cells(10 * H + 1800, 11 * H, 15 * H + 1800)]), 10, 16) == 4 * H + 1800
    # No departure in the band: the whole band.
    assert ex.gap_seconds(fold([_cells(8 * H)]), 10, 16) == 6 * H
    # An hour exactly is not a gap.
    assert ex.gap_seconds(fold([_cells(*(h * H for h in range(10, 16)))]), 10, 16) == 0


def test_a_day_with_an_unreadable_operator_or_no_departure_at_the_hub_is_unknown():
    version = ("v", "c")
    built = {(1, "v", "c"): {"weekday": date(2026, 3, 2)}, (2, "v", "c"): {"weekday": None}}
    cells = {(1, "v", "c"): {"weekday": {"S": _cells(10 * H, 11 * H, 13 * H, 14 * H, 15 * H)}}}
    assert ex.day_gap({1: version}, "weekday", built, cells, set(), 10, 16) == 2 * H
    assert ex.day_gap({1: version, 2: None}, "weekday", built, cells, set(), 10, 16) == "no_timetable"
    assert ex.day_gap({1: version, 2: version}, "weekday", built, cells, set(), 10, 16) == "unknown_day"
    assert ex.day_gap({1: version}, "saturday", built, cells, set(), 10, 16) == "not_built"
    assert ex.day_gap({1: version}, "weekday", built, {}, set(), 10, 16) == "not_served"


def test_the_ratio_mean_interval_by_hand():
    # Three days: (10, 100), (10, 200), (20, 300). Mean 600 / 40 = 15.
    # Residuals: 100 - 150, 200 - 150, 300 - 300 = -50, 50, 0.
    # se² = 3/2 · 5000 / 1600 = 4.6875. Three days leave two degrees of
    # freedom, so the margin is t₂ = 4.3027 standard errors, not z's 1.96.
    low, high = ratio_mean_interval([(10, 100.0), (10, 200.0), (20, 300.0)], min_clusters=3)
    margin = 4.3027 * math.sqrt(4.6875)
    assert (low, high) == pytest.approx((15 - margin, 15 + margin))
    assert ratio_mean_interval([(10, 100.0), (10, 200.0), (0, 0.0)], min_clusters=3) is None


def test_combined_interval_by_hand():
    estimate, low, high = combined_interval([(1, 10.0, 8.0, 11.0), (-1, 4.0, 3.0, 6.0)])
    assert estimate == 6.0
    assert low == pytest.approx(6 - math.sqrt(2**2 + 2**2))
    assert high == pytest.approx(6 + math.sqrt(1**2 + 1**2))


def test_a_period_with_an_unknown_day_has_no_gap_figure():
    assert ex.period_gap([0, 2 * H, 2 * H]) == {"gap_hours_per_day": 1.33, "days": 3, "unknown_days": {}}
    assert ex.period_gap([0, 0]) == {"gap_hours_per_day": 0.0, "days": 2, "unknown_days": {}}
    assert ex.period_gap([2 * H, "not_built", "not_built", "no_timetable"]) == {
        "gap_hours_per_day": None,
        "days": 4,
        "unknown_days": {"no_timetable": 1, "not_built": 2},
    }


def test_a_withheld_ci_wide_cell_keeps_the_width_the_gate_judged():
    cell = _cell(_days(*[(100, 99, 3000)] * 7), observed=10, planned=10)
    assert (cell["reason"], cell["on_time_ci_low"], cell["on_time_ci_high"]) == ("ci_wide", None, None)
    assert cell["on_time_ci_half_width"] > 3.0


def test_a_mean_without_an_interval_draws_no_difference():
    shown = _figures(90.0, (1.0, 1.0), 1.0, 0.1)
    no_interval = {**_figures(90.0, (1.0, 1.0), 1.0, 0.1), "avg_delay_ci_low": None, "avg_delay_ci_high": None}
    out = ex.difference(shown, no_interval, shown, shown, same_operator=True)
    assert out["avg_delay_min"] == {"value": None, "ci_low": None, "ci_high": None, "reason": "no_interval"}
    assert out["on_time_pp"]["value"] == 0.0
    assert out["planned_trips_per_day"]["value"] == 0.0


def test_an_operator_departing_from_none_of_its_kept_stops_leaves_the_day_unknown():
    version = ("v", "c")
    built = {(1, "v", "c"): {"weekday": date(2026, 3, 2)}, (2, "v", "c"): {"weekday": date(2026, 3, 2)}}
    cells = {(1, "v", "c"): {"weekday": {"S": _cells(*(h * H for h in range(10, 16)))}}}
    assert ex.day_gap({1: version}, "weekday", built, cells, set(), 10, 16) == 0
    # Operator 2's kept stops are not in its version at all: the timetable may
    # know them by other ids.
    assert ex.day_gap({1: version, 2: version}, "weekday", built, cells, {(1, "c")}, 10, 16) == "not_served"


def test_an_operator_whose_kept_stops_only_end_trips_adds_no_departure():
    """Operator 2's kept stops are in its version but every trip ends there,
    so the supply aggregates hold no cell for them: it departs nothing there,
    as the places-to-monitor list counts such a stop, and the day is known."""
    version = ("v", "c")
    built = {(1, "v", "c"): {"weekday": date(2026, 3, 2)}, (2, "v", "c"): {"weekday": date(2026, 3, 2)}}
    cells = {(1, "v", "c"): {"weekday": {"S": _cells(10 * H, 11 * H, 14 * H, 15 * H)}}}
    assert ex.day_gap({1: version, 2: version}, "weekday", built, cells, {(1, "c"), (2, "c")}, 10, 16) == 3 * H


def test_the_gap_reasons_name_the_supply_statuses():
    statuses = {s.value for s in AgencyStatus} - {AgencyStatus.OK.value}
    assert statuses | {"not_served"} == set(get_args(ex.GapUnknown))


def test_the_presets_a_request_may_name_are_the_on_time_presets():
    assert set(get_args(Preset)) == set(ON_TIME_PRESETS)
