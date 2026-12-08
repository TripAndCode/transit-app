"""Pure statistical helpers with no DB/I/O dependency.

The binomial helpers answer how certain a single proportion is (an on-time
or late-5-minute rate). Kept separate from ``api.triage``'s
``LOW_CONFIDENCE_SAMPLES`` (a flat sample-count floor): a proportion's actual
sampling uncertainty depends on *both* the sample count and how close the
proportion sits to 50% (variance peaks at p=0.5 and shrinks toward 0%/100%
for the same n), so two percentages can clear the same raw sample-count floor
and still carry very different confidence.

It also holds the day-clustered intervals for a route's excess waiting time
and bunching rate: a delete-one-day jackknife read at the Student t quantile,
with a design effect carrying the days' spread into a Wilson interval.

:func:`ratio_mean_interval` gives a mean pooled from clusters (a delay mean
from each service day's count and sum) its interval, with the clusters as the
sampling units; :func:`combined_interval` combines independent estimates'
intervals into one for their sum or difference.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from decimal import Decimal

from pipeline.headways import mean_wait_from_pooled, mean_wait_from_sums

# Standard normal critical value for a 95% two-sided interval.
_Z95 = 1.959964

# Fewer pooled days than this give a day-clustered interval nothing to rest on:
# the day-to-day spread of a figure read from under five days cannot bound it.
MIN_INTERVAL_DAYS = 5

# Two-sided 95% Student t quantile by degrees of freedom, 1 through 30.
_T95 = (
    12.7062, 4.3027, 3.1824, 2.7764, 2.5706, 2.4469, 2.3646, 2.3060, 2.2622, 2.2281,
    2.2010, 2.1788, 2.1604, 2.1448, 2.1314, 2.1199, 2.1098, 2.1009, 2.0930, 2.0860,
    2.0796, 2.0739, 2.0687, 2.0639, 2.0595, 2.0555, 2.0518, 2.0484, 2.0452, 2.0423,
)  # fmt: skip


def t_quantile_95(df: int) -> float:
    """The two-sided 95% Student t quantile for *df* degrees of freedom.

    A table through 30, then the Cornish-Fisher expansion of the normal
    quantile in 1/df, which is within rounding of the table's last rows.
    """
    if df < 1:
        raise ValueError(f"df ({df}) must be at least 1")
    if df <= len(_T95):
        return _T95[df - 1]
    z = _Z95
    return z + (z**3 + z) / (4 * df) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * df**2)


def wilson_interval(successes: int, n: int, z: float = _Z95) -> tuple[float, float]:
    """Wilson score confidence interval for a binomial proportion.

    Returns ``(low, high)`` in ``[0, 1]``. This is the standard correction
    for a normal-approximation interval, which misbehaves (can exceed
    [0, 1], or collapse to zero width) for small n or a proportion near 0/1.
    ``n <= 0`` returns the maximally uninformative ``(0.0, 1.0)`` rather
    than dividing by zero.
    """
    if n <= 0:
        return (0.0, 1.0)
    if successes < 0 or successes > n:
        raise ValueError(f"successes ({successes}) must be within [0, n={n}]")
    return wilson_interval_of_size(successes / n, n, z)


def wilson_interval_of_size(phat: float, n: float, z: float = _Z95) -> tuple[float, float]:
    """The Wilson score interval of proportion *phat* at a real-valued
    effective sample size *n* (``n <= 0`` gives ``(0.0, 1.0)``)."""
    if n <= 0:
        return (0.0, 1.0)
    z2 = z * z
    denom = 1 + z2 / n
    center = phat + z2 / (2 * n)
    margin = z * math.sqrt((phat * (1 - phat) + z2 / (4 * n)) / n)
    low = (center - margin) / denom
    high = (center + margin) / denom
    return (max(0.0, low), min(1.0, high))


def jackknife_variance(leave_one_out: Sequence[float]) -> float:
    """Delete-one jackknife variance of an estimate from its *k* leave-one-out
    values: ``(k-1)/k * sum((theta_i - mean)^2)``."""
    k = len(leave_one_out)
    mean = sum(leave_one_out) / k
    return (k - 1) / k * sum((v - mean) ** 2 for v in leave_one_out)


def outward_tenths(low: float, high: float) -> tuple[float, float]:
    """The bounds rounded outward to one decimal; the inner round drops float
    noise, so an exact tenth stays put."""
    return (math.floor(round(low * 10, 9)) / 10, math.ceil(round(high * 10, 9)) / 10)


def sum_present(values: Sequence[float | None]) -> float | None:
    """SQL SUM's NULL handling: the sum of the non-NULL values, NULL when there are none."""
    present = [v for v in values if v is not None]
    return sum(present) if present else None


