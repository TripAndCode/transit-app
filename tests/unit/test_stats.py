"""Pure-logic tests for pipeline/stats.py (Wilson interval + confidence flag)."""

import math

import pytest

from pipeline.stats import (
    _outward_tenths,
    annotate_on_time_pct_confidence,
    bunching_interval_pct,
    ewt_interval_min,
    ewt_sec_of_days,
    jackknife_variance,
    on_time_pct_margin_pp,
    pct_is_uncertain,
    t_quantile_95,
    wilson_interval,
    wilson_interval_of_size,
)


def test_wilson_interval_matches_known_reference():
    # p=0.5, n=100, 95% CI ~ (0.404, 0.596) -- a widely-cited reference point.
    low, high = wilson_interval(50, 100)
    assert low == pytest.approx(0.4038, abs=1e-3)
    assert high == pytest.approx(0.5962, abs=1e-3)


def test_wilson_interval_narrows_with_more_samples_at_same_proportion():
    low_small, high_small = wilson_interval(10, 100)  # 10%
    low_big, high_big = wilson_interval(100, 1000)  # same 10%, 10x the n
    assert (high_big - low_big) < (high_small - low_small)


def test_wilson_interval_bounds_stay_within_unit_range():
    for successes, n in [(0, 1), (1, 1), (0, 50), (50, 50), (25, 50)]:
        low, high = wilson_interval(successes, n)
        assert 0.0 <= low <= high <= 1.0


def test_wilson_interval_zero_n_is_maximally_uninformative():
    assert wilson_interval(0, 0) == (0.0, 1.0)


def test_wilson_interval_rejects_out_of_range_successes():
    with pytest.raises(ValueError):
        wilson_interval(11, 10)
    with pytest.raises(ValueError):
        wilson_interval(-1, 10)


def test_pct_is_uncertain_true_for_thin_sample():
    # 20/25 = 80% on a small n: wide interval, should read as uncertain.
    assert pct_is_uncertain(20, 25) is True


def test_pct_is_uncertain_false_for_large_confident_sample():
    # 270/300 = 90% on a comfortably large n: interval narrows under the
    # default 5pp half-width cutoff.
    assert pct_is_uncertain(270, 300) is False


def test_pct_is_uncertain_zero_samples_is_always_uncertain():
    assert pct_is_uncertain(0, 0) is True


def test_pct_is_uncertain_boundary_uses_strict_greater_than():
    # A half-width exactly AT the cutoff must not be flagged (only strictly
    # exceeding it should be) -- construct one via the cutoff itself.
    low, high = wilson_interval(270, 300)
    half_width_pp = (high - low) * 100 / 2
    assert pct_is_uncertain(270, 300, max_half_width_pp=half_width_pp) is False
    assert pct_is_uncertain(270, 300, max_half_width_pp=half_width_pp - 1e-9) is True


def test_annotate_on_time_pct_confidence_appends_bool_without_mutating_input():
    rows = [("14081", "平日", 80.0, 0.5, 25), ("14082", "平日", 90.0, 0.5, 300)]
    out = annotate_on_time_pct_confidence(rows)
    assert len(out) == 2
    assert out[0][:5] == rows[0]
    assert out[0][5] is True
    assert out[1][:5] == rows[1]
    assert out[1][5] is False
    # Original rows list/tuples must be untouched (display-layer only).
    assert rows == [("14081", "平日", 80.0, 0.5, 25), ("14082", "平日", 90.0, 0.5, 300)]


def test_annotate_on_time_pct_confidence_empty_list():
    assert annotate_on_time_pct_confidence([]) == []


@pytest.mark.parametrize(
    ("pct", "samples", "margin"),
    [
        # The width follows the percentage as much as the count: a route
        # observed 112 times at 100% is tighter than one observed 189 times
        # at 59.8%.
        (100.0, 112, 1.7),
        (59.8, 189, 7.0),
        (67.9, 28, 16.4),
        (90.0, 300, 3.5),
    ],
)
def test_on_time_pct_margin_is_the_wilson_half_width_in_points(pct, samples, margin):
    assert on_time_pct_margin_pp(pct, samples) == margin


def test_a_flagged_percentage_never_reads_as_within_the_cutoff():
    """The margin rounds up, so a percentage the caveat flags never shows a
    margin at or under the 5-point cutoff it was flagged for exceeding."""
    for samples in range(21, 600):
        for tenths in range(0, 1001, 7):
            pct = tenths / 10
            successes = round(pct / 100 * samples)
            if pct_is_uncertain(successes, samples):
                assert on_time_pct_margin_pp(pct, samples) > 5.0, (pct, samples)


