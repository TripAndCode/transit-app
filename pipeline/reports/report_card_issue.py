"""A month's route report cards as served (pipeline.reports.report_card), and
their issue: an admin's record of the month's cards, stored so its grades read
the same after any later re-analyze.

:func:`month_cards` is the one reader every surface showing a month's cards
goes through, and :func:`earlier_month_cards` the same read without the stamp,
for the months a card shows before its own. A month with a current issue is
served from it: its cards, the method stamp and the grading rules as they stood
when it was issued. Any other month is computed from the current aggregates.
The council report's list (:func:`council_cards`) is the exception: it serves
an issued month only and never computes one.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

import asyncpg
from pydantic import AwareDatetime, BaseModel, ValidationError

from api.range import RangeCtx
from pipeline.clickhouse import majority_source
from pipeline.recorded_floor import retention_floor_async
from pipeline.reports.definition import DefinitionMeta, forget_stale_builds
from pipeline.reports.rankings import DEFAULT_EARLY_TOLERANCE_SEC, DEFAULT_LATE_TOLERANCE_SEC
from pipeline.reports.report_card import (
    MIN_OBSERVATIONS,
    NotGradedReason,
    RouteCard,
    compute_report_cards,
    month_bounds,
)
from pipeline.reports.report_stamp import report_definition
from pipeline.route_grade import (
    BUNCHING_PCT_EDGES,
    EARLY_PCT_EDGES,
    EWT_MIN_EDGES,
    GRADES,
    ON_TIME_PCT_EDGES,
    TRUANCY_CAP_PCT,
    TRUANCY_FAIL_PCT,
    FrequencyClass,
    Grade,
    Metric,
)


class SubScoreOut(BaseModel):
    """One figure on a card: rates in percent, excess wait in minutes, each to
    a tenth as judged. ``value`` is None exactly when ``missing`` says why.
    The interval is a 95% Wilson interval over the route's trips; excess wait
    and bunching take their pooled days as the unit and have none under five
    days. A stored issue keeps the intervals it was issued with, which may be
    none. ``letter`` is the figure's band, or for the service-delivered rate
    the best letter it allows, and None on every figure of a route a gate
    stops; ``graded`` whether the route's class is graded on it."""

    metric: Metric
    value: float | None
    ci_low: float | None
    ci_high: float | None
    letter: Grade | None
    graded: bool
    missing: str | None


class MissingFigure(BaseModel):
    metric: Metric
    reason: str


class RaiseTo(BaseModel):
    """What one figure must reach for the next letter up."""

    metric: Metric
    value: float
    target: float


class RouteCardOut(BaseModel):
    """One route's card for one month. ``grade`` is None exactly when
    ``not_graded`` says why: a gate the route failed, with the figures it read
    (observations against ``floor``, ``coverage_pct`` of planned trips, the
    on-time interval), or ``not_judged`` with each ``missing`` figure."""

    route_code: str
    month: str
    frequency: FrequencyClass
    grade: Grade | None
    not_graded: NotGradedReason | None
    observations: int
    floor: int
    trips_observed: int | None
    planned_trips: int | None
    coverage_pct: float | None
    on_time_ci_low: float | None
    on_time_ci_high: float | None
    missing: list[MissingFigure]
    subscores: list[SubScoreOut]
    raise_to: list[RaiseTo]


class GradingRules(BaseModel):
    """The edges of A, B, C and D, best first (pipeline.route_grade), and the
    observation floor."""

    ewt_min_edges: list[float]
    bunching_pct_edges: list[float]
    on_time_pct_edges: list[float]
    early_pct_edges: list[float]
    truancy_cap_pct: float
    truancy_fail_pct: float
    min_observations: int


class IssuedOut(BaseModel):
    """The issue a month's cards are served from: when it was issued, under
    which analysis method, how many of the month's days were observed mostly
    by the live poller rather than the archive (:func:`count_live_sourced`),
    and the note the admin left with it."""

    issue_id: int
    issued_at: AwareDatetime
    method_version: str
    live_sourced_days: int
    note: str | None


