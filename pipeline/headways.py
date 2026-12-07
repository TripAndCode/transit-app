"""Headway reconstruction, high-frequency route classification, and headway
QUALITY metrics (Excess Waiting Time, coefficient of variation, long-gap rate,
bunching).

A route's "headway" is the time gap between two consecutive vehicles serving
the same stop on the same route. This module has three independent pieces:

- Reconstructing ACTUAL headways from GTFS-RT observations, keyed by the
  physical stop (`updates.stop_id`, not `stop_sequence` -- a looping or
  branching route can visit the same physical stop at more than one
  `stop_sequence`, and grouping by `stop_sequence` instead would treat those
  as different stops and miss the true gap between vehicles that actually
  call at the same platform). `pipeline.analyze`'s `agg_route_headway_daily`
  builder materializes this for any ingest strategy that CAN populate
  `stop_id` (today: `static_join`; `aomori_regex` always leaves it NULL),
  which is necessary but not sufficient trust; `pipeline.reports.
  headway_quality` additionally gates on the per-agency confirmed-set check
  (`pipeline.strategies.static_join.rt_field_coverage_gap`) before
  reading these rows -- see that module's docstring for why sharing the
  wire shape doesn't by itself confirm a given agency's feed populates
  `stop_id`.
- Deriving the SCHEDULED headways from the static GTFS `stop_times`,
  independent of any RT data, used to classify a route as "high-frequency".
  A day is classified by its own archived timetable, from every service it
  runs that day, leaving out each trip's last stop
  (`pipeline.scheduled_headways`); `agg_route_headway` classifies the loaded
  timetable by each route's dominant service (`dominant_service_ctes`).
- Quality metrics computed FROM a headway distribution (actual or
  scheduled) -- mean wait time, coefficient of variation, long-gap rate
  and bunching rate -- restricted to the days the second piece classifies a route
  high-frequency on (see `pipeline.reports.headway_quality`). Each has both
  a direct-from-samples form (for a single in-memory gap list, e.g. in a
  unit test) and a from-pooled-statistics form (for combining multiple
  days' worth of gaps already reduced to sufficient statistics in Postgres,
  without re-fetching every raw gap) -- see `mean_wait_sec`/
  `mean_wait_from_pooled` and `coefficient_of_variation`/
  `coefficient_of_variation_from_pooled`.

Neither of the first two depends on the other: the scheduled classification
can be computed the moment a static feed is loaded, while actual-headway
reconstruction needs live RT history to have accumulated. The quality
metrics depend on both: they compare an agency's actual headways against
its own scheduled ones, and only mean anything for a route already
classified high-frequency.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from itertools import pairwise
from statistics import median as _median
from typing import NamedTuple, Sequence

# A route qualifies as "high-frequency" when passengers can reasonably show
# up without consulting a timetable. The literature's usual cutoff for a
# "frequent network" spans roughly 10-12 minutes; this picks the loose
# (upper) end of that band so a route sitting anywhere in it still counts,
# rather than arbitrarily excluding one end. A gap this short or shorter is
# a frequent one.
HIGH_FREQUENCY_HEADWAY_SEC = 12 * 60

# Frequent gaps must cover at least this share of the route's scheduled gap
# time, pooled over its stops: a passenger arriving at a random moment of the
# route's day mostly meets one. A median gap alone would pass a route whose
# short gaps all sit in one rush, however long it waits the rest of the day.
HIGH_FREQUENCY_MIN_COVERAGE = 0.5

# An hour of a stop is frequent with this many distinct departures, the
# hourly count of a HIGH_FREQUENCY_HEADWAY_SEC headway. Hours are those of
# the service day, so 24 and later exist.
HIGH_FREQUENCY_MIN_DEPARTURES_PER_HOUR = 5

# The median over the route's stops of each one's longest run of consecutive
# frequent hours must last this long, so a burst of an hour or less in the
# morning does not make the route one people can use without a timetable.
HIGH_FREQUENCY_MIN_SPAN_HOURS = 3

# A gap this many times the scheduled headway counts as "long" -- a
# passenger waiting through one sees roughly double (or more) their
# expected wait, worth flagging distinctly from ordinary headway noise.
# Picks the middle of the commonly used 1.5x-2x band rather than either
# edge.
LONG_GAP_MULTIPLIER = 1.75

# A gap shorter than this share of the scheduled headway is bunched: the
# second vehicle arrives so close behind the first that it carries few of
# the passengers who gathered for it. Bus Turnaround's report cards count a
# bus arriving less than 25% of the scheduled headway after the one before.
BUNCHING_HEADWAY_FRACTION = 0.25


def dominant_service_ctes(agency: str) -> str:
    """CTEs naming each route's dominant service: the static service_id running
    the most of its trips, the lowest service_id on a tie.

    agg_route_headway classes the loaded timetable's routes by that service
    alone, and the headway report names its day type. *agency* is the query's
    own placeholder for the agency id. Defines route_map, trips_with_route,
    service_trip_counts and dominant_service, each keyed by route_code.
    """
    return f"""route_map AS (
                    SELECT route_id, regexp_replace(route_id, '.*\\((\\d+)\\)$', '\\1') AS route_code
                    FROM static_routes WHERE agency_id = {agency}
                ),
                trips_with_route AS (
                    SELECT t.trip_id, t.service_id, rm.route_code
                    FROM static_trips t
                    JOIN route_map rm ON rm.route_id = t.route_id
                    WHERE t.agency_id = {agency}
                ),
                service_trip_counts AS (
                    SELECT route_code, service_id, COUNT(DISTINCT trip_id) AS trip_count
                    FROM trips_with_route
                    GROUP BY route_code, service_id
                ),
                dominant_service AS (
                    SELECT DISTINCT ON (route_code) route_code, service_id
                    FROM service_trip_counts
                    ORDER BY route_code, trip_count DESC, service_id
                )"""


def reconstruct_headways(event_times_sec: Sequence[float]) -> list[float]:
    """Return the consecutive gaps between sorted *event_times_sec*.

    *event_times_sec* is one "actual" (or scheduled) event time in seconds,
    on any consistent origin, per vehicle visiting ONE physical stop on ONE
    route within one service day -- grouping to that granularity is the
    caller's responsibility; this function only sorts and diffs. Fewer than
    two events yields no headway (there is nothing to measure a gap
    between). A duplicate/degenerate timestamp produces a zero-second gap
    rather than being silently dropped -- callers that consider a zero gap
    non-informative (e.g. a data-quality duplicate) should filter it out
    themselves.
    """
    ordered = sorted(event_times_sec)
    return [b - a for a, b in pairwise(ordered)]


def headway_median_sec(event_times_sec: Sequence[float]) -> float | None:
    """Median of the consecutive gaps in *event_times_sec*.

    Returns ``None`` when fewer than two events are present -- there is
    nothing to compute a gap from, which must never be silently reported as
    a zero or otherwise fabricated headway.
    """
    gaps = reconstruct_headways(event_times_sec)
    if not gaps:
        return None
    return _median(gaps)


class FrequencyInputs(NamedTuple):
    """What the high-frequency test reads of a route's scheduled departures
    under one timetable (:func:`frequency_inputs`)."""

    # Gap time in gaps of HIGH_FREQUENCY_HEADWAY_SEC or less, and in every gap:
    # each stop's gaps between its distinct departures, pooled over the stops.
    covered_sec: int
    total_sec: int
    # The median over the route's stops of each one's longest_frequent_run.
    median_run_hours: float

    @property
    def coverage(self) -> float | None:
        """The share of gap time in frequent gaps; None where there is no gap."""
        return self.covered_sec / self.total_sec if self.total_sec else None


def longest_frequent_run(departures: Iterable[int]) -> int:
    """The longest run of consecutive service-day hours in each of which a
    stop has HIGH_FREQUENCY_MIN_DEPARTURES_PER_HOUR distinct *departures*
    (seconds on the service-day axis) or more; 0 when no hour has."""
    per_hour = Counter(sec // 3600 for sec in set(departures))
    frequent = sorted(hour for hour, count in per_hour.items() if count >= HIGH_FREQUENCY_MIN_DEPARTURES_PER_HOUR)
    longest = run = 0
    previous = None
    for hour in frequent:
        run = run + 1 if previous == hour - 1 else 1
        longest = max(longest, run)
        previous = hour
    return longest


def frequency_inputs(stop_departures: Iterable[Iterable[int]]) -> FrequencyInputs:
    """A route's :class:`FrequencyInputs` from each of its stops' scheduled
    departures, in seconds on the service-day axis (each trip's last stop
    already left out). Two trips leaving a stop at the same second are one
    departure, so no gap is zero. Every stop counts toward the median run,
    one whose hours are never frequent, or with a single departure, as 0."""
    covered = total = 0
    runs = []
    for departures in stop_departures:
        times = sorted(set(departures))
        for earlier, later in pairwise(times):
            gap = later - earlier
            total += gap
            if gap <= HIGH_FREQUENCY_HEADWAY_SEC:
                covered += gap
        runs.append(longest_frequent_run(times))
    return FrequencyInputs(covered, total, _median(runs) if runs else 0)


def is_high_frequency(frequency: FrequencyInputs | None) -> bool:
    """Whether a route is high-frequency under a timetable: its frequent gaps
    cover HIGH_FREQUENCY_MIN_COVERAGE of its gap time or more, and its stops'
    median run of frequent hours lasts HIGH_FREQUENCY_MIN_SPAN_HOURS or more.

    The one place the thresholds are applied; SQL only reads the departures.
    No departure (None) or no gap is never high-frequency: absence of a
    schedule is not evidence of frequent service.
    """
    return (
        frequency is not None
        and frequency.total_sec > 0
        and frequency.covered_sec >= HIGH_FREQUENCY_MIN_COVERAGE * frequency.total_sec
        and frequency.median_run_hours >= HIGH_FREQUENCY_MIN_SPAN_HOURS
    )


def with_frequency_class(rows: Iterable[Sequence]) -> list[tuple]:
    """*rows* whose last column, each stop's scheduled departures
    (agg_sql.route_headway_sql), is replaced by the route's high-frequency class."""
    return [(*row[:-1], is_high_frequency(frequency_inputs(row[-1] or ()))) for row in rows]


