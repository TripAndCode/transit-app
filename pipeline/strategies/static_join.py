"""Hiroshima-style RT ingest strategy.

The trip_id in these feeds is an opaque UUID; route_code, service_type, and
scheduled_time are derived by JOINing to static_trips and static_stop_times
on (agency_id, trip_id, stop_sequence).

Rows where the JOIN misses get NULLs in service_type / scheduled_time.
route_code is the RT trip.route_id, which GTFS-RT makes optional, or else the
trip's static_trips.route_id; it is NULL only when neither names one.

An agency's RT-sourced optional fields (``RT_COVERAGE_FIELDS``: stop_id,
arr_delay, schedule_relationship_trip, schedule_relationship_stop) are
trusted only once that agency's OWN live feed has been probed and found to
populate them, as recorded in the ``rt_field_coverage_probes`` registry.
``ingest_strategy == 'static_join'`` alone means a feed's wire shape
matches an already-verified agency's; it does NOT mean the feed populates
these optional fields the same way (see ``field_coverage``'s docstring).
Every reader that trusts these fields calls ``rt_field_coverage_gap`` below
(the full gate), ``rt_field_coverage_confirmed_agencies`` to gate a list of
agencies at once, or ``rt_field_gap`` when it reads one of the fields alone,
rather than re-deriving the check inline, so a newly added reader can't
silently skip half the gate.

Verifying a feed is an operational act, not a code change: run
``scripts/probe_rt_field_coverage.py --url <realtime_url> --agency-id <id>
--record`` against that agency's own live feed during active service hours.
An empty/overnight capture (no stop_time_updates at all) confirms nothing
and is refused rather than recorded, and a recorded verdict carries an
expiry so trust in a feed that later changes shape lapses on its own.
``pipeline.rt_coverage_reprobe`` checks the registry daily, in service
hours, and re-probes an agency whose verdict is missing, refuted or near
its expiry.
"""

import logging
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Literal, NamedTuple, get_args
from zoneinfo import ZoneInfo

from pipeline.clickhouse import TRIP_CANCELED, TRIP_LEVEL_STOP_SEQUENCE
from pipeline.service_day import filed_date_of, service_day_moment_utc, service_day_offset
from pipeline.strategies._pb import _dec, _fields, _int32, _uint16, decode_feed_timestamp
from pipeline.strategies._time import Status, parse_departure_time

_log = logging.getLogger(__name__)

# See REQUIRES_STATIC_TIMETABLE in pipeline.strategies.
REQUIRES_STATIC_TIMETABLE = True

# A loaded timetable can still be the wrong one (stale, or keyed differently
# from the realtime feed), which the ingest guard cannot see. More than half
# of a poll missing it is that sign; a smaller poll is too often a trip or two
# the timetable rightly lacks (an added or late-night trip) to count.
_MISS_WARN_FRACTION = 0.5
_MISS_WARN_MIN_ROWS = 20

# A stop time of a trip: its stop_sequence, stop_id and raw departure_time.
_StopTime = tuple[int, str | None, str | None]


class _Trip(NamedTuple):
    """One static_trips row and its stop times, keyed by stop_sequence."""

    route_id: str | None
    service_id: str | None
    static_version_id: str | None
    stops: dict[int, tuple[str | None, str | None]]

    def stop_times(self) -> list[_StopTime]:
        """The trip's stop times in stop_sequence order, without any a stored row cannot carry."""
        return [(seq, sid, dep) for seq, (sid, dep) in sorted(self.stops.items()) if _uint16(seq) is not None]