def _ewt_sec(
    n: int,
    actual_sum: float | None,
    actual_sumsq: float | None,
    sched_sum: float | None,
    sched_sumsq: float | None,
) -> float | None:
    actual = mean_wait_from_pooled(n, actual_sum, actual_sumsq)
    scheduled = mean_wait_from_sums(sched_sum, sched_sumsq)
    return None if actual is None or scheduled is None else actual - scheduled


def _without(total: float | None, present: int, value: float | None) -> float | None:
    """*total* of *present* non-null values less one day's *value*; None when
    that day held the only one."""
    if value is None:
        return total
    return None if present == 1 else (total or 0.0) - value


def ewt_sec_of_days(days: Sequence[Mapping]) -> float | None:
    """A route's excess waiting time in seconds over its pooled *days* (rows of
    ``agg_route_headway_daily``): the pooled actual mean wait less the pooled
    scheduled one, None when either is unknown. A scheduled sum missing from
    any day leaves it None, as no total is the sum of the days that have one."""
    sched = [d["scheduled_headway_sum_sec"] for d in days]
    sched_sq = [d["scheduled_headway_sumsq_sec2"] for d in days]
    if any(v is None for v in sched) or any(v is None for v in sched_sq):
        return None
    return _ewt_sec(
        sum(d["actual_samples"] for d in days),
        sum_present([d["actual_headway_sum_sec"] for d in days]),
        sum_present([d["actual_headway_sumsq_sec2"] for d in days]),
        sum(sched),
        sum(sched_sq),
    )


def ewt_interval_min(days: Sequence[Mapping]) -> tuple[float, float] | None:
    """The 95% interval of a route's excess waiting time, in minutes, rounded
    outward to a tenth, with the pooled *days* as the resampling unit.

    A delete-one-day jackknife of :func:`ewt_sec_of_days`, read at the
    Student t quantile on ``k - 1`` degrees of freedom. Days are the
    independent draws: one late bus delays the next within a day, so counting
    gaps would overstate precision. The leave-one-out sums come from the
    totals less one day. None under :data:`MIN_INTERVAL_DAYS` days, or when
    the figure or any leave-one-out figure is unknown. Excess wait may be
    negative and is not clamped.
    """
    k = len(days)
    theta = ewt_sec_of_days(days)
    if k < MIN_INTERVAL_DAYS or theta is None:
        return None
    n_all = sum(d["actual_samples"] for d in days)
    s_vals = [d["actual_headway_sum_sec"] for d in days]
    q_vals = [d["actual_headway_sumsq_sec2"] for d in days]
    s_total, s_present = sum_present(s_vals), sum(v is not None for v in s_vals)
    q_total, q_present = sum_present(q_vals), sum(v is not None for v in q_vals)
    sched_s = sum(d["scheduled_headway_sum_sec"] for d in days)
    sched_q = sum(d["scheduled_headway_sumsq_sec2"] for d in days)
    loo: list[float] = []
    for d in days:
        s_rest = _without(s_total, s_present, d["actual_headway_sum_sec"])
        q_rest = _without(q_total, q_present, d["actual_headway_sumsq_sec2"])
        value = _ewt_sec(
            n_all - d["actual_samples"],
            s_rest,
            q_rest,
            sched_s - d["scheduled_headway_sum_sec"],
            sched_q - d["scheduled_headway_sumsq_sec2"],
        )
        if value is None:
            return None
        loo.append(value)
    half = t_quantile_95(k - 1) * math.sqrt(jackknife_variance(loo))
    low, high = outward_tenths((theta - half) / 60, (theta + half) / 60)
    return (low, high)