def mean_wait_from_moments(mean_headway_sec: float | None, mean_headway_sq_sec2: float | None) -> float | None:
    """Mean wait time for a passenger arriving uniformly at random, given the
    first and second moment (E[H], E[H^2]) of a headway distribution.

    This is the standard renewal-process formula E[H^2] / (2 * E[H]) --
    NOT headway/2. A passenger is more likely to land inside a long gap
    than a short one (length-biased sampling), so variability in the
    headways itself raises the expected wait even when the mean headway is
    unchanged; a perfectly regular headway (E[H^2] == E[H]^2) reduces this
    to the familiar headway/2.

    ``None`` when the mean headway is unknown or non-positive (division
    undefined/meaningless) or the second moment is unknown.
    """
    if not mean_headway_sec or mean_headway_sec <= 0 or mean_headway_sq_sec2 is None:
        return None
    return mean_headway_sq_sec2 / (2 * mean_headway_sec)


def mean_wait_sec(gaps: Sequence[float]) -> float | None:
    """Mean wait time computed directly from a sequence of headway *gaps*
    (see `mean_wait_from_moments`). ``None`` for an empty sequence."""
    if not gaps:
        return None
    n = len(gaps)
    return mean_wait_from_moments(sum(gaps) / n, sum(g * g for g in gaps) / n)