def test_wilson_interval_symmetry_around_half():
    """The interval for p and 1-p (same n) must be mirror images."""
    low_a, high_a = wilson_interval(30, 100)
    low_b, high_b = wilson_interval(70, 100)
    assert low_b == pytest.approx(1 - high_a, abs=1e-9)
    assert high_b == pytest.approx(1 - low_a, abs=1e-9)


def test_wilson_interval_matches_hand_derivation_for_10pct():
    # Hand-derived per the Wilson score formula for successes=10, n=100 (see
    # pipeline/stats.py's docstring for the same z=1.959964).
    z = 1.959964
    n = 100
    phat = 0.10
    z2 = z * z
    denom = 1 + z2 / n
    center = phat + z2 / (2 * n)
    margin = z * math.sqrt((phat * (1 - phat) + z2 / (4 * n)) / n)
    expected_low = (center - margin) / denom
    expected_high = (center + margin) / denom
    low, high = wilson_interval(10, 100)
    assert low == pytest.approx(expected_low)
    assert high == pytest.approx(expected_high)


@pytest.mark.parametrize(("pct", "samples"), [(80.0, 25), (90.0, 300), (59.8, 189), (100.0, 112), (50.0, 0)])
def test_the_low_confidence_flag_is_the_one_the_annotation_appends(pct, samples):
    from pipeline.stats import on_time_pct_low_confidence

    [annotated] = annotate_on_time_pct_confidence([("R", None, pct, 0.5, samples)])
    assert on_time_pct_low_confidence(pct, samples) is annotated[5]


def test_t_quantile_reads_the_table_then_the_expansion():
    assert t_quantile_95(1) == 12.7062
    assert t_quantile_95(4) == 2.7764
    assert t_quantile_95(30) == 2.0423
    # df 40, past the table: the published two-sided 95% value is 2.0211, df 120 is 1.9799.
    assert t_quantile_95(40) == pytest.approx(2.0211, abs=5e-4)
    assert t_quantile_95(120) == pytest.approx(1.9799, abs=5e-4)
    assert t_quantile_95(10_000) == pytest.approx(1.9602, abs=5e-4)
    with pytest.raises(ValueError):
        t_quantile_95(0)


def test_wilson_of_a_real_size_matches_the_integer_form():
    assert wilson_interval_of_size(0.5, 100) == wilson_interval(50, 100)
    assert wilson_interval_of_size(0.1, 0) == (0.0, 1.0)


def test_jackknife_variance():
    # Leave-one-out values 25, 22.5, 20, 17.5, 15: mean 20, squared deviations
    # 25 + 6.25 + 0 + 6.25 + 25 = 62.5, times (k-1)/k = 4/5 -> 50.
    assert jackknife_variance([25, 22.5, 20, 17.5, 15]) == pytest.approx(50.0)


def test_outward_rounding_keeps_an_exact_tenth_and_widens_anything_else():
    assert _outward_tenths(0.3, 0.7000000000000001) == (0.3, 0.7)
    assert _outward_tenths(0.31, 0.71) == (0.3, 0.8)
    assert _outward_tenths(-0.31, 0.2) == (-0.4, 0.2)


def _day(actual_q, sched=(4800.0, 2304000.0), n=10, actual_s=4800.0):
    return {
        "actual_samples": n,
        "actual_headway_sum_sec": actual_s,
        "actual_headway_sumsq_sec2": actual_q,
        "scheduled_headway_sum_sec": sched[0],
        "scheduled_headway_sumsq_sec2": sched[1],
    }


# Every day: ten gaps summing 4800 s against a scheduled mean wait of 240 s
# (2304000 / (2 * 4800)). The actual mean wait is sum(Q) / (2 * sum(S)).
_EWT_DAYS = [_day(q) for q in (2304000.0, 2400000.0, 2496000.0, 2592000.0, 2688000.0)]


def test_ewt_interval_is_a_day_jackknife_in_minutes():
    # sum(Q) = 12,480,000 over 2 * 24,000 = 260 s, so EWT = 260 - 240 = 20 s.
    assert ewt_sec_of_days(_EWT_DAYS) == pytest.approx(20.0)
    # Leaving out a day: (12.48M - Q_i) / (2 * 19,200) - 240 = 25, 22.5, 20, 17.5, 15 s.
    # Jackknife variance 50 s^2 (see the variance test), sd 7.0711 s; t(4) = 2.7764,
    # so 20 +/- 19.6327 s = 0.3673 to 39.6327 s = 0.006122 to 0.660545 min,
    # outward to a tenth: 0.0 to 0.7.
    assert ewt_interval_min(_EWT_DAYS) == (0.0, 0.7)