def bunching_interval_pct(days: Sequence[tuple[int | None, int | None]]) -> tuple[float, float] | None:
    """The 95% interval of a route's bunching rate, in percent, rounded
    outward to a tenth, from its pooled days' ``(bunched, judged)`` counts.

    The days with gaps judged are the resampling unit. A delete-one-day
    jackknife gives the rate's variance with gaps clustered by day; its ratio
    to the binomial variance ``p(1-p)/J`` is the design effect. The interval
    is a Wilson interval at the effective size ``J / deff``, read at the t
    quantile on ``k - 1`` degrees of freedom, so its bounds stay in [0, 100].
    The design effect is held at 1 or more, so the interval is never narrower
    than the gap-count Wilson interval. None when any day lacks counts, the
    rate is undefined, under :data:`MIN_INTERVAL_DAYS` days judged, or a day
    holds all the gaps judged.
    """
    if any(b is None or j is None for b, j in days):
        return None
    clusters: list[tuple[int, int]] = [(b, j) for b, j in days if b is not None and j is not None and j > 0]
    k = len(clusters)
    bunched = sum(b for b, _ in clusters)
    judged = sum(j for _, j in clusters)
    if k < MIN_INTERVAL_DAYS or judged <= 0 or any(judged - j == 0 for _, j in clusters):
        return None
    p = bunched / judged
    var_cluster = jackknife_variance([(bunched - b) / (judged - j) for b, j in clusters])
    var_binom = p * (1 - p) / judged
    deff = 1.0 if var_binom == 0 else max(1.0, var_cluster / var_binom)
    low, high = wilson_interval_of_size(p, judged / deff, t_quantile_95(k - 1))
    return outward_tenths(low * 100, high * 100)


def pct_is_uncertain(successes: int, n: int, max_half_width_pp: float = 5.0) -> bool:
    """True when a percentage's 95% Wilson interval half-width exceeds the cutoff.

    ``max_half_width_pp`` is in percentage points (default +/-5pp). The
    half-width peaks at a 50% rate and shrinks toward 0% and 100%, so the
    same sample can be certain enough for a rate near either end and too
    thin for one near the middle. ``n <= 0`` is always uncertain (no data
    to estimate from).
    """
    if n <= 0:
        return True
    return _half_width_pp(successes, n) > max_half_width_pp


def _half_width_pp(successes: int, n: int) -> float:
    """Half the 95% Wilson interval's width, in percentage points."""
    low, high = wilson_interval(successes, n, _Z95)
    return (high - low) * 100 / 2


def annotate_on_time_pct_confidence(rows: list[tuple]) -> list[tuple]:
    """Append a ``low_confidence`` bool to each on-time-style row.

    Expects the ``(route_code, service, pct, avg_min, samples)`` row
    shape shared by ``pipeline.reports.rankings.compute_on_time`` and its
    live fallback (``pct`` a percentage 0..100, ``samples`` the route's
    observation count). Returns a NEW list of 6-tuples; the input rows and
    ``compute_on_time``'s own contract are untouched, so callers that read
    its raw rows are unaffected -- this is a display-layer annotation only.

    ``successes`` is back-derived from the already-rounded percentage
    (``round(pct/100 * samples)``) rather than re-read from an exact count
    column. That slop is bounded by the displayed percentage's own rounding,
    finer than the 0.1-point precision ``on_time_pct_margin_pp`` shows, and
    the result is a display annotation, never a stored or pooled statistic
    (unlike this codebase's exact-sum pooling elsewhere, which matters
    because it compounds across many rows).
    """
    return [(*r, on_time_pct_low_confidence(r[2], r[4])) for r in rows]