def mean_wait_from_pooled(n: int, sum_sec: float | None, sumsq_sec2: float | None) -> float | None:
    """Mean wait time from pooled sufficient statistics -- *n* headway
    samples, their sum, and their sum of squares. `sum`/`sumsq` are
    additive across any partition of the same gap population (e.g. summing
    each day's own (n, sum, sumsq) triple gives the same triple as
    computing directly over the days' concatenated gaps), so this is what a
    caller pooling multiple days of `agg_route_headway_daily` should use
    instead of re-deriving E[H]/E[H^2] from raw gaps it no longer has.
    ``None`` when there are no samples, or *sum_sec*/*sumsq_sec2* is
    ``None`` -- a row whose `actual_samples` predates the sufficient-
    statistics columns being added has a non-null sample count but null
    sums, and that must surface as an unresolved metric, not a crash.
    """
    if n <= 0 or sum_sec is None or sumsq_sec2 is None:
        return None
    return mean_wait_from_moments(sum_sec / n, sumsq_sec2 / n)


def mean_wait_from_sums(sum_sec: float | None, sumsq_sec2: float | None) -> float | None:
    """Mean wait time from a headway population's sum and sum of squares alone:
    E[H^2] / (2 * E[H]) with the count cancelled, so a scheduled side kept as
    sums pools across timetables by adding them. ``None`` when either is
    unknown or the sum is not positive."""
    if sum_sec is None or sumsq_sec2 is None or sum_sec <= 0:
        return None
    return sumsq_sec2 / (2 * sum_sec)


