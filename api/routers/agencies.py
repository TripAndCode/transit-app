from collections.abc import Mapping
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from api.admin_audit import record_admin_action
from api.deps import get_conn, invalidate_agency
from api.security import User, csrf_guard, require_admin
from pipeline.audit import record_event
from pipeline.query import agencies as _agencies
from pipeline.reports.capability import CapabilityTier, capability_tiers
from pipeline.reports.network import invalidate_network_summary
from pipeline.strategies.static_join import invalidate_field_coverage_probes
from pipeline.url_guard import FeedURLError, validate_feed_url

router = APIRouter(prefix="/api/agencies", tags=["agencies"])

# Allow-list of valid ingest strategy names (keys accepted by get_ingest_strategy).
VALID_INGEST_STRATEGIES = frozenset({"aomori_regex", "direct_url", "aomori_index_scrape", "static_join"})

# The strategy modules that can fetch a timetable (they expose ``fetch`` and
# ``record_loaded``, see pipeline/strategies/__init__.py). Any other name
# would be accepted here and fail on every reload.
VALID_STATIC_STRATEGIES = frozenset({"direct_url", "aomori_index_scrape"})


class AgencyCreate(BaseModel):
    agency_name: str
    feed_url: str
    static_url: str | None = None
    static_strategy: str | None = None
    ingest_strategy: str | None = None
    trip_id_pattern: str | None = None
    alerts_url: str | None = None


class AgencyPatch(BaseModel):
    agency_name: str | None = None
    feed_url: str | None = None
    static_url: str | None = None
    static_strategy: str | None = None
    ingest_strategy: str | None = None
    trip_id_pattern: str | None = None
    alerts_url: str | None = None


#: The columns every admin write answers with, matching ``AdminAgencyOut``.
_ADMIN_COLS = (
    "agency_id, agency_name, feed_url, static_url, static_strategy, ingest_strategy, trip_id_pattern, alerts_url, "
    "deleted_at"
)

#: The longest alerts_url the agencies table accepts.
ALERTS_URL_MAX_LEN = 2048


class AgencyOut(BaseModel):
    agency_id: int
    agency_name: str
    feed_url: str
    static_url: str | None
    # ISO date string (YYYY-MM-DD) of the latest date with real aggregated
    # data for this agency, or None if it has none yet. Powers the frontend's
    # smart-default-range redirect. Same table/freshness signal as
    # pipeline/health.py's _AGG_MAX_SQL; the query lives in
    # pipeline/query/agencies.py.
    latest_data_date: str | None = None
    # pipeline.reports.capability: which figures this agency's feed can support.
    capability_tier: CapabilityTier


class AdminAgencyOut(BaseModel):
    agency_id: int
    agency_name: str
    feed_url: str
    static_url: str | None
    static_strategy: str | None
    ingest_strategy: str | None
    trip_id_pattern: str | None
    alerts_url: str | None
    deleted_at: Any  # datetime | None — Any avoids asyncpg datetime serialization issues


@router.get("", response_model=list[AgencyOut])
async def list_agencies(conn: asyncpg.Connection = Depends(get_conn)) -> list[dict[str, Any]]:
    agencies = await _agencies.list_agencies(conn, include_deleted=False)
    tiers = await capability_tiers(conn, [a["agency_id"] for a in agencies])
    return [{**a, "capability_tier": tiers[a["agency_id"]]} for a in agencies]


@router.get("/{agency_id}", response_model=AgencyOut)
async def get_agency(agency_id: int, conn: asyncpg.Connection = Depends(get_conn)) -> dict[str, Any]:
    row = await conn.fetchrow(
        "SELECT a.agency_id, a.agency_name, a.feed_url, a.static_url, "
        "  (SELECT MAX(date) FROM agg_route_daily r WHERE r.agency_id = a.agency_id) AS latest_data_date "
        "FROM agencies a "
        "WHERE a.agency_id=$1 AND a.deleted_at IS NULL",
        agency_id,
    )
    if not row:
        raise HTTPException(status_code=404, detail=f"Agency {agency_id} not found")
    tiers = await capability_tiers(conn, [agency_id])
    return {**_agencies.agency_row_to_dict(row), "capability_tier": tiers[agency_id]}


def _checked_alerts_url(value: str | None) -> str | None:
    """The alerts URL to store: blank is none, and any other value must pass
    the same SSRF guard as a feed URL, since the server fetches it
    (pipeline.service_alerts)."""
    url = (value or "").strip()
    if not url:
        return None
    if len(url) > ALERTS_URL_MAX_LEN:
        raise HTTPException(status_code=422, detail=f"alerts_url is longer than {ALERTS_URL_MAX_LEN} characters")
    try:
        validate_feed_url(url)
    except FeedURLError as exc:
        raise HTTPException(status_code=422, detail=f"alerts_url: {exc}") from None
    return url