def test_ewt_interval_may_be_negative_and_is_not_clamped():
    # Each Q down by 384,000 (1,920,000 over 2 * 24,000 = 40 s): EWT = -20 s, and the same 19.6327 s half width
    # gives -39.6327 to -0.3673 s = -0.660545 to -0.006122 min -> -0.7 to -0.0.
    days = [_day(d["actual_headway_sumsq_sec2"] - 384000.0) for d in _EWT_DAYS]
    low, high = ewt_interval_min(days)
    assert (low, high) == (-0.7, 0.0)
    assert not math.copysign(1, high) < 0


def test_ewt_interval_needs_five_days_and_every_leave_one_out_figure():
    assert ewt_interval_min(_EWT_DAYS[:4]) is None
    # A day with no scheduled sums leaves the figure itself unknown.
    assert ewt_interval_min([*_EWT_DAYS[:4], _day(2304000.0, sched=(None, None))]) is None
    # Four days keep no scheduled wait; the fifth alone holds it, so leaving the fifth out
    # leaves a scheduled sum of 0 and no wait to compare against.
    zeros = [_day(2304000.0, sched=(0.0, 0.0)) for _ in range(4)]
    assert ewt_sec_of_days([*zeros, _day(2304000.0)]) is not None
    assert ewt_interval_min([*zeros, _day(2304000.0)]) is None


def test_bunching_interval_widens_for_a_design_effect_above_one():
    # Five days of 100 gaps, 50 bunched on one: p = 50/500 = 10%. Leave-one-out rates:
    # 50/400 = 0.125 four times and 0/400 = 0; mean 0.1, squared deviations
    # 4 * 0.000625 + 0.01 = 0.0125, variance 4/5 * 0.0125 = 0.01. Binomial variance
    # 0.1 * 0.9 / 500 = 0.00018, so deff = 55.56 and n_eff = 500 / 55.56 = 9.0.
    # Wilson at p = 0.1, n = 9, z = t(4) = 2.7764: 0.009626 to 0.559453,
    # i.e. 0.9626% to 55.9453%, outward 0.9 to 56.0.
    days = [(0, 100)] * 4 + [(50, 100)]
    assert bunching_interval_pct(days) == (0.9, 56.0)
    # Never narrower than the gap-count Wilson at the same z.
    plain_low, plain_high = wilson_interval(50, 500, t_quantile_95(4))
    low, high = bunching_interval_pct(days)
    assert low <= plain_low * 100 and high >= plain_high * 100


def test_bunching_with_no_bunched_gap_falls_back_to_the_gap_count_wilson():
    # p = 0, every leave-one-out rate 0: variance 0, deff 1, n_eff 500. Wilson(0, 500)
    # at z = 2.7764 is 0 to 0.015183 -> 0.0% to 1.5183%, outward 0.0 to 1.6.
    days = [(0, 100)] * 5
    assert bunching_interval_pct(days) == (0.0, 1.6)
    _, high = wilson_interval(0, 500, t_quantile_95(4))
    assert high * 100 == pytest.approx(1.5183, abs=1e-3)


def test_bunching_interval_contains_the_rate_and_stays_in_range():
    days = [(10, 100), (12, 100), (8, 100), (11, 100), (9, 100)]
    low, high = bunching_interval_pct(days)
    assert 0.0 <= low <= 10.0 <= high <= 100.0
    # Every gap bunched: the binomial variance is 0, so deff is 1 and the top is capped at 100.
    low, high = bunching_interval_pct([(100, 100)] * 5)
    assert 0.0 < low < 100.0 and high == 100.0


def test_bunching_interval_needs_five_judged_days_and_every_day_counted():
    assert bunching_interval_pct([(1, 100)] * 4) is None
    # A day that judged no gaps is not a cluster.
    assert bunching_interval_pct([(1, 100)] * 4 + [(0, 0)]) is None
    # A day built without counts leaves the rate, and so the interval, unknown.
    assert bunching_interval_pct([(1, 100)] * 4 + [(None, None)]) is None
    assert bunching_interval_pct([]) is None
