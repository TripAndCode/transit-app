"""Which days an agency's feed holds data on.

A day without data is a day the agency's whole feed has no row in
``agg_daily_trend``, whatever the scope's routes, timetable or weekdays: a
route that did not run that day is not a gap in the feed. The period's count
and sentence (:func:`compute_scope_coverage`), the brush's marks (the scope
summary's ``feed_missing``) and
:func:`pipeline.reports.reference.reference_coverage` all read
:func:`feed_days`, so they cannot disagree.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any


async def feed_days(agency_id: int, from_date: date, to_date: date, conn: Any) -> set[date]:
    """Probes each calendar day for one row through the primary key, rather
    than reading every route's rows across the span to deduplicate them."""
    rows = await conn.fetch(
        "SELECT d::date AS date FROM generate_series($2::date, $3::date, interval '1 day') d"
        " WHERE EXISTS (SELECT 1 FROM agg_daily_trend WHERE agency_id = $1 AND date = d::date)",
        agency_id,
        from_date,
        to_date,
    )
    return {r["date"] for r in rows}


def days_between(from_date: date, to_date: date) -> list[date]:
    return [from_date + timedelta(days=i) for i in range((to_date - from_date).days + 1)]


def days_without(from_date: date, to_date: date, observed: Iterable[date]) -> list[date]:
    seen = set(observed)
    return [d for d in days_between(from_date, to_date) if d not in seen]


async def compute_scope_coverage(
    agency_id: int, from_date: date, to_date: date, conn: Any, *, closed_through: date
) -> dict[str, Any]:
    """A period's calendar days split into observed, missing and pending.

    Pending days are those after ``closed_through``, the last day whose data
    can have arrived: they are neither observed nor missing yet.
    """
    observed = sorted(await feed_days(agency_id, from_date, to_date, conn))
    unobserved = days_without(from_date, to_date, observed)
    return {
        "days": (to_date - from_date).days + 1,
        "observed_days": len(observed),
        "first_observed": observed[0] if observed else None,
        "last_observed": observed[-1] if observed else None,
        "missing": [d for d in unobserved if d <= closed_through],
        "pending": [d for d in unobserved if d > closed_through],
    }