class TimetableCache:
    """The loaded timetable of one agency, read one trip at a time and kept.

    Consecutive polls of one feed name mostly the same trips, so an archive
    run that keeps what it read makes one lookup per trip rather than several
    per file: pipeline.ingest builds one per run and passes it to every
    ``parse_feed`` call of that run (see pipeline.strategies). A trip the
    timetable lacks is kept too, as a miss, so a trip the feed keeps naming is
    not looked up again on every poll.

    A timetable reload (pipeline.static_loader.load_static) does not wait for
    an ingest in progress, and its static_version_id need not change: a
    source's zip is named by the day it was fetched. What a reload changes is
    the rows themselves: in one transaction it deletes and inserts every row
    of each static table its zip carries, and a zip may carry stop_times.txt
    without trips.txt. So the cache keeps one trip it read and one of that
    trip's stop rows as sentinels, each with its row's transaction id
    (``xmin``), and before answering from what it kept it looks both up again
    by primary key; either row gone or rewritten drops everything kept. A
    reload that commits while a file's lookup is under way can leave that one
    file joined partly to each timetable; the next file's check drops it.
    """

    def __init__(self, agency_id: int) -> None:
        self.agency_id = agency_id
        self._trips: dict[str, _Trip | None] = {}
        # (trip_id, its static_trips xmin, a stop_sequence of it, that stop row's xmin)
        self._sentinel: tuple[str, str, int, str] | None = None

    def trips(self, cur, trip_ids: Iterable[str]) -> dict[str, _Trip]:
        """The timetable's entry for each of *trip_ids* it has; a trip it lacks is absent."""
        wanted = set(trip_ids)
        if self._trips and wanted and not self._unchanged(cur):
            self._trips.clear()
            self._sentinel = None
        missing = [t for t in wanted if t not in self._trips]
        if missing:
            self._read(cur, missing)
        return {t: trip for t in wanted if (trip := self._trips[t]) is not None}

    def _unchanged(self, cur) -> bool:
        if self._sentinel is None:
            # No kept trip has a stop row, and nothing tells whether a reload
            # has since loaded stops or trips for what was kept.
            return False
        trip_id, trip_xmin, stop_seq, stop_xmin = self._sentinel
        cur.execute(
            "SELECT (SELECT xmin::text FROM static_trips WHERE agency_id = %s AND trip_id = %s), "
            "(SELECT xmin::text FROM static_stop_times "
            "  WHERE agency_id = %s AND trip_id = %s AND stop_sequence = %s)",
            (self.agency_id, trip_id, self.agency_id, trip_id, stop_seq),
        )
        return cur.fetchone() == (trip_xmin, stop_xmin)

    def _read(self, cur, trip_ids: list[str]) -> None:
        # Each trip is read once per run, a miss included, so the reads add up
        # to the trips the run names. For a long list the planner may pass once
        # over the agency's stop times instead of probing per trip; that too is
        # paid once per run, not per file.
        cur.execute(
            "SELECT t.trip_id, t.xmin::text, t.route_id, t.service_id, t.static_version_id, "
            "st.stop_sequence, st.stop_id, st.departure_time, st.xmin::text "
            "FROM static_trips t LEFT JOIN static_stop_times st "
            "  ON st.agency_id = t.agency_id AND st.trip_id = t.trip_id "
            "WHERE t.agency_id = %s AND t.trip_id = ANY(%s)",
            (self.agency_id, trip_ids),
        )
        read: dict[str, _Trip] = {}
        for tid, xmin, route, svc, ver, stop_seq, stop_id, departure, stop_xmin in cur.fetchall():
            trip = read.get(tid)
            if trip is None:
                trip = read[tid] = _Trip(route, svc, ver, {})
            if stop_seq is not None:
                trip.stops[stop_seq] = (stop_id, departure)
                if self._sentinel is None:
                    self._sentinel = (tid, xmin, stop_seq, stop_xmin)
        for tid in trip_ids:
            self._trips[tid] = read.get(tid)


class StopTimeUpdate(NamedTuple):
    """One decoded StopTimeUpdate; see :func:`decode_trip_updates`."""

    stop_sequence: int | None
    dep_delay: int | None
    stop_id: str | None
    arr_delay: int | None
    schedule_relationship: int | None


class TripUpdate(NamedTuple):
    """One decoded TripUpdate naming a trip; see :func:`decode_trip_updates`."""

    trip_id: str
    route_id: str | None
    schedule_relationship: int | None
    stop_time_updates: list[StopTimeUpdate]


# Ingest strategies that CAN ever populate stop_id/arr_delay/
# schedule_relationship_*/feed_timestamp -- necessary but not sufficient
# trust; the per-agency probe registry below is the other half of the gate.
# Shared (via this module, and via rt_field_coverage_confirmed_agencies below) by
# every reader that needs this check so they can't drift apart if a second
# ingest strategy is ever confirmed.
RT_INGEST_STRATEGIES = frozenset({"static_join"})

# The strategies whose rows carry the static_version_id of the timetable
# loaded when each poll arrived; analyze refiles a row under the one in force
# on its service date (pipeline.timetable_in_force). aomori_regex writes none,
# so its rows join whatever timetable is loaded.
VERSION_STAMPING_STRATEGIES = frozenset({"static_join"})

# The RT-optional per-stop_time_update fields whose population is verified
# per agency. An agency counts as confirmed only with a live, affirmative
# verdict for EVERY one of them: the readers behind this gate (service
# delivered, dwell/running time, schedule-realism padding, headway quality)
# collectively need all four, and a partial verdict means the feed was never
# fully vetted, not that the unrecorded fields are fine.
RtCoverageField = Literal["stop_id", "arr_delay", "schedule_relationship_trip", "schedule_relationship_stop"]
RT_COVERAGE_FIELDS: tuple[RtCoverageField, ...] = get_args(RtCoverageField)

# How long a recorded probe verdict is trusted before it must be re-run. A
# feed's field population is a property of a vendor deployment that can
# change without notice, so a verdict decays instead of standing forever.
# `pipeline.rt_coverage_reprobe` renews a verdict ahead of this, so the
# horizon bounds how long a verdict stands once that renewal stops running.
DEFAULT_PROBE_TTL_DAYS = 180

# Coverage fractions separating "this feed populates the field" from "this
# feed happened to emit it once". arr_delay is sparse by construction (only
# a StopTimeUpdate carrying an `arrival` submessage has one), so it is
# confirmed by a strictly-inside band rather than a floor like the others.
_NEAR_UNIVERSAL_MIN = 0.99
_ARR_DELAY_SPARSE_RANGE = (0.0, 0.5)  # exclusive lower, exclusive upper