RULES = GradingRules(
    ewt_min_edges=list(EWT_MIN_EDGES),
    bunching_pct_edges=list(BUNCHING_PCT_EDGES),
    on_time_pct_edges=list(ON_TIME_PCT_EDGES),
    early_pct_edges=list(EARLY_PCT_EDGES),
    truancy_cap_pct=TRUANCY_CAP_PCT,
    truancy_fail_pct=TRUANCY_FAIL_PCT,
    min_observations=MIN_OBSERVATIONS,
)


def month_label(month: date) -> str:
    return f"{month.year:04d}-{month.month:02d}"


def card_out(card: RouteCard) -> RouteCardOut:
    return RouteCardOut(
        route_code=card.route_code,
        month=month_label(card.month),
        frequency=card.frequency,
        grade=card.grade,
        not_graded=card.not_graded,
        observations=card.observations,
        floor=card.floor,
        trips_observed=card.trips_observed,
        planned_trips=card.planned_trips,
        coverage_pct=card.coverage_pct,
        on_time_ci_low=card.on_time_ci_low,
        on_time_ci_high=card.on_time_ci_high,
        missing=[MissingFigure(metric=m, reason=r) for m, r in card.missing],
        subscores=[SubScoreOut(**s.__dict__) for s in card.subscores],
        raise_to=[RaiseTo(metric=m, value=v, target=t) for m, v, t in card.raise_to],
    )


async def month_definition(conn, ch, agency_id: int, month: date) -> DefinitionMeta:
    """The method stamp of *month*'s computed cards. Stamped before they are
    computed: a rebuild since this process last looked clears the caches they
    read (:func:`pipeline.reports.definition.stamp_build`)."""
    first, last = month_bounds(month)
    definition, _ = await report_definition(
        conn,
        ch,
        agency_id,
        RangeCtx(from_date=first, to_date=last),
        "route_table",
        early_tolerance_sec=DEFAULT_EARLY_TOLERANCE_SEC,
        late_tolerance_sec=DEFAULT_LATE_TOLERANCE_SEC,
        live=False,
    )
    return definition


class IssueUnreadable(Exception):
    """A stored issue that no longer reads as the models it was written from."""

    def __init__(self, issue_id: int) -> None:
        super().__init__(f"report card issue {issue_id} does not read as a card")
        self.issue_id = issue_id


@dataclass(frozen=True)
class MonthCards:
    """A month's cards by route code, in route-code order, with the stamp and
    rules they were graded under; ``issued`` is None for a computed month."""

    cards: dict[str, RouteCardOut]
    definition: DefinitionMeta
    rules: GradingRules
    issued: IssuedOut | None


_ISSUED_COLUMNS = "issue_id, issued_at, method_version, live_sourced_days, note"

# Read on every request, never cached: an issue or a withdrawal takes effect
# on the next read in every process.
_CURRENT = "FROM report_card_issues WHERE agency_id = $1 AND month = $2 AND withdrawn_at IS NULL"


def _issued(row: asyncpg.Record) -> IssuedOut:
    return IssuedOut(**{name: row[name] for name in IssuedOut.model_fields})


async def current_issue(conn, agency_id: int, month: date) -> IssuedOut | None:
    row = await conn.fetchrow(f"SELECT {_ISSUED_COLUMNS} {_CURRENT}", agency_id, month)
    return None if row is None else _issued(row)


def _cards_out(computed: dict[str, RouteCard], route: str | None) -> dict[str, RouteCardOut]:
    return {code: card_out(card) for code, card in computed.items() if route is None or code == route}


async def _stored_cards(conn, issue_id: int, route: str | None) -> dict[str, RouteCardOut]:
    stored = await conn.fetch(
        "SELECT route_code, card FROM route_report_cards WHERE issue_id = $1 AND ($2::text IS NULL OR route_code = $2)",
        issue_id,
        route,
    )
    try:
        cards = {r["route_code"]: RouteCardOut.model_validate_json(r["card"]) for r in stored}
    except ValidationError as exc:
        raise IssueUnreadable(issue_id) from exc
    return dict(sorted(cards.items()))


