"""Admin experiment definitions: the 実証運行 periods, treated and control
routes and hub place the experiment screen reads (pipeline.reports.experiments).

Every mutation checks the request's origin (``csrf_guard``) and writes its
``admin_audit`` row through ``api.admin_audit.record_admin_action`` in the
same transaction as the change. A hub place is kept as every stop it holds
when the hub is named or refreshed (experiment_hub_stops), read in the
statement that checks the place exists, so a rebuild of the places cannot
leave the hub without stops; an edit that names the hub again leaves them
unchanged.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator

from api.admin_audit import record_admin_action
from api.deps import get_conn
from api.range import MAX_RANGE_DAYS
from api.routers.places import PLACE_ID_MAX_LEN
from api.security import User, csrf_guard, require_admin
from pipeline.reports.experiments import Role, hubs_now

router = APIRouter(prefix="/api/admin/experiments", tags=["admin"])

# Bounds the admin list: the experiments a council evaluates, not a catalogue.
MAX_EXPERIMENTS = 50
# One read of an experiment spans its pre-period, its period and its
# post-period (each of the two up to 366 days) for every member route, and
# reads each operator's service delivered over all its routes, so the routes
# and those lengths bound what one read costs.
MAX_ROUTES = 20

_COLUMNS = "id, name, start_date, end_date, pre_days, post_days, hub_place_id, active, created_at, updated_at"

_KEEP_HUB_SQL = """
    INSERT INTO experiment_hub_stops (experiment_id, agency_id, stop_id)
    SELECT $1, agency_id, stop_id FROM stop_place_members WHERE place_id = $2
    RETURNING agency_id
"""


class ExperimentRoute(BaseModel):
    agency_id: int
    route_code: str = Field(min_length=1, max_length=64)
    role: Role


class ExperimentIn(BaseModel):
    """An experiment's whole definition, as created or replaced."""

    name: str = Field(min_length=1, max_length=120)
    start_date: date
    end_date: date
    pre_days: int = Field(default=28, ge=7, le=366)
    post_days: int | None = Field(default=None, ge=7, le=366)
    hub_place_id: str | None = Field(default=None, min_length=1, max_length=PLACE_ID_MAX_LEN)
    routes: list[ExperimentRoute] = Field(min_length=1, max_length=MAX_ROUTES)
    active: bool = True

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name must not be blank")
        return v.strip()

    @model_validator(mode="after")
    def _consistent(self) -> ExperimentIn:
        if self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        if (self.end_date - self.start_date).days + 1 > MAX_RANGE_DAYS:
            raise ValueError(f"an experiment spans at most {MAX_RANGE_DAYS} days")
        keys = [(r.agency_id, r.route_code) for r in self.routes]
        if len(set(keys)) != len(keys):
            raise ValueError("a route may appear once in an experiment")
        if not any(r.role == "treated" for r in self.routes):
            raise ValueError("an experiment needs a treated route")
        return self


class ExperimentReplace(ExperimentIn):
    """A replacement definition: every field is required, so a field left out
    is refused rather than reset to its create default. *refresh_hub* reads
    the named hub place's stops again even when its id is the one last
    written, for a place a rebuild has given more stops; without it, naming
    the same id keeps the stops kept then, since another place can inherit an
    id."""

    refresh_hub: bool = False

    pre_days: int = Field(ge=7, le=366)
    post_days: int | None = Field(ge=7, le=366)
    hub_place_id: str | None = Field(min_length=1, max_length=PLACE_ID_MAX_LEN)
    active: bool


class HubNow(BaseModel):
    """The place holding most of the hub's kept stops now, as the experiment
    screen reads it; place_id and name are None when none of them is in a
    place any more. hub_place_id is the place as last written, which a
    rebuild of the places can leave behind."""

    place_id: str | None
    name: str | None


class ExperimentOut(ExperimentIn):
    id: int
    created_at: datetime
    updated_at: datetime
    hub: HubNow | None = None


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