# An agency is confirmed when its ingest strategy CAN send these fields and
# the registry holds a live (unexpired), affirmative verdict for every field
# in RT_COVERAGE_FIELDS. An expired or absent row reads exactly like a
# refuted one here: "never verified" and "verified absent" are both "don't
# trust this field", and only a fresh probe distinguishes them.
_CONFIRMED_AGENCIES_SQL = """
    SELECT p.agency_id
    FROM rt_field_coverage_probes p
    JOIN agencies a ON a.agency_id = p.agency_id
    WHERE a.ingest_strategy = ANY($1::text[])
      AND p.agency_id = ANY($2::int[])
      AND p.field_name = ANY($3::text[])
      AND p.confirmed
      AND (p.expires_at IS NULL OR p.expires_at > now())
    GROUP BY p.agency_id
    HAVING count(DISTINCT p.field_name) = $4::int
"""

# A verdict describes the feed that was probed, not the agency row that
# happened to point at it, so repointing agencies.feed_url has to drop it.
_INVALIDATE_PROBES_SQL = "DELETE FROM rt_field_coverage_probes WHERE agency_id = $1"

_RECORD_PROBE_SQL = """
    INSERT INTO rt_field_coverage_probes
        (agency_id, field_name, confirmed, coverage, sample_size,
         source_feed, probed_at, expires_at)
    VALUES ($1, $2, $3, $4, $5, $6, now(), now() + ($7::int * INTERVAL '1 day'))
    ON CONFLICT (agency_id, field_name) DO UPDATE SET
        confirmed   = EXCLUDED.confirmed,
        coverage    = EXCLUDED.coverage,
        sample_size = EXCLUDED.sample_size,
        source_feed = EXCLUDED.source_feed,
        probed_at   = EXCLUDED.probed_at,
        expires_at  = EXCLUDED.expires_at
"""


async def rt_field_coverage_confirmed_agencies(conn, agency_ids) -> set[int]:
    """The subset of *agency_ids* holding a live, complete RT field-coverage
    verdict, resolved in one round trip.

    Used by a reader that gates a whole list of agencies at once; a reader of
    one agency gates on ``rt_field_coverage_gap``, which reaches the same
    verdict.
    """
    ids = list(agency_ids)
    if not ids:
        return set()
    rows = await conn.fetch(
        _CONFIRMED_AGENCIES_SQL,
        list(RT_INGEST_STRATEGIES),
        ids,
        list(RT_COVERAGE_FIELDS),
        len(RT_COVERAGE_FIELDS),
    )
    return {r["agency_id"] for r in rows}


_JST = ZoneInfo("Asia/Tokyo")

#: Why an agency's RT-optional fields are untrusted, as a page states it:
#: its ingest strategy cannot carry them; a live probe found one missing; a
#: recorded verdict has lapsed or is incomplete, so it awaits a re-check; or
#: no probe has ever been recorded.
CoverageGapReason = Literal["feed_unsupported", "probe_refuted", "probe_expired", "never_probed"]


@dataclass(frozen=True)
class CoverageGap:
    """Why the coverage gate is closed, and the JST day of the latest probe
    behind that answer (None when no probe counts)."""

    reason: CoverageGapReason
    last_checked: date | None

    def payload(self) -> dict[str, Any]:
        """The two fields a report response carries to say why it is empty."""
        return {
            "unavailable_reason": self.reason,
            "last_checked": self.last_checked.isoformat() if self.last_checked else None,
        }


def coverage_gap(
    ingest_strategy: str | None,
    rows: Iterable[Mapping[str, Any]],
    now: datetime,
    fields: tuple[RtCoverageField, ...] = RT_COVERAGE_FIELDS,
) -> CoverageGap | None:
    """Why the gate is closed for an agency, or None when it is open.

    *rows* are the agency's ``rt_field_coverage_probes`` rows and *now* the
    database's clock, the one ``expires_at`` is judged by in the gate's SQL.
    None exactly when every one of *fields* holds a live, affirmative
    verdict; the gate's own rule names every ``RT_COVERAGE_FIELDS`` field,
    and a reader of one field alone may name only it. A live refutation is
    reported ahead of a lapsed field: re-checking the lapsed one cannot open
    the gate while the refutation stands.
    """
    if ingest_strategy not in RT_INGEST_STRATEGIES:
        return CoverageGap("feed_unsupported", None)
    by_field = {r["field_name"]: r for r in rows if r["field_name"] in fields}
    if not by_field:
        return CoverageGap("never_probed", None)
    last_checked = max(r["probed_at"] for r in by_field.values()).astimezone(_JST).date()

    def live(row: Mapping[str, Any]) -> bool:
        return row["expires_at"] is None or row["expires_at"] > now

    if any(live(r) and not r["confirmed"] for r in by_field.values()):
        return CoverageGap("probe_refuted", last_checked)
    if len(by_field) == len(fields) and all(live(r) and r["confirmed"] for r in by_field.values()):
        return None
    return CoverageGap("probe_expired", last_checked)


_COVERAGE_STATES_SQL = """
    SELECT a.agency_id, a.ingest_strategy, now() AS now,
           p.field_name, p.confirmed, p.probed_at, p.expires_at
    FROM agencies a
    LEFT JOIN rt_field_coverage_probes p ON p.agency_id = a.agency_id
    WHERE a.agency_id = ANY($1::int[])
"""