def excess_wait_time_sec(actual_gaps: Sequence[float], scheduled_gaps: Sequence[float]) -> float | None:
    """Excess Waiting Time: actual mean wait minus scheduled mean wait,
    both computed via `mean_wait_sec` from their respective reconstructed
    headway sequences (RT-observed vs. static-schedule-derived).

    ``None`` when either side has no resolvable mean wait (empty gaps).
    A perfectly on-schedule, perfectly regular actual service (same gaps as
    scheduled) yields exactly 0.0, not merely "close to zero".
    """
    actual = mean_wait_sec(actual_gaps)
    scheduled = mean_wait_sec(scheduled_gaps)
    if actual is None or scheduled is None:
        return None
    return actual - scheduled


def coefficient_of_variation(gaps: Sequence[float]) -> float | None:
    """Population coefficient of variation (stdev / mean) of *gaps* -- a
    scale-free measure of how bunched/irregular the headways are (0 for
    perfectly even spacing, larger as gaps vary more relative to their
    mean).

    ``None`` when there are fewer than two gaps (no spread to measure) or
    the mean is non-positive (division undefined).
    """
    if len(gaps) < 2:
        return None
    n = len(gaps)
    return coefficient_of_variation_from_pooled(n, sum(gaps), sum(g * g for g in gaps))


def coefficient_of_variation_from_pooled(n: int, sum_sec: float | None, sumsq_sec2: float | None) -> float | None:
    """`coefficient_of_variation`'s pooled-sufficient-statistics form (see
    `mean_wait_from_pooled` for the pooling rationale). ``None`` when there
    are fewer than two samples, *sum_sec*/*sumsq_sec2* is ``None`` (see
    `mean_wait_from_pooled`'s docstring for when that happens), or the mean
    is non-positive.
    """
    if n < 2 or sum_sec is None or sumsq_sec2 is None or sum_sec <= 0:
        return None
    mean = sum_sec / n
    # E[H^2] - E[H]^2 -- algebraically non-negative, but float rounding on
    # near-zero variance (the evenly-spaced case) can nudge this a hair
    # below zero, which would otherwise raise on the sqrt below.
    variance = max(sumsq_sec2 / n - mean * mean, 0.0)
    return variance**0.5 / mean


def count_long_gaps(
    gaps: Sequence[float], scheduled_headway_sec: float | None, multiplier: float = LONG_GAP_MULTIPLIER
) -> int:
    """Count of *gaps* exceeding *multiplier* times *scheduled_headway_sec*.

    0 when there is no scheduled headway to compare against -- absence of a
    schedule is not evidence of zero long gaps, but there is nothing here
    to call "long" relative to. A caller surfacing a long-gap RATE (see
    `long_gap_rate`) must gate on a resolvable *scheduled_headway_sec*
    itself rather than trust a bare 0 count from this function alone.
    """
    if not scheduled_headway_sec or scheduled_headway_sec <= 0:
        return 0
    threshold = multiplier * scheduled_headway_sec
    return sum(1 for g in gaps if g > threshold)


def count_bunched(gaps: Sequence[float], scheduled_headway_sec: float | None) -> int | None:
    """How many of *gaps* are strictly shorter than
    :data:`BUNCHING_HEADWAY_FRACTION` of *scheduled_headway_sec*.

    ``None`` when there is no scheduled headway to judge them against: an
    unjudged count is unknown, never zero bunching.
    """
    if not scheduled_headway_sec or scheduled_headway_sec <= 0:
        return None
    threshold = BUNCHING_HEADWAY_FRACTION * scheduled_headway_sec
    return sum(1 for g in gaps if g < threshold)