def _check_strategies(body: AgencyCreate | AgencyPatch, stored: Mapping[str, Any] | None = None) -> None:
    """Reject a strategy name no module can serve.

    On an edit (``stored`` is the row being edited) only a value that
    changes is checked: the edit form resubmits every field, and a stored
    value from before an allow-list existed must not make the agency
    uneditable.
    """
    for field, allowed in (
        ("ingest_strategy", VALID_INGEST_STRATEGIES),
        ("static_strategy", VALID_STATIC_STRATEGIES),
    ):
        value = getattr(body, field)
        if value is None or (stored is not None and value == stored[field]):
            continue
        if value not in allowed:
            raise HTTPException(status_code=422, detail=f"Unknown {field}: {value!r}")


@router.post("", response_model=AdminAgencyOut, status_code=201)
async def create_agency(
    body: AgencyCreate,
    request: Request,
    conn: asyncpg.Connection = Depends(get_conn),
    admin: User = Depends(require_admin),
) -> dict[str, Any]:
    """Create an agency. Admin-only (feed_url is a server-side fetch sink). Validates feed_url."""
    csrf_guard(request)
    ua = request.headers.get("user-agent")
    ip = request.client.host if request.client else None
    _check_strategies(body)
    try:
        validate_feed_url(body.feed_url)
    except FeedURLError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    alerts_url = _checked_alerts_url(body.alerts_url)
    async with conn.transaction():
        row = await conn.fetchrow(
            f"""
            INSERT INTO agencies (
                agency_name, feed_url, static_url, static_strategy, ingest_strategy, trip_id_pattern, alerts_url
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7)
            RETURNING {_ADMIN_COLS}
            """,
            body.agency_name,
            body.feed_url,
            body.static_url,
            body.static_strategy,
            body.ingest_strategy,
            body.trip_id_pattern,
            alerts_url,
        )
        aid = row["agency_id"]
        await record_event(
            conn,
            user_id=None,
            actor_id=admin.user_id,
            kind="agency_created",
            meta={"agency_id": aid},
            ip=ip,
            user_agent=ua,
        )
        await record_admin_action(
            conn,
            actor_id=admin.user_id,
            action="agency.created",
            target_type="agency",
            target_id=str(aid),
            after={
                "agency_name": body.agency_name,
                "feed_url": body.feed_url,
                "static_url": body.static_url,
                "static_strategy": body.static_strategy,
                "ingest_strategy": body.ingest_strategy,
                "trip_id_pattern": body.trip_id_pattern,
                "alerts_url": alerts_url,
            },
            ip=ip,
        )
    invalidate_network_summary()
    return dict(row)


@router.patch("/{agency_id}", response_model=AdminAgencyOut)
async def patch_agency(
    agency_id: int,
    body: AgencyPatch,
    request: Request,
    conn: asyncpg.Connection = Depends(get_conn),
    admin: User = Depends(require_admin),
) -> dict[str, Any]:
    """Partial update. Only provided fields change. Validates feed_url if present."""
    csrf_guard(request)
    ua = request.headers.get("user-agent")
    ip = request.client.host if request.client else None
    if "agency_name" in body.model_fields_set and body.agency_name is None:
        raise HTTPException(status_code=422, detail="agency_name cannot be null")
    if "feed_url" in body.model_fields_set and body.feed_url is None:
        raise HTTPException(status_code=422, detail="feed_url cannot be null")
    row = await conn.fetchrow(
        f"SELECT {_ADMIN_COLS} FROM agencies WHERE agency_id=$1 AND deleted_at IS NULL",
        agency_id,
    )
    if not row:
        raise HTTPException(status_code=404, detail=f"Agency {agency_id} not found")
    _check_strategies(body, row)
    if body.feed_url is not None:
        try:
            validate_feed_url(body.feed_url)
        except FeedURLError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None

    updates: dict[str, Any] = {field: getattr(body, field) for field in body.model_fields_set}
    if "alerts_url" in updates:
        updates["alerts_url"] = _checked_alerts_url(updates["alerts_url"])
    # Only an actual repoint invalidates: resubmitting the same URL is not a
    # new feed and must not cost the agency its verified coverage.
    repointed = "feed_url" in updates and updates["feed_url"] != row["feed_url"]

    if not updates:
        return dict(row)

    set_clauses = [f"{col}=${i + 2}" for i, col in enumerate(updates)]
    sql = f"UPDATE agencies SET {', '.join(set_clauses)} WHERE agency_id=$1 RETURNING {_ADMIN_COLS}"
    async with conn.transaction():
        out = await conn.fetchrow(sql, agency_id, *updates.values())
        if not out:
            raise HTTPException(status_code=404, detail=f"Agency {agency_id} not found")
        if repointed:
            await invalidate_field_coverage_probes(conn, agency_id)
        await record_event(
            conn,
            user_id=None,
            actor_id=admin.user_id,
            kind="agency_updated",
            meta={"agency_id": agency_id, "fields": list(updates.keys())},
            ip=ip,
            user_agent=ua,
        )
        await record_admin_action(
            conn,
            actor_id=admin.user_id,
            action="agency.updated",
            target_type="agency",
            target_id=agency_id,
            before={col: row[col] for col in updates},
            after=updates,
            ip=ip,
        )
    invalidate_network_summary()
    return dict(out)