def on_time_pct_low_confidence(pct: float | Decimal, samples: int) -> bool:
    """Whether an on-time percentage's 95% Wilson interval is too wide to
    trust it, with ``successes`` back-derived from the rounded percentage as
    :func:`annotate_on_time_pct_confidence` describes."""
    samples = int(samples)
    return pct_is_uncertain(_successes(float(pct), samples), samples)


def on_time_pct_margin_pp(pct: float | Decimal, samples: int) -> float:
    """The ± a reader should put on an on-time percentage: half its 95% Wilson
    interval's width, in percentage points, to one decimal.

    ``successes`` is back-derived from the rounded percentage exactly as
    :func:`annotate_on_time_pct_confidence` derives it, so the two agree on
    every row. The margin rounds up, never to nearest: a percentage that
    function flags for a half-width over its cutoff never shows a margin at
    or under that cutoff. ``samples <= 0`` has no interval, so its margin is
    the widest possible, 50 points.
    """
    samples = int(samples)
    if samples <= 0:
        return 50.0
    half_width = _half_width_pp(_successes(float(pct), samples), samples)
    # The inner round drops float noise, so an exact tenth is not pushed up.
    return math.ceil(round(half_width * 10, 9)) / 10


def _successes(pct: float, samples: int) -> int:
    """The on-time count behind a percentage rounded from it, clamped to the
    observations it came from."""
    return max(0, min(samples, round(pct / 100 * samples)))


def ratio_mean_interval(clusters: Sequence[tuple[int, float]], *, min_clusters: int) -> tuple[float, float] | None:
    """The 95% interval of a mean pooled from *clusters*, each a count of
    observations and the sum of their values, with the clusters as the
    sampling units: ``mean ± t · se`` at the 95% Student t quantile for
    k - 1 degrees of freedom over k clusters, where se is the linearized standard
    error of the ratio estimator Σsum / Σcount,
    ``se² = k / (k - 1) · Σ (sum_i - mean · count_i)² / (Σ count_i)²``.

    Observations within one cluster move together (a service day's delays
    share its traffic and weather), so counting them as independent would
    claim an interval far too narrow; the clusters are the independent draws.
    Fewer than *min_clusters* clusters with an observation give None, as does
    no observation at all."""
    kept = [(n, s) for n, s in clusters if n > 0]
    k = len(kept)
    if k < max(min_clusters, 2):
        return None
    total = sum(n for n, _s in kept)
    mean = sum(s for _n, s in kept) / total
    variance = k / (k - 1) * sum((s - mean * n) ** 2 for n, s in kept) / total**2
    margin = t_quantile_95(k - 1) * math.sqrt(variance)
    return (mean - margin, mean + margin)


def combined_interval(
    terms: Sequence[tuple[int, float, float, float]],
) -> tuple[float, float, float]:
    """A linear combination Σ cᵢ·xᵢ of independent estimates and its interval
    by the method of variance estimates recovery (MOVER; Zou & Donner 2008),
    from each estimate's own interval. Each term is ``(c, x, low, high)``
    with c ±1. Returns ``(estimate, low, high)``.

    The lower bound takes, for each term, the side of its interval that moves
    the combination down: ``x - low`` for c = +1, ``high - x`` for c = -1,
    and the upper bound the other side. It keeps each interval's own
    asymmetry, so Wilson intervals near 0% or 100% combine without the
    normal approximation they avoid."""
    estimate = sum(c * x for c, x, _low, _high in terms)
    down = math.sqrt(sum(((x - low) if c > 0 else (high - x)) ** 2 for c, x, low, high in terms))
    up = math.sqrt(sum(((high - x) if c > 0 else (x - low)) ** 2 for c, x, low, high in terms))
    return (estimate, estimate - down, estimate + up)
