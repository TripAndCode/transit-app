import time
from typing import TYPE_CHECKING, cast

from fastapi import Depends, HTTPException, Request

from api.range import RangeCtx, get_range_ctx, resolve_service_dates
from api.security import current_user, require_user
from pipeline.cache import _REGISTERED_CLEARS
from pipeline.query.pooled_conn import PooledConnection

if TYPE_CHECKING:
    import asyncpg


# Session defaults for every API connection, and for a job that renders
# a report outside the app (pipeline.delivery.council). They travel as connection
# startup parameters, not SET: the pool runs RESET ALL each time it takes a
# connection back, which undoes a SET but returns to a startup parameter.
#   timezone: ``captured_at::date`` and every other date cast follow the
#     operator's JST calendar instead of UTC (Aomori observations span
#     midnight JST and would otherwise straddle two UTC dates).
#   statement_timeout: a safety net against a hung or runaway request, not a
#     throttle on normal reads (ClickHouse-backed reads carry their own caps in
#     api.clickhouse.get_ch_client). (analyze/ingest run on their own psycopg2
#     connections, not this pool.)
PG_SESSION_SETTINGS = {"timezone": "Asia/Tokyo", "statement_timeout": "30s"}


async def get_conn(request: Request):
    async with request.app.state.pool.acquire() as conn:
        yield conn


async def get_pooled_conn(request: Request) -> "asyncpg.Connection":
    """A connection stand-in that borrows from the pool per statement; see
    :class:`PooledConnection`. Typed as the connection the callees expect."""
    return cast("asyncpg.Connection", PooledConnection(request.app.state.pool))


class _ClickHouseUnavailable:
    """Stand-in for ``app.state.ch_client`` when ClickHouse never came up at
    startup (see api.main's lifespan) or was explicitly not wired (some test
    fixtures set ``app.state.ch_client = None`` on purpose — see below).

    Many routers declare ``ch=Depends(get_ch)`` unconditionally even though
    the underlying compute function only touches ``ch`` on a live-fallback
    path (e.g. a ``time_band`` filter forcing a raw ClickHouse scan); the
    agg-table fast path never calls it at all. Raising eagerly inside
    :func:`get_ch` would 503 those Postgres-only requests too — regressing
    exactly the "purely-Postgres routes ... have nothing to do with
    ClickHouse" guarantee this dependency exists to protect, and making
    map.py's ``today_route_summary`` freshness try/except (a deliberate
    non-fatal degrade) unreachable dead code, since the dependency would
    fail before the route handler body ever runs.

    So this only raises lazily, on actual use (``ch.query(...)``, etc.) —
    harmless to hold onto and never touch (matching the ``ch=None``-is-safe
    convention already documented in pipeline.query.tool_queries /
    pipeline.query.meta_tools for callers with no ClickHouse client), but a
    clean ``HTTPException(503)`` instead of an ``AttributeError`` the moment
    something genuinely CH-dependent tries to use it.
    """

    def __getattr__(self, name: str):
        raise HTTPException(status_code=503, detail="ClickHouse is unavailable")


_CH_UNAVAILABLE = _ClickHouseUnavailable()


async def get_ch(request: Request):
    """ClickHouse client dependency.

    Returns the real client, or a stand-in that raises a clean 503 lazily
    (only if a caller actually tries to use it) when ``app.state.ch_client``
    is ``None`` — see :class:`_ClickHouseUnavailable`.
    """
    ch_client = getattr(request.app.state, "ch_client", None)
    return _CH_UNAVAILABLE if ch_client is None else ch_client


#: How long a positive agency lookup is trusted. The same window
#: pipeline.flags uses: long enough that the hottest dependency in the API
#: costs one pool acquire per agency per half-minute instead of one per
#: request, short enough that a disabled agency falls out on its own even if
#: the writer forgot to invalidate.
AGENCY_CACHE_TTL_SECONDS = 30.0
_agency_cache: dict[int, float] = {}


def invalidate_agency(agency_id: int) -> None:
    """Forget one agency, so the next request re-reads its row. Called by the
    writes that flip ``agencies.deleted_at``."""
    _agency_cache.pop(agency_id, None)


def reset_agency_cache() -> None:
    _agency_cache.clear()


_REGISTERED_CLEARS.append(reset_agency_cache)


async def get_agency(agency_id: int, request: Request):
    """Validate the path's agency and return it as the request's auth scope.

    Only a positive answer is cached (for ``AGENCY_CACHE_TTL_SECONDS``): a
    miss is never remembered, so an agency created a moment ago validates on
    its next request, and a disabled one is dropped by
    :func:`invalidate_agency` at the write.

    Acquires its own connection for the one SELECT instead of taking
    ``Depends(get_conn)``: a ``yield`` dependency stays open until the request
    finishes, so borrowing that one would pin a pool connection for the whole
    handler — including across a multi-second provider call on the routes that
    make one (``/conversations/{id}/followup``), which deliberately declares
    no ``conn`` of its own for exactly that reason.
    Routes that do declare ``Depends(get_conn)`` list it after this
    dependency, so the two acquisitions are sequential, not concurrent.
    """
    now = time.monotonic()
    expires_at = _agency_cache.get(agency_id)
    if expires_at is not None and now < expires_at:
        return agency_id
    async with request.app.state.pool.acquire() as conn:
        row = await conn.fetchrow("SELECT agency_id FROM agencies WHERE agency_id=$1 AND deleted_at IS NULL", agency_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Agency {agency_id} not found")
    _agency_cache[agency_id] = now + AGENCY_CACHE_TTL_SECONDS
    return agency_id


async def get_agency_range_ctx(
    request: Request,
    agency_id: int = Depends(get_agency),
    ctx: RangeCtx = Depends(get_range_ctx),
) -> RangeCtx:
    """:func:`api.range.get_range_ctx` for an agency-scoped route, with its
    service filter resolved to that agency's timetable days
    (:func:`api.range.resolve_service_dates`).

    Borrows a connection only when a service filter is set, and returns it
    before the handler runs, for the reason :func:`get_agency` gives; routes
    declare this ahead of any ``Depends(get_conn)``, so the two acquisitions
    are sequential, not concurrent. The calendar read behind it is cached
    (:func:`pipeline.day_types.load_day_types`), so a repeated request costs
    no query here either.

    A route whose compute resolves the filter itself, over the wider span its
    response reads (``compute_overview_summary``, ``compute_scope_summary``),
    takes plain ``get_range_ctx`` instead: a resolution of the bare window
    would only be replaced.
    """
    if ctx.service == "all":
        return ctx
    async with request.app.state.pool.acquire() as conn:
        return await resolve_service_dates(ctx, conn, agency_id)


def get_locale(request: Request) -> str:
    """Read the per-request locale set by :class:`LocaleMiddleware`.

    Defaults to ``"ja"`` when the middleware hasn't run (e.g. ad-hoc test
    fixtures), so callers can always assume a non-empty supported value.
    """
    return getattr(request.state, "locale", "ja")


# Alias so routers can import get_current_user from api.deps and tests
# can override it via app.dependency_overrides without touching api.security.
get_current_user = require_user

# Optional variant — returns None for anonymous callers instead of 401.
get_current_user_optional = current_user