def pool_daily_gaps(ch_rows: Iterable[tuple]) -> dict[tuple[object, object], list[float]]:
    """Each (route, service date)'s positive gaps, pooled across the stops it calls at.

    *ch_rows* are ``(route_code, stop_id, svc_date, times, ...)`` with each
    stop's actual event times (any further columns are not read here); gaps
    are reconstructed per stop, so a route's gaps never span two stops.
    Pooling follows agg_route_headway's scheduled side: a
    consistently spaced route has a similar gap distribution at every stop it
    serves, so no one stop has to be picked as representative. A zero or
    negative gap (a duplicate or out-of-order observation) is left out rather
    than counted as a real zero headway.
    """
    pooled: dict[tuple[object, object], list[float]] = defaultdict(list)
    for route_code, _stop_id, svc_date, times, *_ in ch_rows:
        pooled[(route_code, svc_date)].extend(g for g in reconstruct_headways(times) if g > 0)
    return pooled


def dominant_contents(ch_rows: Iterable[tuple], content_of: Callable[[str], str]) -> dict[tuple[object, object], str]:
    """Each (route, service date)'s dominant timetable: the content most of its
    events, across the stops it calls at, were ingested against.

    *ch_rows* are ``(route_code, stop_id, svc_date, times, (stems, events))``:
    each group's version names with how many of its events carry each. Each
    name is mapped through *content_of* before its events are counted. A tie
    goes to the lowest content, so a rebuild of the same rows picks the same one.
    """
    counts: dict[tuple[object, object], Counter[str]] = defaultdict(Counter)
    for route_code, _stop_id, svc_date, _times, (stems, events) in ch_rows:
        tally = counts[(route_code, svc_date)]
        for stem, n in zip(stems, events, strict=True):
            tally[content_of(stem)] += n
    return {key: min(tally, key=lambda content: (-tally[content], content)) for key, tally in counts.items()}


class ScheduledHeadways(NamedTuple):
    """A route's scheduled headways under one timetable: their median, sum and
    sum of squares, and what its high-frequency test reads. Each is None where
    the timetable gives the route no gap; pipeline.static_headways reads the
    sums as None for a timetable kept before they were, and keeps its class,
    not its frequency inputs."""

    median_sec: float | None
    sum_sec: float | None
    sumsq_sec2: float | None
    frequency: FrequencyInputs | None = None


def daily_headway_rows(
    agency_id: int,
    pooled: dict[tuple[object, object], list[float]],
    schedules: Mapping[tuple[object, object], ScheduledHeadways | None],
) -> list[tuple]:
    """agg_route_headway_daily rows: per (route, date), the actual median, count,
    sum and sum of squares, the long gaps, then the date's own scheduled median,
    high-frequency test, sum and sum of squares (*schedules*,
    pipeline.scheduled_headways), then the gaps bunched against that median and
    how many gaps were judged for bunching. A route the schedule gives no median
    counts no long gaps and is not high-frequency. A date not judged (None, or
    absent) has its long gaps, its four scheduled figures and its two bunching
    counts None: no other timetable's median stands in."""
    rows = []
    for (route_code, svc_date), gaps in pooled.items():
        if not gaps:
            continue
        schedule = schedules.get((route_code, svc_date))
        bunched = count_bunched(gaps, None if schedule is None else schedule.median_sec)
        rows.append(
            (
                agency_id,
                route_code,
                svc_date,
                _median(gaps),
                len(gaps),
                sum(gaps),
                sum(g * g for g in gaps),
                None if schedule is None else count_long_gaps(gaps, schedule.median_sec),
                *(
                    (None, None, None, None)
                    if schedule is None
                    else (
                        schedule.median_sec,
                        is_high_frequency(schedule.frequency),
                        schedule.sum_sec,
                        schedule.sumsq_sec2,
                    )
                ),
                bunched,
                None if bunched is None else len(gaps),
            )
        )
    return rows


def long_gap_rate(
    gaps: Sequence[float], scheduled_headway_sec: float | None, multiplier: float = LONG_GAP_MULTIPLIER
) -> float | None:
    """Fraction of *gaps* exceeding *multiplier* times *scheduled_headway_sec*.

    ``None`` when there are no gaps to rate, or no scheduled headway to
    compare against (an unclassified route has nothing to call "long"
    relative to).
    """
    if not gaps or not scheduled_headway_sec or scheduled_headway_sec <= 0:
        return None
    return count_long_gaps(gaps, scheduled_headway_sec, multiplier) / len(gaps)