@dataclass(frozen=True)
class CoverageState:
    """What the coverage gate judges for one agency: its ingest strategy, its
    ``rt_field_coverage_probes`` rows, and the database's clock they are
    judged by."""

    ingest_strategy: str | None
    probes: list[Mapping[str, Any]]
    now: datetime

    def gap(self, fields: tuple[RtCoverageField, ...] = RT_COVERAGE_FIELDS) -> CoverageGap | None:
        return coverage_gap(self.ingest_strategy, self.probes, self.now, fields)


async def rt_field_coverage_states(conn, agency_ids: Iterable[int]) -> dict[int, CoverageState]:
    """The :class:`CoverageState` of each of *agency_ids*, in one round trip.
    An id with no agency row is left out."""
    ids = list(agency_ids)
    if not ids:
        return {}
    states: dict[int, CoverageState] = {}
    for r in await conn.fetch(_COVERAGE_STATES_SQL, ids):
        state = states.setdefault(r["agency_id"], CoverageState(r["ingest_strategy"], [], r["now"]))
        if r["field_name"] is not None:
            state.probes.append(r)
    return states


async def rt_field_coverage_gap(agency_id: int, conn) -> CoverageGap | None:
    """``coverage_gap`` for *agency_id*, read in one round trip.

    None exactly when *agency_id* is in ``rt_field_coverage_confirmed_agencies``,
    so a per-agency and a batch reader cannot disagree about whether to show
    the data, and a reader that is empty can say why.
    """
    state = (await rt_field_coverage_states(conn, [agency_id])).get(agency_id)
    if state is None:
        return coverage_gap(None, [], datetime.now().astimezone())
    return state.gap()


async def rt_field_gap(agency_id: int, conn, field: RtCoverageField) -> CoverageGap | None:
    """``coverage_gap`` for *agency_id* judged on *field* alone, for a reader
    that needs that one optional field and none of the others."""
    state = (await rt_field_coverage_states(conn, [agency_id])).get(agency_id)
    if state is None:
        return coverage_gap(None, [], datetime.now().astimezone(), (field,))
    return state.gap((field,))


def assess_field_coverage(cov: dict) -> dict[RtCoverageField, bool] | None:
    """Turn a ``field_coverage`` result into a per-field confirm/refute
    verdict keyed by ``RT_COVERAGE_FIELDS`` name.

    Returns ``None`` when there is nothing to assess: a poll with zero
    stop_time_updates neither confirms nor refutes anything about a feed's
    field-population habits, and must not be read as a refutation.

    stop_id and both schedule_relationship_* fields are near-universal on a
    feed that sends them at all, so each is confirmed by clearing
    ``_NEAR_UNIVERSAL_MIN``. arr_delay instead has to land strictly inside
    ``_ARR_DELAY_SPARSE_RANGE``: 0.0 means the feed never sends it, and a
    fraction near 1.0 means the field is not the sparse arrival estimate
    this codebase reads it as.

    Lives next to the decoder (rather than in the probe CLI) so the exact
    thresholds deciding what gets written to ``rt_field_coverage_probes``
    are defined once, alongside the gate that reads it.
    """
    if cov["stop_time_updates"] == 0:
        return None
    lo, hi = _ARR_DELAY_SPARSE_RANGE
    return {
        "stop_id": cov["stop_id_coverage"] >= _NEAR_UNIVERSAL_MIN,
        "arr_delay": lo < cov["arr_delay_coverage"] < hi,
        "schedule_relationship_trip": cov["schedule_relationship_trip_coverage"] >= _NEAR_UNIVERSAL_MIN,
        "schedule_relationship_stop": cov["schedule_relationship_stop_coverage"] >= _NEAR_UNIVERSAL_MIN,
    }


async def record_field_coverage_probe(
    conn,
    agency_id: int,
    cov: dict,
    source_feed: str,
    ttl_days: int | None = DEFAULT_PROBE_TTL_DAYS,
) -> dict[RtCoverageField, bool]:
    """Persist one probe run's per-field verdicts for *agency_id*, and
    return them.

    *cov* is a ``field_coverage`` result and *source_feed* records what was
    actually probed (the live feed URL, or the path of a capture taken from
    it). ``ttl_days=None`` records a non-expiring verdict, for a feed whose
    coverage is pinned by something more durable than one poll (e.g. a
    checked-in capture the test suite asserts against).

    Raises ``ValueError`` for a capture with no stop_time_updates: an empty
    poll is not evidence, and writing ``confirmed = false`` from one would
    turn "probed at the wrong time of day" into a durable refutation. All
    fields are written in one transaction, so no reader can observe a
    half-updated verdict for an agency.
    """
    verdicts = assess_field_coverage(cov)
    if verdicts is None:
        raise ValueError(
            f"agency {agency_id}: capture has no stop_time_updates -- "
            "an empty poll confirms nothing; re-probe during active service hours"
        )
    async with conn.transaction():
        await conn.executemany(
            _RECORD_PROBE_SQL,
            [
                (
                    agency_id,
                    field,
                    verdicts[field],
                    cov[f"{field}_coverage"],
                    cov["stop_time_updates"],
                    source_feed,
                    ttl_days,
                )
                for field in RT_COVERAGE_FIELDS
            ],
        )
    return verdicts