async def _issued_cards(conn, row: asyncpg.Record, route: str | None) -> MonthCards:
    """The issue *row* (its issued columns, ``definition`` and ``rules``) as
    served: its stored cards, stamp and rules, each re-validated."""
    cards = await _stored_cards(conn, row["issue_id"], route)
    try:
        definition = DefinitionMeta.model_validate_json(row["definition"])
        rules = GradingRules.model_validate_json(row["rules"])
    except ValidationError as exc:
        raise IssueUnreadable(row["issue_id"]) from exc
    return MonthCards(cards=cards, definition=definition, rules=rules, issued=_issued(row))


async def month_cards(conn, ch, agency_id: int, month: date, *, route: str | None = None) -> MonthCards:
    """*month*'s cards, every route's or *route*'s alone. Raises
    :class:`IssueUnreadable` when the month's current issue does not validate."""
    row = await conn.fetchrow(f"SELECT {_ISSUED_COLUMNS}, definition, rules {_CURRENT}", agency_id, month)
    if row is None:
        definition = await month_definition(conn, ch, agency_id, month)
        computed = await compute_report_cards(agency_id, month, conn)
        return MonthCards(cards=_cards_out(computed, route), definition=definition, rules=RULES, issued=None)
    return await _issued_cards(conn, row, route)


CouncilState = Literal["issued", "not_issued", "no_closed_month"]


@dataclass(frozen=True)
class CouncilMonth:
    """The month whose cards the council report lists: the month shown when
    ``state`` is ``issued``, the month awaiting its issue when ``not_issued``,
    and None when ``no_closed_month``."""

    state: CouncilState
    month: date | None


def council_month(period_from: date, period_to: date, latest_closed: date, issued: Collection[date]) -> CouncilMonth:
    """The month whose issued cards the council report over [*period_from*,
    *period_to*] lists.

    The candidates are the calendar months, up to *latest_closed*, the newest
    closed one, that share a day with the period. A month counts once it
    overlaps, not only when the period holds it whole: the default period is
    the thirty days to the last closed day, which seldom holds a whole month.
    Of the candidates, the newest in *issued*, the months with a current issue,
    is shown; with none issued, the newest candidate awaits its issue."""
    oldest = period_from.replace(day=1)
    newest = min(period_to.replace(day=1), latest_closed)
    if newest < oldest:
        return CouncilMonth("no_closed_month", None)
    shown = max((month for month in issued if oldest <= month <= newest), default=None)
    return CouncilMonth("not_issued", newest) if shown is None else CouncilMonth("issued", shown)


async def council_cards(
    conn, agency_id: int, period_from: date, period_to: date, latest_closed: date
) -> tuple[CouncilMonth, MonthCards | None]:
    """The month :func:`council_month` picks for the period, and its issue as
    served when it is issued. Never computes a month: the council report lists
    issued grades only. Raises :class:`IssueUnreadable` when that issue does
    not validate."""
    rows = await conn.fetch(
        f"SELECT month, {_ISSUED_COLUMNS}, definition, rules FROM report_card_issues "
        "WHERE agency_id = $1 AND month BETWEEN $2 AND $3 AND withdrawn_at IS NULL",
        agency_id,
        period_from.replace(day=1),
        period_to.replace(day=1),
    )
    current = {row["month"]: row for row in rows}
    picked = council_month(period_from, period_to, latest_closed, current)
    if picked.state != "issued" or picked.month is None:
        return picked, None
    return picked, await _issued_cards(conn, current[picked.month], None)


async def earlier_month_cards(
    conn, agency_id: int, month: date, *, route: str | None = None
) -> dict[str, RouteCardOut]:
    """*month*'s cards as :func:`month_cards` reads them, without the stamp a
    card shows only for its own month. A computed month first forgets the
    caches a rebuild can have made stale, as the stamp would have."""
    issue_id = await conn.fetchval(f"SELECT issue_id {_CURRENT}", agency_id, month)
    if issue_id is not None:
        return await _stored_cards(conn, issue_id, route)
    await forget_stale_builds(conn)
    return _cards_out(await compute_report_cards(agency_id, month, conn), route)


