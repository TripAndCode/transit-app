"""Admin corridor definitions: the ordered runs of places the corridor screen
reads (pipeline.reports.corridors).

Every mutation checks the request's origin (``csrf_guard``) and writes its
``admin_audit`` row through ``api.admin_audit.record_admin_action`` in the
same transaction as the change. A write keeps, for each point, every stop its
place holds (corridor_points), read in the same statement that checks the
place exists, so a rebuild of the places committing during the write cannot
leave a point without stops.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from api.admin_audit import record_admin_action
from api.deps import get_conn
from api.routers.corridors import CorridorPoint
from api.routers.places import PLACE_ID_MAX_LEN
from api.security import User, csrf_guard, require_admin
from pipeline.reports.corridors import MAX_POINTS, points_now

router = APIRouter(prefix="/api/admin/corridors", tags=["admin"])

# Each corridor is read live across every operator at its places, so the
# list stays a set of corridors a council names rather than a network catalogue.
MAX_CORRIDORS = 50

_COLUMNS = "id, name, place_ids, active, created_at, updated_at"

# Every stop of each place, at the place's position, in one statement, so the
# places checked are the places whose stops are kept.
_POINTS_SQL = """
    INSERT INTO corridor_points (corridor_id, position, agency_id, stop_id)
    SELECT $1, (u.ord - 1)::smallint, m.agency_id, m.stop_id
    FROM unnest($2::text[]) WITH ORDINALITY AS u(place_id, ord)
    JOIN stop_place_members m ON m.place_id = u.place_id
    RETURNING position
"""


class CorridorIn(BaseModel):
    """A corridor's whole definition, as created or replaced."""

    name: str = Field(min_length=1, max_length=120)
    place_ids: list[str] = Field(min_length=2, max_length=MAX_POINTS)
    active: bool = True

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name must not be blank")
        return v.strip()

    @field_validator("place_ids")
    @classmethod
    def _distinct_places(cls, v: list[str]) -> list[str]:
        places = [p.strip() for p in v]
        if any(not p or len(p) > PLACE_ID_MAX_LEN for p in places):
            raise ValueError(f"place ids must be 1-{PLACE_ID_MAX_LEN} characters")
        if len(set(places)) != len(places):
            raise ValueError("a place may appear once in a corridor")
        return places


class CorridorReplace(CorridorIn):
    """A replacement definition: every field is required, so a field left out
    is refused rather than reset to its create default."""

    active: bool


class CorridorOut(CorridorIn):
    id: int
    created_at: datetime
    updated_at: datetime
    # The points as read now: place_ids is the list as last written, which a
    # rebuild of the places can leave behind.
    points: list[CorridorPoint]


def _row(record: asyncpg.Record) -> dict[str, Any]:
    return {**dict(record), "place_ids": list(record["place_ids"])}


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


async def _write_points(conn: asyncpg.Connection, corridor_id: int, place_ids: list[str]) -> None:
    """Keep every stop of each place, or 422 naming the places with none."""
    kept = {r["position"] for r in await conn.fetch(_POINTS_SQL, corridor_id, place_ids)}
    missing = [p for i, p in enumerate(place_ids) if i not in kept]
    if missing:
        raise HTTPException(status_code=422, detail=f"place_ids: unknown places {missing}")


@router.get("", response_model=list[CorridorOut])
async def list_all(
    _admin: User = Depends(require_admin), conn: asyncpg.Connection = Depends(get_conn)
) -> list[dict[str, Any]]:
    """Every corridor, inactive ones included, oldest first, with its points as read now."""
    rows = [_row(r) for r in await conn.fetch(f"SELECT {_COLUMNS} FROM corridors ORDER BY id")]
    read = await points_now(conn, {r["id"]: len(r["place_ids"]) for r in rows})
    return [{**r, "points": read[r["id"]]} for r in rows]


@router.post("", response_model=CorridorOut, status_code=201)
async def create_corridor(
    body: CorridorIn,
    request: Request,
    admin: User = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
) -> dict[str, Any]:
    csrf_guard(request)
    async with conn.transaction():
        # Serialises concurrent creates, so two cannot both pass the cap.
        await conn.execute("LOCK TABLE corridors IN SHARE ROW EXCLUSIVE MODE")
        if await conn.fetchval("SELECT count(*) FROM corridors") >= MAX_CORRIDORS:
            raise HTTPException(status_code=409, detail=f"at most {MAX_CORRIDORS} corridors")
        row = await conn.fetchrow(
            f"INSERT INTO corridors (name, place_ids, active) VALUES ($1, $2, $3) RETURNING {_COLUMNS}",
            body.name,
            body.place_ids,
            body.active,
        )
        after = _row(row)
        await _write_points(conn, after["id"], body.place_ids)
        await record_admin_action(
            conn,
            actor_id=admin.user_id,
            action="corridor.create",
            target_type="corridor",
            target_id=after["id"],
            after=after,
            ip=_client_ip(request),
        )
    return {**after, "points": (await points_now(conn, {after["id"]: len(body.place_ids)}))[after["id"]]}


@router.patch("/{corridor_id}", response_model=CorridorOut)
async def replace_corridor(
    corridor_id: int,
    body: CorridorReplace,
    request: Request,
    admin: User = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """Replace a corridor's whole definition: the body is the full definition, as for a create."""
    csrf_guard(request)
    async with conn.transaction():
        before = await conn.fetchrow(f"SELECT {_COLUMNS} FROM corridors WHERE id = $1 FOR UPDATE", corridor_id)
        if before is None:
            raise HTTPException(status_code=404, detail="unknown corridor")
        row = await conn.fetchrow(
            f"UPDATE corridors SET name = $2, place_ids = $3, active = $4, updated_at = now() WHERE id = $1 "
            f"RETURNING {_COLUMNS}",
            corridor_id,
            body.name,
            body.place_ids,
            body.active,
        )
        after = _row(row)
        await conn.execute("DELETE FROM corridor_points WHERE corridor_id = $1", corridor_id)
        await _write_points(conn, corridor_id, body.place_ids)
        await record_admin_action(
            conn,
            actor_id=admin.user_id,
            action="corridor.update",
            target_type="corridor",
            target_id=corridor_id,
            before=_row(before),
            after=after,
            ip=_client_ip(request),
        )
    return {**after, "points": (await points_now(conn, {corridor_id: len(body.place_ids)}))[corridor_id]}


@router.delete("/{corridor_id}", status_code=204)
async def delete_corridor(
    corridor_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
) -> None:
    csrf_guard(request)
    async with conn.transaction():
        before = await conn.fetchrow(f"DELETE FROM corridors WHERE id = $1 RETURNING {_COLUMNS}", corridor_id)
        if before is None:
            raise HTTPException(status_code=404, detail="unknown corridor")
        await record_admin_action(
            conn,
            actor_id=admin.user_id,
            action="corridor.delete",
            target_type="corridor",
            target_id=corridor_id,
            before=_row(before),
            ip=_client_ip(request),
        )