async def invalidate_field_coverage_probes(conn, agency_id: int) -> int:
    """Discard every recorded coverage verdict for *agency_id*, returning
    how many rows were dropped.

    Called by whatever repoints ``agencies.feed_url``: coverage is a
    property of one feed, so a verdict cannot follow the agency row onto a
    different feed nobody has probed -- least of all a non-expiring one.
    Deleting is the fail-closed choice, leaving the agency in exactly the
    state a freshly onboarded one starts in ("not available" until a probe
    re-earns trust) rather than a half-trusted one.
    """
    tag = await conn.execute(_INVALIDATE_PROBES_SQL, agency_id)
    return int(tag.rsplit(" ", 1)[-1])


def _load_native_decoder() -> Callable[[bytes], list | None] | None:
    """``transit_native.decode_trip_updates`` when the native module is
    installed and agrees with this code on the trip-level key, else None.

    The module is built from ``native/`` into the deploy image and is optional
    everywhere else, so a checkout without a Rust toolchain still ingests."""
    try:
        import transit_native
    except ImportError:
        return None
    if transit_native.TRIP_LEVEL_STOP_SEQUENCE != TRIP_LEVEL_STOP_SEQUENCE:
        _log.warning(
            "transit_native was built for another trip-level stop_sequence (%s, not %s); decoding in Python",
            transit_native.TRIP_LEVEL_STOP_SEQUENCE,
            TRIP_LEVEL_STOP_SEQUENCE,
        )
        return None
    return transit_native.decode_trip_updates


_native_decode = _load_native_decoder()

# Which reader decodes a well-formed feed in this process, for the ingest log.
RT_DECODER: Literal["native", "python"] = "python" if _native_decode is None else "native"


def decode_trip_updates(pb_bytes: bytes) -> Iterator[TripUpdate]:
    """Yield each TripUpdate of the feed that names a trip, decoded as
    ``_decode_rows`` describes. The one wire reading of a TripUpdates feed
    for this strategy, which offline tools share with ingest.

    The native decoder reads a well-formed feed and answers None for anything
    the Python reader would read leniently or raise on, which then decodes in
    Python; either way the result is the Python reader's."""
    trips = _native_decode(pb_bytes) if _native_decode is not None and type(pb_bytes) is bytes else None
    if trips is None:
        yield from _decode_trip_updates_py(pb_bytes)
        return
    for trip_id, route_id, sched_rel_trip, stops in trips:
        yield TripUpdate(trip_id, route_id, sched_rel_trip, [StopTimeUpdate._make(s) for s in stops])


def _decode_trip_updates_py(pb_bytes: bytes) -> Iterator[TripUpdate]:
    try:
        top = _fields(pb_bytes)
    except Exception:
        return
    for ent_bytes in top.get(2, []):
        ent = _fields(ent_bytes)
        if 3 not in ent:
            continue
        tu = _fields(ent[3][0])
        trip_id = rt_route_id = sched_rel_trip = None
        if 1 in tu:
            trip = _fields(tu[1][0])
            if 1 in trip:
                trip_id = _dec(trip[1][0])
            if 5 in trip:
                rt_route_id = _dec(trip[5][0])
            if 4 in trip:
                sched_rel_trip = trip[4][0]
        if not trip_id:
            continue
        updates = []
        for stu_bytes in tu.get(2, []):
            stu = _fields(stu_bytes)
            stop_seq = _uint16(stu.get(1, [None])[0])
            stop_id = _dec(stu[4][0]) if 4 in stu else None
            arr_delay = None
            if 2 in stu:
                arr = _fields(stu[2][0])
                arr_delay = _int32(arr.get(1, [None])[0])
            dep_delay = None
            if 3 in stu:
                dep = _fields(stu[3][0])
                dep_delay = _int32(dep.get(1, [None])[0])
            updates.append(StopTimeUpdate(stop_seq, dep_delay, stop_id, arr_delay, stu.get(5, [None])[0]))
        yield TripUpdate(trip_id, rt_route_id, sched_rel_trip, updates)


def _stop_rows(trip_updates):
    """``_decode_rows``' tuples of *trip_updates* (``decode_trip_updates``)."""
    for trip_id, rt_route_id, sched_rel_trip, updates in trip_updates:
        for stop_seq, dep_delay, stop_id, arr_delay, sched_rel_stop in updates:
            yield (trip_id, rt_route_id, stop_seq, dep_delay, stop_id, arr_delay, sched_rel_trip, sched_rel_stop)


def _decode_rows(pb_bytes: bytes):
    """Yield (trip_id, rt_route_id, stop_sequence, dep_delay, stop_id, arr_delay,
    schedule_relationship_trip, schedule_relationship_stop) per stop_time_update.

    stop_id (StopTimeUpdate field 4), arr_delay (StopTimeUpdate.arrival's delay,
    field 2 -> field 1), schedule_relationship_trip (TripDescriptor field 4),
    and schedule_relationship_stop (StopTimeUpdate field 5) are populated by
    Hiroshima-style feeds (this strategy's agencies); confirmed absent from
    Aomori's feed (see pipeline/strategies/aomori_regex.py), so no fallback
    decoding for it is needed here.

    stop_sequence is None when the update has none that fits its column (see
    ``_uint16``); ``field_coverage`` still counts such updates, and
    ``parse_feed`` drops them.
    """
    yield from _stop_rows(decode_trip_updates(pb_bytes))