def grade_counts(cards: Iterable[RouteCardOut]) -> dict[str, int]:
    """How many cards carry each letter, and how many none."""
    counted: Counter[str] = Counter(card.grade or "not_graded" for card in cards)
    return {key: counted[key] for key in (*GRADES, "not_graded")}


def count_live_sourced(days: Iterable[tuple[date, int | None, int | None]], floor: date | None) -> int:
    """How many of *days*, each (date, archive rows, live rows), were observed
    mostly by the live poller (:func:`pipeline.clickhouse.majority_source`).
    A day on or before the retention *floor* is not counted: its source counts
    are frozen and an archive ingest can no longer replace it."""
    return sum(
        1
        for day, archive_rows, live_rows in days
        if (floor is None or day > floor) and majority_source(archive_rows, live_rows) == "live"
    )


async def live_sourced_days(conn, agency_id: int, month: date) -> int:
    first, last = month_bounds(month)
    rows = await conn.fetch(
        "SELECT date, archive_rows, live_rows FROM agg_feed_health WHERE agency_id = $1 AND date BETWEEN $2 AND $3",
        agency_id,
        first,
        last,
    )
    floor = await retention_floor_async(conn, agency_id)
    return count_live_sourced(((r["date"], r["archive_rows"], r["live_rows"]) for r in rows), floor)


async def aggregates_built_through(conn, agency_id: int) -> date | None:
    """The newest day the route aggregates reach for *agency_id*."""
    return await conn.fetchval("SELECT MAX(date) FROM agg_route_daily WHERE agency_id = $1", agency_id)


async def store_issue(
    conn,
    *,
    agency_id: int,
    month: date,
    issued_by: int | None,
    definition: DefinitionMeta,
    cards: Iterable[RouteCardOut],
    live_sourced: int,
    note: str | None,
) -> IssuedOut:
    """Store *month*'s issue and its cards. Raises asyncpg's
    ``UniqueViolationError`` when the month already has a current issue; the
    caller holds the transaction."""
    row = await conn.fetchrow(
        "INSERT INTO report_card_issues (agency_id, month, issued_by, method_version, definition, rules, "
        "live_sourced_days, note) VALUES ($1, $2, $3, $4, $5::jsonb, $6::jsonb, $7, $8) "
        f"RETURNING {_ISSUED_COLUMNS}",
        agency_id,
        month,
        issued_by,
        definition.method_version,
        definition.model_dump_json(),
        RULES.model_dump_json(),
        live_sourced,
        note,
    )
    await conn.executemany(
        "INSERT INTO route_report_cards (issue_id, route_code, grade, not_graded, card) "
        "VALUES ($1, $2, $3, $4, $5::jsonb)",
        [(row["issue_id"], c.route_code, c.grade, c.not_graded, c.model_dump_json()) for c in cards],
    )
    return _issued(row)


@dataclass(frozen=True)
class Withdrawal:
    issue_id: int
    month: date
    withdrawn_at: datetime


async def withdraw_issue(
    conn, *, agency_id: int, issue_id: int, withdrawn_by: int | None, reason: str
) -> Withdrawal | None:
    """Withdraw *agency_id*'s issue *issue_id*, keeping it and its cards; None
    when it is not a current issue of that agency."""
    row = await conn.fetchrow(
        "UPDATE report_card_issues SET withdrawn_at = now(), withdrawn_by = $3, withdrawn_reason = $4 "
        "WHERE issue_id = $1 AND agency_id = $2 AND withdrawn_at IS NULL RETURNING issue_id, month, withdrawn_at",
        issue_id,
        agency_id,
        withdrawn_by,
        reason,
    )
    return None if row is None else Withdrawal(row["issue_id"], row["month"], row["withdrawn_at"])


async def issue_state(conn, agency_id: int, issue_id: int) -> bool | None:
    """Whether *agency_id*'s issue *issue_id* is withdrawn, or None when it has
    no such issue."""
    return await conn.fetchval(
        "SELECT withdrawn_at IS NOT NULL FROM report_card_issues WHERE issue_id = $1 AND agency_id = $2",
        issue_id,
        agency_id,
    )
