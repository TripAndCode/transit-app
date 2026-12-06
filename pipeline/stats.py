"""Pure statistical helpers with no DB/I/O dependency.

The binomial helpers answer how certain a single proportion is (an on-time
or late-5-minute rate). Kept separate from ``api.triage``'s
``LOW_CONFIDENCE_SAMPLES`` (a flat sample-count floor): a proportion's actual
sampling uncertainty depends on *both* the sample count and how close the
proportion sits to 50% (variance peaks at p=0.5 and shrinks toward 0%/100%
for the same n), so two percentages can clear the same raw sample-count floor
and still carry very different confidence.

:func:`ratio_mean_interval` gives a mean pooled from clusters (a delay mean
from each service day's count and sum) its interval, with the clusters as the
sampling units; :func:`combined_interval` combines independent estimates'
intervals into one for their sum or difference.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from decimal import Decimal

# Standard normal critical value for a 95% two-sided interval.
_Z95 = 1.959964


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
    phat = successes / n
    z2 = z * z
    denom = 1 + z2 / n
    center = phat + z2 / (2 * n)
    margin = z * math.sqrt((phat * (1 - phat) + z2 / (4 * n)) / n)
    low = (center - margin) / denom
    high = (center + margin) / denom
    return (max(0.0, low), min(1.0, high))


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


def ratio_mean_interval(
    clusters: Sequence[tuple[int, float]], *, min_clusters: int, z: float = _Z95
) -> tuple[float, float] | None:
    """The 95% interval of a mean pooled from *clusters*, each a count of
    observations and the sum of their values, with the clusters as the
    sampling units: ``mean ± z · se``, where se is the linearized standard
    error of the ratio estimator Σsum / Σcount,
    ``se² = k / (k - 1) · Σ (sum_i - mean · count_i)² / (Σ count_i)²``.

    Observations within one cluster move together (a service day's delays
    share its traffic and weather), so counting them as independent would
    claim an interval far too narrow; the clusters are the independent draws.
    The normal approximation needs enough of them, so fewer than
    *min_clusters* clusters with an observation give None, as does no
    observation at all."""
    kept = [(n, s) for n, s in clusters if n > 0]
    k = len(kept)
    if k < max(min_clusters, 2):
        return None
    total = sum(n for n, _s in kept)
    mean = sum(s for _n, s in kept) / total
    variance = k / (k - 1) * sum((s - mean * n) ** 2 for n, s in kept) / total**2
    margin = z * math.sqrt(variance)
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
