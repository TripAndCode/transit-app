"""Admin ridership imports (乗降データ): upload an aggregate stop × time-band CSV,
read a dry-run preview, commit it, list and delete imports, and read each
route's coverage.

The CSV travels as the raw request body (``text/csv``), capped before it is
read, with the import's provenance in the query string. Preview and commit
are both stateless: the client sends the same file to each, and nothing of it
is held between the two or after. Only the parsed aggregate rows are stored
(pipeline.ridership_import has the k rule and the identifier refusal); the
bytes never reach a log, an error or the audit row, whose ``after`` is the
provenance row alone.

Every mutation checks the request's origin (``csrf_guard``) and writes its
``admin_audit`` row through ``api.admin_audit.record_admin_action`` in the
same transaction as the change. Refusals answer with a machine ``code`` the
admin page renders in the reader's language.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import Any, Literal

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from api.admin_audit import record_admin_action
from api.deps import get_conn
from api.security import User, csrf_guard, require_admin
from pipeline.ridership_coverage import route_coverage
from pipeline.ridership_import import (
    MAX_UPLOAD_BYTES,
    Catalog,
    ParseResult,
    UploadError,
    parse_upload,
)
from pipeline.route_catalog import route_code_sql

router = APIRouter(prefix="/api/admin/ridership", tags=["admin"])

SourceKind = Literal["ic", "survey", "estimate"]

_IMPORT_COLUMNS = (
    "i.id, i.agency_id, a.agency_name, i.source_kind, i.label, i.period_start, i.period_end, "
    "i.uploaded_by, coalesce(u.name, u.email) AS uploaded_by_name, i.uploaded_at, "
    "i.accepted_rows, i.suppressed_rows, i.rejected_rows"
)
_IMPORT_FROM = (
    "FROM ridership_imports i JOIN agencies a ON a.agency_id = i.agency_id "
    "LEFT JOIN users u ON u.user_id = i.uploaded_by"
)
_PROVENANCE = (
    "id, agency_id, source_kind, label, period_start, period_end, uploaded_by, uploaded_at, "
    "accepted_rows, suppressed_rows, rejected_rows"
)
_OBSERVATION_COLUMNS = [
    "import_id",
    "agency_id",
    "stop_id",
    "route_code",
    "day_type",
    "band_start_min",
    "band_end_min",
    "boardings",
    "alightings",
    "boardings_suppressed",
    "alightings_suppressed",
]
_MAX_PERIOD_DAYS = 366


class RejectionOut(BaseModel):
    row: int
    code: str
    column: str | None
    value: str | None


class PreviewOut(BaseModel):
    encoding: str
    accepted: int
    suppressed: int
    rejected: int
    rejections: list[RejectionOut]
    ignored_columns: list[str]


class ImportOut(BaseModel):
    id: int
    agency_id: int
    agency_name: str
    source_kind: SourceKind
    label: str
    period_start: date
    period_end: date
    uploaded_by: int | None
    uploaded_by_name: str | None
    uploaded_at: datetime
    accepted_rows: int
    suppressed_rows: int
    rejected_rows: int


class BandCoverage(BaseModel):
    start_min: int
    end_min: int
    stops_counted: int
    stops_withheld: int


class RouteCoverage(BaseModel):
    route_code: str
    route_name: str | None
    stops: int
    stops_counted: int
    stops_withheld: int
    stops_without_data: int
    share: float | None
    bands: list[BandCoverage]


class CoverageOut(BaseModel):
    import_id: int
    agency_id: int
    routes: list[RouteCoverage]


class _Refused(Exception):
    def __init__(self, status: int, code: str, detail: str, columns: list[str] | None = None) -> None:
        super().__init__(code)
        self.status, self.code, self.detail, self.columns = status, code, detail, columns or []

    def response(self) -> JSONResponse:
        return JSONResponse(
            status_code=self.status,
            content={"detail": self.detail, "code": self.code, "columns": ", ".join(self.columns)},
        )


class _Provenance(BaseModel):
    """An upload's provenance, from the query string. Read inside the handler
    after ``csrf_guard``, so a cross-site request is refused before anything
    about it is parsed."""

    agency_id: int
    source_kind: SourceKind
    label: str = Field(min_length=1, max_length=120)
    period_start: date
    period_end: date

    @field_validator("label")
    @classmethod
    def _label_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("label must not be blank")
        return v.strip()

    @model_validator(mode="after")
    def _period(self) -> _Provenance:
        if self.period_end < self.period_start or (self.period_end - self.period_start).days >= _MAX_PERIOD_DAYS:
            raise ValueError(f"period must run forward and span at most {_MAX_PERIOD_DAYS} days")
        return self


def _provenance(request: Request) -> _Provenance:
    try:
        return _Provenance.model_validate(dict(request.query_params))
    except ValidationError as exc:
        raise RequestValidationError(exc.errors(include_url=False, include_context=False)) from None


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


async def _read_body(request: Request) -> bytes:
    """The upload, refused once it passes the cap rather than read whole."""
    too_large = _Refused(413, "too_large", f"upload exceeds {MAX_UPLOAD_BYTES} bytes")
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > MAX_UPLOAD_BYTES:
        raise too_large
    chunks = bytearray()
    async for chunk in request.stream():
        chunks.extend(chunk)
        if len(chunks) > MAX_UPLOAD_BYTES:
            raise too_large
    return bytes(chunks)


async def _catalog(conn: asyncpg.Connection, agency_id: int) -> Catalog:
    """The agency's loaded timetable to match against; 422 for an agency that
    is unknown, soft-deleted, or has no timetable loaded."""
    if await conn.fetchval("SELECT 1 FROM agencies WHERE agency_id = $1 AND deleted_at IS NULL", agency_id) is None:
        raise HTTPException(status_code=422, detail="agency_id: unknown agency")
    stops = await conn.fetch("SELECT stop_id, stop_name FROM static_stops WHERE agency_id = $1", agency_id)
    if not stops:
        raise _Refused(422, "no_timetable", "the agency has no timetable loaded")
    routes = await conn.fetch(
        f"SELECT DISTINCT {route_code_sql('route_id')} AS route_code, route_short_name "
        "FROM static_routes WHERE agency_id = $1",
        agency_id,
    )
    return Catalog.build(
        stops=[(r["stop_id"], r["stop_name"]) for r in stops],
        routes=[(r["route_code"], r["route_short_name"]) for r in routes],
    )


async def _parse(request: Request, conn: asyncpg.Connection, p: _Provenance) -> ParseResult:
    raw = await _read_body(request)
    catalog = await _catalog(conn, p.agency_id)
    try:
        return await asyncio.to_thread(parse_upload, raw, catalog, period_start=p.period_start, period_end=p.period_end)
    except UploadError as exc:
        status = 413 if exc.code == "too_large" else 422
        raise _Refused(status, exc.code, f"upload refused: {exc.code}", exc.columns) from None


@router.post("/preview", response_model=PreviewOut)
async def preview(
    request: Request,
    _admin: User = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
) -> Any:
    """Parse the upload and say what a commit would store; writes nothing."""
    csrf_guard(request)
    p = _provenance(request)
    try:
        result = await _parse(request, conn, p)
    except _Refused as exc:
        return exc.response()
    return PreviewOut(
        encoding=result.encoding,
        accepted=result.accepted,
        suppressed=result.suppressed,
        rejected=result.rejected,
        rejections=[RejectionOut(**vars(r)) for r in result.rejections],
        ignored_columns=result.ignored_columns,
    )


@router.post("/imports", response_model=ImportOut, status_code=201)
async def commit(
    request: Request,
    admin: User = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
) -> Any:
    """Parse the upload again and store its rows as one import."""
    csrf_guard(request)
    p = _provenance(request)
    try:
        result = await _parse(request, conn, p)
        if not result.observations:
            raise _Refused(422, "nothing_to_import", "no row of the upload can be stored")
    except _Refused as exc:
        return exc.response()
    async with conn.transaction():
        provenance = await conn.fetchrow(
            "INSERT INTO ridership_imports (agency_id, source_kind, label, period_start, period_end, uploaded_by, "
            "accepted_rows, suppressed_rows, rejected_rows) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9) "
            f"RETURNING {_PROVENANCE}",
            p.agency_id,
            p.source_kind,
            p.label,
            p.period_start,
            p.period_end,
            admin.user_id,
            result.accepted,
            result.suppressed,
            result.rejected,
        )
        import_id = provenance["id"]
        await conn.copy_records_to_table(
            "ridership_observations",
            records=[
                (
                    import_id,
                    p.agency_id,
                    o.stop_id,
                    o.route_code,
                    o.day_type,
                    o.band_start_min,
                    o.band_end_min,
                    o.boardings,
                    o.alightings,
                    o.boardings_suppressed,
                    o.alightings_suppressed,
                )
                for o in result.observations
            ],
            columns=_OBSERVATION_COLUMNS,
        )
        await record_admin_action(
            conn,
            actor_id=admin.user_id,
            action="ridership.import",
            target_type="ridership_import",
            target_id=import_id,
            after=dict(provenance),
            ip=_client_ip(request),
        )
    return dict(await conn.fetchrow(f"SELECT {_IMPORT_COLUMNS} {_IMPORT_FROM} WHERE i.id = $1", import_id))


@router.get("/imports", response_model=list[ImportOut])
async def list_imports(
    _admin: User = Depends(require_admin), conn: asyncpg.Connection = Depends(get_conn)
) -> list[dict[str, Any]]:
    """Every import, newest first."""
    return [
        dict(r)
        for r in await conn.fetch(f"SELECT {_IMPORT_COLUMNS} {_IMPORT_FROM} ORDER BY i.uploaded_at DESC, i.id DESC")
    ]


@router.delete("/imports/{import_id}", status_code=204)
async def delete_import(
    import_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
) -> None:
    """Delete an import and, by cascade, every row it stored."""
    csrf_guard(request)
    async with conn.transaction():
        before = await conn.fetchrow(f"DELETE FROM ridership_imports WHERE id = $1 RETURNING {_PROVENANCE}", import_id)
        if before is None:
            raise HTTPException(status_code=404, detail="unknown import")
        await record_admin_action(
            conn,
            actor_id=admin.user_id,
            action="ridership.delete",
            target_type="ridership_import",
            target_id=import_id,
            before=dict(before),
            ip=_client_ip(request),
        )


@router.get("/imports/{import_id}/coverage", response_model=CoverageOut)
async def coverage(
    import_id: int,
    _admin: User = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """Each route of the agency's loaded timetable: how many of its stops the
    import counts, withholds below k, or has nothing for."""
    agency_id = await conn.fetchval("SELECT agency_id FROM ridership_imports WHERE id = $1", import_id)
    if agency_id is None:
        raise HTTPException(status_code=404, detail="unknown import")
    return {"import_id": import_id, "agency_id": agency_id, "routes": await route_coverage(conn, agency_id, import_id)}