def field_coverage(pb_bytes: bytes) -> dict:
    """Report what fraction of stop_time_updates in a feed populate each
    optional field, independent of any static-schedule JOIN or DB state.

    Decodes a raw GTFS-RT FeedMessage exactly as ``parse_feed`` does, but
    with no static-schedule JOIN (no DB connection needed) -- the JOIN only
    matters for ``service_type``/``scheduled_time``, not for whether the RT
    feed itself sends stop_id/arr_delay/schedule_relationship_*/feed_timestamp.
    That makes this usable to check a feed BEFORE an agency row for it even
    exists, which is the point: every reader that trusts an RT-optional
    field gates "is this optional field populated" on a live verdict in the
    ``rt_field_coverage_probes`` registry (this module, via
    ``rt_field_coverage_gap``), not on ``ingest_strategy ==
    'static_join'`` alone -- sharing this strategy's opaque-trip_id JOIN
    mechanism only means a feed's wire shape matches an already-verified
    agency's (see ``tests/pipeline/test_static_join.py::
    test_static_join_per_op``'s real-fixture coverage assertions), NOT that
    every feed needing the same JOIN also populates these fields the same
    way. Run this (see ``scripts/probe_rt_field_coverage.py``) against a new
    agency's live feed and record the verdict before any report trusts it.

    Returns ``{"stop_time_updates": int, "feed_timestamp": int | None}``
    plus, only when ``stop_time_updates > 0`` (an empty poll says nothing
    about a feed's field-population habits, good or bad),
    ``{"stop_id_coverage", "arr_delay_coverage",
    "schedule_relationship_trip_coverage",
    "schedule_relationship_stop_coverage"}`` as fractions in ``[0.0, 1.0]``
    of stop_time_updates carrying that field non-NULL.
    """
    raw_rows = list(_decode_rows(pb_bytes))
    result: dict = {
        "stop_time_updates": len(raw_rows),
        "feed_timestamp": decode_feed_timestamp(pb_bytes),
    }
    if not raw_rows:
        return result
    n = len(raw_rows)
    result["stop_id_coverage"] = sum(1 for r in raw_rows if r[4] is not None) / n
    result["arr_delay_coverage"] = sum(1 for r in raw_rows if r[5] is not None) / n
    result["schedule_relationship_trip_coverage"] = sum(1 for r in raw_rows if r[6] is not None) / n
    result["schedule_relationship_stop_coverage"] = sum(1 for r in raw_rows if r[7] is not None) / n
    return result