async def _routes_of(conn: asyncpg.Connection, ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    rows = await conn.fetch(
        "SELECT experiment_id, agency_id, route_code, role FROM experiment_routes "
        "WHERE experiment_id = ANY($1::int[]) ORDER BY experiment_id, role DESC, agency_id, route_code",
        ids,
    )
    out: dict[int, list[dict[str, Any]]] = {i: [] for i in ids}
    for r in rows:
        out[r["experiment_id"]].append({"agency_id": r["agency_id"], "route_code": r["route_code"], "role": r["role"]})
    return out


async def _write_members(conn: asyncpg.Connection, experiment_id: int, body: ExperimentIn, *, hub: bool) -> None:
    """Keep the routes and, when *hub*, the hub place's stops now, or 422
    naming an unknown operator or a hub place with no stop."""
    agencies = sorted({r.agency_id for r in body.routes})
    live = {
        r[0]
        for r in await conn.fetch(
            "SELECT agency_id FROM agencies WHERE agency_id = ANY($1::int[]) AND deleted_at IS NULL", agencies
        )
    }
    if missing := [a for a in agencies if a not in live]:
        raise HTTPException(status_code=422, detail=f"routes: unknown agencies {missing}")
    await conn.executemany(
        "INSERT INTO experiment_routes (experiment_id, agency_id, route_code, role) VALUES ($1, $2, $3, $4)",
        [(experiment_id, r.agency_id, r.route_code, r.role) for r in body.routes],
    )
    if hub and body.hub_place_id is not None and not await conn.fetch(_KEEP_HUB_SQL, experiment_id, body.hub_place_id):
        raise HTTPException(status_code=422, detail=f"hub_place_id: unknown place {body.hub_place_id}")


async def _insert_or_update(
    conn: asyncpg.Connection,
    body: ExperimentIn,
    experiment_id: int | None,
    before_hub: str | None = None,
    *,
    refresh_hub: bool = False,
) -> dict[str, Any]:
    """Write *body*. A replacement naming the hub as last written keeps the
    stops kept then: a rebuild of the places moves a place's id routinely, so
    re-reading the old id would refuse the edit or keep another place's
    stops. Only a new or cleared hub, or *refresh_hub*, reads the stops again.
    The result carries the hub as read now."""
    values = (
        body.name,
        body.start_date,
        body.end_date,
        body.pre_days,
        body.post_days,
        body.hub_place_id,
        body.active,
    )
    if experiment_id is None:
        row = await conn.fetchrow(
            "INSERT INTO experiments (name, start_date, end_date, pre_days, post_days, hub_place_id, active) "
            f"VALUES ($1, $2, $3, $4, $5, $6, $7) RETURNING {_COLUMNS}",
            *values,
        )
    else:
        row = await conn.fetchrow(
            "UPDATE experiments SET name = $2, start_date = $3, end_date = $4, pre_days = $5, post_days = $6, "
            f"hub_place_id = $7, active = $8, updated_at = now() WHERE id = $1 RETURNING {_COLUMNS}",
            experiment_id,
            *values,
        )
        await conn.execute("DELETE FROM experiment_routes WHERE experiment_id = $1", experiment_id)
    hub_changed = experiment_id is None or body.hub_place_id != before_hub or refresh_hub
    if experiment_id is not None and hub_changed:
        await conn.execute("DELETE FROM experiment_hub_stops WHERE experiment_id = $1", experiment_id)
    after = dict(row)
    await _write_members(conn, after["id"], body, hub=hub_changed)
    hub = None if body.hub_place_id is None else (await hubs_now(conn, [after["id"]]))[after["id"]]
    return {**after, "routes": [r.model_dump() for r in body.routes], "hub": hub}


@router.get("", response_model=list[ExperimentOut])
async def list_all(
    _admin: User = Depends(require_admin), conn: asyncpg.Connection = Depends(get_conn)
) -> list[dict[str, Any]]:
    """Every experiment, inactive ones included, oldest first, each with its
    hub as read now and its routes, a soft-deleted operator's among them so
    an admin can remove them."""
    rows = [dict(r) for r in await conn.fetch(f"SELECT {_COLUMNS} FROM experiments ORDER BY id")]
    routes = await _routes_of(conn, [r["id"] for r in rows])
    hubs = await hubs_now(conn, [r["id"] for r in rows if r["hub_place_id"] is not None])
    return [{**r, "routes": routes[r["id"]], "hub": hubs.get(r["id"])} for r in rows]


@router.post("", response_model=ExperimentOut, status_code=201)
async def create_experiment(
    body: ExperimentIn,
    request: Request,
    admin: User = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
) -> dict[str, Any]:
    csrf_guard(request)
    async with conn.transaction():
        # Serialises concurrent creates, so two cannot both pass the cap.
        await conn.execute("LOCK TABLE experiments IN SHARE ROW EXCLUSIVE MODE")
        if await conn.fetchval("SELECT count(*) FROM experiments") >= MAX_EXPERIMENTS:
            raise HTTPException(status_code=409, detail=f"at most {MAX_EXPERIMENTS} experiments")
        after = await _insert_or_update(conn, body, None)
        await record_admin_action(
            conn,
            actor_id=admin.user_id,
            action="experiment.create",
            target_type="experiment",
            target_id=after["id"],
            after=after,
            ip=_client_ip(request),
        )
    return after


@router.patch("/{experiment_id}", response_model=ExperimentOut)
async def replace_experiment(
    experiment_id: int,
    body: ExperimentReplace,
    request: Request,
    admin: User = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """Replace an experiment's whole definition: the body is the full definition, as for a create."""
    csrf_guard(request)
    async with conn.transaction():
        before = await conn.fetchrow(f"SELECT {_COLUMNS} FROM experiments WHERE id = $1 FOR UPDATE", experiment_id)
        if before is None:
            raise HTTPException(status_code=404, detail="unknown experiment")
        before_routes = (await _routes_of(conn, [experiment_id]))[experiment_id]
        after = await _insert_or_update(conn, body, experiment_id, before["hub_place_id"], refresh_hub=body.refresh_hub)
        kept = await conn.fetch(
            "SELECT agency_id, stop_id FROM experiment_hub_stops WHERE experiment_id = $1 ORDER BY 1, 2",
            experiment_id,
        )
        await record_admin_action(
            conn,
            actor_id=admin.user_id,
            action="experiment.update",
            target_type="experiment",
            target_id=experiment_id,
            before={**dict(before), "routes": before_routes},
            after={
                **after,
                "refresh_hub": body.refresh_hub,
                "hub_stops": [[r["agency_id"], r["stop_id"]] for r in kept],
            },
            ip=_client_ip(request),
        )
    return after


@router.delete("/{experiment_id}", status_code=204)
async def delete_experiment(
    experiment_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
) -> None:
    csrf_guard(request)
    async with conn.transaction():
        routes = (await _routes_of(conn, [experiment_id]))[experiment_id]
        before = await conn.fetchrow(f"DELETE FROM experiments WHERE id = $1 RETURNING {_COLUMNS}", experiment_id)
        if before is None:
            raise HTTPException(status_code=404, detail="unknown experiment")
        await record_admin_action(
            conn,
            actor_id=admin.user_id,
            action="experiment.delete",
            target_type="experiment",
            target_id=experiment_id,
            before={**dict(before), "routes": routes},
            ip=_client_ip(request),
        )
