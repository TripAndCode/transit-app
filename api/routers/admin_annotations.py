"""Admin notes on an agency's charts: the manual annotations
pipeline.reports.annotations reads beside its automatic kinds.

Every mutation checks the request's origin (``csrf_guard``) and writes its
``admin_audit`` row through ``api.admin_audit.record_admin_action`` in the
same transaction as the change. Readers see the notes anonymously
(``GET /api/{agency_id}/annotations``), so only admins write them.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator

from api.admin_audit import record_admin_action
from api.deps import get_conn
from api.routers.annotations import ROUTE_CODE_MAX_LEN
from api.security import User, csrf_guard, require_admin
from pipeline.route_catalog import route_code_sql

router = APIRouter(prefix="/api/admin/annotations", tags=["admin"])

TITLE_MAX_LEN = 120
BODY_MAX_LEN = 2000

_COLUMNS = "id, agency_id, scope, scope_id, start_date, end_date, title, body, created_by, created_at, updated_at"


class AnnotationEdit(BaseModel):
    """A note's whole content, as created or replaced. A route note names the
    route's code in ``scope_id``; an agency note has none."""

    scope: Literal["agency", "route"]
    scope_id: str | None = Field(default=None, max_length=ROUTE_CODE_MAX_LEN)
    start_date: date
    end_date: date
    title: str = Field(min_length=1, max_length=TITLE_MAX_LEN)
    body: str = Field(default="", max_length=BODY_MAX_LEN)

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("title must not be blank")
        return v.strip()

    @field_validator("body")
    @classmethod
    def _body_trimmed(cls, v: str) -> str:
        return v.strip()

    @model_validator(mode="after")
    def _consistent(self) -> AnnotationEdit:
        if self.scope_id is not None:
            self.scope_id = self.scope_id.strip() or None
        if (self.scope == "route") != (self.scope_id is not None):
            raise ValueError("a route note names its route in scope_id, and an agency note names none")
        if self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        return self


class AnnotationReplace(AnnotationEdit):
    """A replacement: every field is required, so a field left out is refused
    rather than reset to its create default."""

    scope_id: str | None = Field(max_length=ROUTE_CODE_MAX_LEN)
    body: str = Field(max_length=BODY_MAX_LEN)


class AnnotationIn(AnnotationEdit):
    agency_id: int


class AnnotationAdminOut(AnnotationIn):
    id: int
    created_by: int | None
    created_at: datetime
    updated_at: datetime


def _row(record: asyncpg.Record) -> dict[str, Any]:
    return dict(record)


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


#: How far back a route's observations make it notable: a retired route, or an
#: agency whose timetable is not loaded, still has recent days a note can
#: explain. The bound keeps a miss to a range scan on agg_route_daily's
#: (agency_id, date) key prefix rather than the agency's whole history.
ROUTE_OBSERVED_DAYS = 400

# A route the agency's loaded timetable names, or one it has observations of
# within ROUTE_OBSERVED_DAYS.
_ROUTE_KNOWN_SQL = f"""
    SELECT EXISTS (
        SELECT 1 FROM static_routes WHERE agency_id = $1 AND {route_code_sql("route_id")} = $2 LIMIT 1
    ) OR EXISTS (
        SELECT 1 FROM agg_route_daily
        WHERE agency_id = $1 AND date >= CURRENT_DATE - $3::int AND route_code = $2
        LIMIT 1
    )
"""


async def _validate(
    conn: asyncpg.Connection, agency_id: int, body: AnnotationEdit, before: asyncpg.Record | None = None
) -> None:
    """422 unless the agency is live and a route note's route is known to it. A
    replacement keeping the note's route is not checked again, so a note on a
    route since gone from every source stays editable."""
    agency = await conn.fetchval("SELECT 1 FROM agencies WHERE agency_id = $1 AND deleted_at IS NULL", agency_id)
    if agency is None:
        raise HTTPException(status_code=422, detail="agency_id: unknown agency")
    if body.scope != "route":
        return
    if before is not None and before["scope"] == "route" and before["scope_id"] == body.scope_id:
        return
    if not await conn.fetchval(_ROUTE_KNOWN_SQL, agency_id, body.scope_id, ROUTE_OBSERVED_DAYS):
        raise HTTPException(status_code=422, detail="scope_id: not a route of the agency")


@router.post("", response_model=AnnotationAdminOut, status_code=201)
async def create_annotation(
    body: AnnotationIn,
    request: Request,
    admin: User = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
) -> dict[str, Any]:
    csrf_guard(request)
    await _validate(conn, body.agency_id, body)
    async with conn.transaction():
        row = await conn.fetchrow(
            f"""
            INSERT INTO annotations (agency_id, scope, scope_id, start_date, end_date, title, body, created_by)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            RETURNING {_COLUMNS}
            """,
            body.agency_id,
            body.scope,
            body.scope_id,
            body.start_date,
            body.end_date,
            body.title,
            body.body,
            admin.user_id,
        )
        after = _row(row)
        await record_admin_action(
            conn,
            actor_id=admin.user_id,
            action="annotation.create",
            target_type="annotation",
            target_id=after["id"],
            after=after,
            ip=_client_ip(request),
        )
    return after


@router.patch("/{annotation_id}", response_model=AnnotationAdminOut)
async def replace_annotation(
    annotation_id: int,
    body: AnnotationReplace,
    request: Request,
    admin: User = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """Replace a note's whole content. The note stays with its agency."""
    csrf_guard(request)
    async with conn.transaction():
        before = await conn.fetchrow(f"SELECT {_COLUMNS} FROM annotations WHERE id = $1 FOR UPDATE", annotation_id)
        if before is None:
            raise HTTPException(status_code=404, detail="unknown annotation")
        await _validate(conn, before["agency_id"], body, before)
        row = await conn.fetchrow(
            f"""
            UPDATE annotations SET scope = $2, scope_id = $3, start_date = $4, end_date = $5, title = $6,
                body = $7, updated_at = now()
            WHERE id = $1
            RETURNING {_COLUMNS}
            """,
            annotation_id,
            body.scope,
            body.scope_id,
            body.start_date,
            body.end_date,
            body.title,
            body.body,
        )
        after = _row(row)
        await record_admin_action(
            conn,
            actor_id=admin.user_id,
            action="annotation.update",
            target_type="annotation",
            target_id=annotation_id,
            before=_row(before),
            after=after,
            ip=_client_ip(request),
        )
    return after


@router.delete("/{annotation_id}", status_code=204)
async def delete_annotation(
    annotation_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
) -> None:
    csrf_guard(request)
    async with conn.transaction():
        before = await conn.fetchrow(f"DELETE FROM annotations WHERE id = $1 RETURNING {_COLUMNS}", annotation_id)
        if before is None:
            raise HTTPException(status_code=404, detail="unknown annotation")
        await record_admin_action(
            conn,
            actor_id=admin.user_id,
            action="annotation.delete",
            target_type="annotation",
            target_id=annotation_id,
            before=_row(before),
            ip=_client_ip(request),
        )