def parse_feed(
    pb_bytes: bytes,
    captured_at: str,
    file_name: str,
    agency_id: int,
    conn,
    *,
    cache: TimetableCache | None = None,
) -> list:
    """Return rows shaped for pipeline.clickhouse.insert_updates.

    Row shape: (file_name, captured_at, trip_id, service_type, scheduled_time,
                route_code, stop_sequence, dep_delay, stop_id, arr_delay,
                schedule_relationship_trip, schedule_relationship_stop,
                feed_timestamp, scheduled_sec, static_version_id).

    A CANCELED trip that stores no stop row, because it lists no
    StopTimeUpdate or none with a usable stop_sequence, is stored as one
    withdrawal per stop the loaded timetable schedules it at and it has not
    left yet (``_stops_to_come``): each row has the stop's stop_sequence,
    stop_id and schedule, the trip's route, service and version as a
    prediction of that stop stores them, the CANCELED status and no delay. So
    each such stop's latest report withdraws a departure the feed predicted
    for it before (pipeline.db.latest_departure_ch), and a stop already left
    keeps its reports: a CANCELED trip will not run the rest of its trip. A
    trip with no stop still to come, or that the timetable lists no stop for,
    gets one trip-level row instead
    (pipeline.clickhouse.TRIP_LEVEL_STOP_SEQUENCE), which keeps the
    cancellation with no stop or delay. It stores its trip's last scheduled
    departure as its own scheduled_sec (``_last_departure``), so it is filed
    under its trip's day like the trip's stops.

    *cache* carries timetable reads from one call to the next within a run
    (:class:`TimetableCache`); a call without one reads only for itself.
    """
    trip_updates = list(decode_trip_updates(pb_bytes))
    decoded = list(_stop_rows(trip_updates))
    raw_rows = [r for r in decoded if r[2] is not None]
    if len(raw_rows) < len(decoded):
        _log.warning(
            f"[static_join] agency={agency_id} {len(decoded) - len(raw_rows)} stop_time_updates "
            "had no usable stop_sequence (dropped)"
        )
    cancelled = [(tu.trip_id, tu.route_id) for tu in trip_updates if is_stopless_cancellation(tu)]
    if not raw_rows and not cancelled:
        return []

    feed_timestamp = decode_feed_timestamp(pb_bytes)

    if cache is None:
        cache = TimetableCache(agency_id)
    elif cache.agency_id != agency_id:
        raise ValueError(f"a TimetableCache of agency {cache.agency_id} cannot join agency {agency_id}")
    with conn.cursor() as cur:
        trips = cache.trips(cur, [r[0] for r in raw_rows] + [trip_id for trip_id, _route in cancelled])

    rows = []
    miss = 0
    no_route = 0
    statuses: list[Status] = []
    for trip_id, rt_route_id, stop_seq, dep_delay, stop_id, arr_delay, sched_rel_trip, sched_rel_stop in raw_rows:
        trip = trips.get(trip_id)
        if trip is not None and stop_seq in trip.stops:
            svc, sched, static_version_id = trip.service_id, trip.stops[stop_seq][1], trip.static_version_id
        else:
            svc, sched, static_version_id = None, None, None
        if svc is None and sched is None:
            miss += 1
        # Per trip, not per stop: a stop the timetable lacks is still on its trip's route.
        route_code = rt_route_id or (trip.route_id if trip is not None else None)
        if route_code is None:
            no_route += 1
        row, status = _stored_row(
            *(file_name, captured_at, trip_id, svc, sched, route_code, stop_seq, dep_delay, stop_id, arr_delay),
            *(sched_rel_trip, sched_rel_stop, feed_timestamp, static_version_id),
        )
        rows.append(row)
        statuses.append(status)

    if miss and len(rows) >= _MISS_WARN_MIN_ROWS and miss > _MISS_WARN_FRACTION * len(rows):
        _log.warning(
            f"[static_join] agency={agency_id} {file_name}: {miss}/{len(rows)} rows missed the timetable, "
            "so they are stored with no schedule; check the loaded timetable is this feed's current one"
        )
    elif miss:
        _log.info(f"[static_join] agency={agency_id} {miss}/{len(rows)} rows missed JOIN (logged)")
    if no_route:
        _log.info(
            f"[static_join] agency={agency_id} {no_route}/{len(rows)} rows have no route_id in the feed or static_trips"
        )
    captured = _instant(captured_at) if cancelled else None
    for trip_id, rt_route_id in cancelled:
        trip = trips.get(trip_id)
        route, svc, static_version_id = (
            (trip.route_id, trip.service_id, trip.static_version_id) if trip is not None else (None, None, None)
        )
        route_code = rt_route_id or route
        trip_stops = trip.stop_times() if trip is not None else []
        if not _stops_to_come(trip_stops, captured):
            rows.append(
                (
                    *(file_name, captured_at, trip_id, svc, None, route_code, TRIP_LEVEL_STOP_SEQUENCE),
                    *(None, None, None, TRIP_CANCELED, None, feed_timestamp, _last_departure(trip_stops)),
                    static_version_id,
                )
            )
        for stop_seq, stop_id, departure_time in cancellation_withdrawals(trip_stops, captured):
            row, status = _stored_row(
                *(file_name, captured_at, trip_id, svc, departure_time, route_code, stop_seq, None, stop_id, None),
                *(TRIP_CANCELED, None, feed_timestamp, static_version_id),
            )
            rows.append(row)
            statuses.append(status)
    extended = statuses.count("extended")
    if extended:
        _log.info(
            f"[static_join] agency={agency_id} {extended} rows had extended-hour (>=24) departure_time "
            "(kept, scheduled_sec set)"
        )
    bad_sched = statuses.count("bad")
    if bad_sched:
        _log.warning(f"[static_join] agency={agency_id} {bad_sched} rows had a non-numeric departure_time hour")
    return rows


def _stored_row(
    file_name: str,
    captured_at: str,
    trip_id: str,
    service_type: str | None,
    departure_time: str | None,
    route_code: str | None,
    stop_sequence: int,
    dep_delay: int | None,
    stop_id: str | None,
    arr_delay: int | None,
    schedule_relationship_trip: int | None,
    schedule_relationship_stop: int | None,
    feed_timestamp: int | None,
    static_version_id: str | None,
) -> tuple[tuple, Status]:
    """One stop row in ``parse_feed``'s shape, its schedule taken from the
    timetable's raw *departure_time*, and how that parsed.

    One parse drives the extended-hour handling, the zero-pad and the raw
    scheduled_sec (see pipeline.strategies._time._GTFS_TIME_RE for why: two
    independent parses of the same field -- a sched[:2] check for the >=24
    decision and hour_str.isdigit() for padding -- can disagree on malformed
    multi-digit input, e.g. a 3-digit hour like "125:30:00" has a fine 2-char
    prefix but a broken zero-pad, storing an uncastable value). GTFS's
    departure_time is raw, unpadded, unvalidated text -- "7:05:00" is as valid
    as "07:05:00" per spec, and nothing guarantees the rest is even numeric.
    ClickHouse's plain String column does not validate it, so analyze()'s
    `_analyze_visits.scheduled_time time` column is the only place format
    errors surface -- and once a bad value is durably stored in ClickHouse, it
    fails analyze() for this ENTIRE agency on every subsequent run, not just
    drops one row. NULL is already a first-class value on this column (every
    downstream read site handles it -- WHERE scheduled_time IS NOT NULL /
    toUInt8OrNull).

    GTFS allows a departure_time like "25:30:00" for a trip running past
    midnight as part of the previous service day. scheduled_time
    (Nullable(String), read everywhere as a same-day HH:MM[:SS]) can't hold
    it, so that column stays NULL, but scheduled_sec (Nullable(Int32)) holds
    the raw seconds since the service day's start (91800 for "25:30:00"), so
    the row is kept instead of dropped.
    """
    scheduled_time, status, scheduled_sec = parse_departure_time(departure_time)
    row = (
        *(file_name, captured_at, trip_id, service_type, scheduled_time, route_code, stop_sequence, dep_delay),
        *(stop_id, arr_delay, schedule_relationship_trip, schedule_relationship_stop, feed_timestamp, scheduled_sec),
        static_version_id,
    )
    return row, status