@router.delete("/{agency_id}", status_code=204)
async def delete_agency(
    agency_id: int,
    request: Request,
    conn: asyncpg.Connection = Depends(get_conn),
    admin: User = Depends(require_admin),
) -> Response:
    """Soft-delete: sets deleted_at. Idempotent — re-deleting a deleted agency is 204."""
    csrf_guard(request)
    ua = request.headers.get("user-agent")
    ip = request.client.host if request.client else None
    row = await conn.fetchrow("SELECT agency_id FROM agencies WHERE agency_id=$1", agency_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Agency {agency_id} not found")
    async with conn.transaction():
        tag = await conn.execute(
            "UPDATE agencies SET deleted_at = now() WHERE agency_id=$1 AND deleted_at IS NULL",
            agency_id,
        )
        if tag == "UPDATE 1":
            await record_event(
                conn,
                user_id=None,
                actor_id=admin.user_id,
                kind="agency_deleted",
                meta={"agency_id": agency_id},
                ip=ip,
                user_agent=ua,
            )
            await record_admin_action(
                conn,
                actor_id=admin.user_id,
                action="agency.deleted",
                target_type="agency",
                target_id=str(agency_id),
                before={"deleted": False},
                after={"deleted": True},
                ip=ip,
            )
    # After the commit: invalidating inside the transaction would let a
    # concurrent request re-cache the still-active row before it lands.
    invalidate_agency(agency_id)
    invalidate_network_summary()
    return Response(status_code=204)


@router.post("/{agency_id}/restore", response_model=AdminAgencyOut)
async def restore_agency(
    agency_id: int,
    request: Request,
    conn: asyncpg.Connection = Depends(get_conn),
    admin: User = Depends(require_admin),
) -> dict[str, Any]:
    """Clear deleted_at, making the agency active again. Idempotent — restoring
    an already-active agency is a no-op, mirroring delete_agency's guard so a
    double-click (or a re-restore) doesn't write a duplicate audit row."""
    csrf_guard(request)
    ua = request.headers.get("user-agent")
    ip = request.client.host if request.client else None
    async with conn.transaction():
        # The `deleted_at IS NOT NULL` guard stays part of the write rather
        # than a preceding read: exactly one concurrent caller can match a
        # deleted row and get a RETURNING row back, so exactly one writes the
        # audit event. Deciding that from a separate SELECT would let two
        # simultaneous restores both observe "was deleted" and both record it.
        out = await conn.fetchrow(
            f"UPDATE agencies SET deleted_at = NULL WHERE agency_id=$1 AND deleted_at IS NOT NULL "
            f"RETURNING {_ADMIN_COLS}",
            agency_id,
        )
        if out is not None:
            await record_event(
                conn,
                user_id=None,
                actor_id=admin.user_id,
                kind="agency_restored",
                meta={"agency_id": agency_id},
                ip=ip,
                user_agent=ua,
            )
            await record_admin_action(
                conn,
                actor_id=admin.user_id,
                action="agency.restored",
                target_type="agency",
                target_id=agency_id,
                before={"deleted": True},
                after={"deleted": False},
                ip=ip,
            )
        else:
            # Already active, or gone. Either way this call restored nothing.
            out = await conn.fetchrow(f"SELECT {_ADMIN_COLS} FROM agencies WHERE agency_id=$1", agency_id)
            if out is None:
                raise HTTPException(status_code=404, detail=f"Agency {agency_id} not found")
    invalidate_agency(agency_id)
    invalidate_network_summary()
    return dict(out)