def _instant(captured_at: str) -> datetime:
    """*captured_at* as an aware instant; a naive one is read in UTC, the
    zone of the column it is stored in."""
    moment = datetime.fromisoformat(captured_at)
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def _last_departure(stops: list[_StopTime]) -> int | None:
    """The scheduled seconds of the last stop of *stops* that has a usable
    departure time, which a trip-level row stores as its own: every stop
    event is filed under, and held to, the service day its scheduled
    departure gives (pipeline.service_day.filed_date_ch,
    pipeline.db.timely_reading_ch), so the row lands on its trip's day.
    None for a trip the timetable lists no timed stop for."""
    seconds = [sec for _seq, _stop_id, departure in stops if (sec := parse_departure_time(departure)[2]) is not None]
    return seconds[-1] if seconds else None


def _trip_day(seconds: list[int | None], captured: datetime) -> date:
    """The service day of a trip whose stops are scheduled at *seconds*, as a
    poll captured at *captured* sees it: the one its first departure is filed
    under (pipeline.service_day.filed_date_of)."""
    return filed_date_of(captured, next((sec for sec in seconds if sec is not None), None))


def is_stopless_cancellation(trip_update: TripUpdate) -> bool:
    """Whether *trip_update* cancels its trip without listing a stop it can
    store: CANCELED, and no StopTimeUpdate with a usable stop_sequence.
    ``parse_feed`` expands such a report into the withdrawals
    :func:`cancellation_withdrawals` names."""
    return trip_update.schedule_relationship == TRIP_CANCELED and all(
        u.stop_sequence is None for u in trip_update.stop_time_updates
    )


def cancellation_withdrawals(trip_stops: list[_StopTime], captured: datetime | None) -> list[_StopTime]:
    """The stops of *trip_stops* (the trip's timetable, in stop_sequence
    order) that a stopless cancellation captured at *captured* withdraws, as
    ``parse_feed`` stores them: those still to come
    (:func:`_stops_to_come`) whose reading files under the trip's day
    (:func:`_filed_under_trips_day`)."""
    return _filed_under_trips_day(_stops_to_come(trip_stops, captured), trip_stops, captured)


def _filed_under_trips_day(
    stops: list[_StopTime], trip_stops: list[_StopTime], captured: datetime | None
) -> list[_StopTime]:
    """The stops of *stops* whose own reading at *captured* files under the
    service day of the trip *trip_stops* schedules. Every stop event is filed
    by its own scheduled departure, so a withdrawal of a stop that files
    under another day would share that day's stop event with a run of the
    same trip there and could replace its last reading; a later poll, nearer
    the stop's departure, withdraws it under the trip's day instead."""
    if captured is None:
        return stops
    day = _trip_day([parse_departure_time(departure)[2] for _seq, _stop_id, departure in trip_stops], captured)
    return [stop for stop in stops if filed_date_of(captured, parse_departure_time(stop[2])[2]) == day]


def _stops_to_come(stops: list[_StopTime], captured: datetime | None) -> list[_StopTime]:
    """The stops of *stops*, in stop_sequence order, after the last one the
    trip has left by *captured*: a stop whose scheduled departure, on the
    trip's service day, is earlier than *captured*. A stop with no usable
    departure time is left once a stop after it is.

    The trip's service day is the one its first departure is filed under
    (pipeline.service_day.filed_date_of): a poll just before the cutover
    cancels the next service day's run about to start, not the run of the
    day the capture falls in. Each stop's own reading is still filed by its
    own departure, so only the withdrawals that land on this day are stored
    (:func:`_filed_under_trips_day`).

    The schedule alone decides, not the trip's last predicted delay: a poll
    that cancels a trip listing no stop carries no delay, and the feed's
    earlier predictions are in ClickHouse, which ingest does not read. A
    stop a late-running trip has not reached by its scheduled time therefore
    counts as left, and its last prediction stands."""
    if captured is None:
        return stops
    seconds = [parse_departure_time(departure)[2] for _seq, _stop_id, departure in stops]
    day = _trip_day(seconds, captured)
    left = [
        i
        for i, sec in enumerate(seconds)
        if sec is not None and service_day_moment_utc(day, service_day_offset(sec)) < captured
    ]
    return stops[left[-1] + 1 :] if left else stops
