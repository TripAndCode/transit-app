"""Route report cards (pipeline.reports.report_card): a route's monthly A to F
grade with the figures behind it, and the agency's list of them.

Admins only: a grade is shown to admins until operators have had the
methodology's advance notice and right of reply (docs/methodology.md,
"Publication process"), as the feed-quality grade is.

A month is a calendar month every day of which has closed; the default is the
newest such month. Every figure is a feed-based estimate, stated with the
method stamp beside it (``definition``).

An admin issues a month's cards (``admin_router``): they are stored, and from
then on both reads serve them as issued, with ``issued`` saying when and under
which method, until the issue is withdrawn. A month not issued is computed
from the current aggregates, with ``issued`` None
(pipeline.reports.report_card_issue). The council report's list
(``/report-cards/council``) reads issued months only, and says so when the
month its period reaches is not issued.
"""

import csv
import io
from datetime import date
from typing import Literal
from zoneinfo import ZoneInfo

import asyncpg
from clickhouse_connect.driver.asyncclient import AsyncClient
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from api.admin_audit import record_admin_action
from api.csv_cells import inert
from api.deps import get_agency, get_ch, get_conn, get_locale
from api.middleware.ratelimit import DEFAULT_LIMIT, limiter
from api.range import clamp_range_ctx, last_closed_jst_day
from api.scope_applied import scope_applied
from api.security import User, csrf_guard, require_admin
from pipeline.data_sources import credit_line
from pipeline.reports.definition import DefinitionMeta, format_definition_csv_line
from pipeline.reports.report_card import (
    MIN_OBSERVATIONS,
    NotGradedReason,
    compute_report_cards,
    history_months,
    latest_closed_month,
    month_bounds,
)
from pipeline.reports.report_card_issue import (
    CouncilState,
    GradingRules,
    IssuedOut,
    IssueUnreadable,
    MonthCards,
    RouteCardOut,
    aggregates_built_through,
    card_out,
    council_cards,
    current_issue,
    earlier_month_cards,
    grade_counts,
    issue_state,
    live_sourced_days,
    month_cards,
    month_definition,
    month_label,
    store_issue,
    withdraw_issue,
)
from pipeline.route_grade import TRUANCY_CAP_PCT, TRUANCY_FAIL_PCT, Grade

router = APIRouter(prefix="/api/{agency_id}", tags=["report_cards"])

# Years 1900 to 2999: a card reads its month and the two before it, which
# must all be calendar dates.
_MONTH_PATTERN = r"^(19|2\d)\d{2}-(0[1-9]|1[0-2])$"


_NO_SCOPE = scope_applied()


class MonthGradeOut(BaseModel):
    """A month of a card's trend: its letter, or why it has none. ``no_data``
    covers a month the feed did not observe the route in, whether or not its
    timetable planned it."""

    month: str
    grade: Grade | None
    not_graded: NotGradedReason | None


class _ReportCardsMonth(BaseModel):
    """What both report-card responses state about the month they read.
    ``issued`` is the month's current issue, which the cards, rules and
    definition are then served from as issued; None when they are computed
    from the current aggregates."""

    month: str
    latest_month: str
    rules: GradingRules
    definition: DefinitionMeta
    issued: IssuedOut | None
    # A card reads its own month, none of the shared scope, so the scope bar
    # offers none of its conditions beside it.
    scope_applied: dict[str, bool] = _NO_SCOPE


class RouteReportCardResponse(_ReportCardsMonth):
    """``card`` is None when the feed observed the route on no day of the
    month and its timetable planned none. ``history`` is the month and the
    ones before it, oldest first."""

    card: RouteCardOut | None
    history: list[MonthGradeOut]


class ReportCardListResponse(_ReportCardsMonth):
    cards: list[RouteCardOut]


def _resolve_month(month: str | None) -> tuple[date, date]:
    """The month asked for and the newest closed one. A month with a day still
    open has no card yet: its grade would move as the days arrive."""
    latest = latest_closed_month(last_closed_jst_day())
    if month is None:
        return latest, latest
    asked = date(int(month[:4]), int(month[5:7]), 1)
    if asked > latest:
        raise HTTPException(
            status_code=422,
            detail={"code": "month_not_closed", "latest_month": month_label(latest)},
        )
    return asked, latest


def _unreadable(exc: IssueUnreadable) -> HTTPException:
    return HTTPException(status_code=422, detail={"code": "issue_unreadable", "issue_id": exc.issue_id})


async def _month_cards(
    conn: asyncpg.Connection, ch: AsyncClient, agency_id: int, month: date, *, route: str | None = None
) -> MonthCards:
    try:
        return await month_cards(conn, ch, agency_id, month, route=route)
    except IssueUnreadable as exc:
        raise _unreadable(exc) from exc


async def _earlier_cards(conn: asyncpg.Connection, agency_id: int, month: date, route: str) -> dict[str, RouteCardOut]:
    try:
        return await earlier_month_cards(conn, agency_id, month, route=route)
    except IssueUnreadable as exc:
        raise _unreadable(exc) from exc


@router.get("/routes/{route}/report-card", response_model=RouteReportCardResponse)
@limiter.limit(DEFAULT_LIMIT)
async def route_report_card(
    request: Request,
    route: str,
    month: str | None = Query(default=None, pattern=_MONTH_PATTERN, description="YYYY-MM; unset, the newest closed."),
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
    _admin: User = Depends(require_admin),
) -> RouteReportCardResponse:
    """One route's card for a closed calendar month, with its letter over the
    months before it."""
    asked, latest = _resolve_month(month)
    shown = await _month_cards(conn, ch, agency_id, asked, route=route)
    history = []
    for each in history_months(asked):
        cards = shown.cards if each == asked else await _earlier_cards(conn, agency_id, each, route)
        found = cards.get(route)
        history.append(
            MonthGradeOut(
                month=month_label(each),
                grade=None if found is None else found.grade,
                not_graded="no_data" if found is None else found.not_graded,
            )
        )
    return RouteReportCardResponse(
        month=month_label(asked),
        latest_month=month_label(latest),
        card=shown.cards.get(route),
        history=history,
        rules=shown.rules,
        definition=shown.definition,
        issued=shown.issued,
    )


_CSV_COLUMNS = [
    "系統コード",
    "月",
    "運行頻度",
    "評価",
    "評価なしの理由",
    "定時率(%)",
    "定時率下限(%)",
    "定時率上限(%)",
    "早発率(%)",
    "超過待ち時間(分)",
    "団子運転率(%)",
    "運行率(%)",
    "観測数",
    "観測便数",
    "計画便数",
    "観測率(%)",
    "欠けている値",
]

_FREQUENCY_CSV = {"high": "高頻度", "low": "低頻度"}


def _cell(value: float | int | None) -> str | float | int:
    return "" if value is None else value


def _csv_row(card: RouteCardOut) -> list:
    figures = {s.metric: s.value for s in card.subscores}
    return [
        inert(card.route_code),
        card.month,
        _FREQUENCY_CSV[card.frequency],
        card.grade or "",
        card.not_graded or "",
        _cell(figures["on_time_pct"]),
        _cell(card.on_time_ci_low),
        _cell(card.on_time_ci_high),
        _cell(figures["early_pct"]),
        _cell(figures["ewt_min"]),
        _cell(figures["bunching_pct"]),
        _cell(figures["service_delivered_pct"]),
        card.observations,
        _cell(card.trips_observed),
        _cell(card.planned_trips),
        _cell(card.coverage_pct),
        inert("; ".join(f"{m.metric}={m.reason}" for m in card.missing)),
    ]


def _grading_line() -> str:
    return (
        "評価基準: 高頻度系統は超過待ち時間と団子運転率の悪い方、低頻度系統は定時率（業界標準）と早発率の悪い方。"
        f"運行率{TRUANCY_CAP_PCT:g}%未満はD以下、{TRUANCY_FAIL_PCT:g}%未満はF。"
        f"観測{MIN_OBSERVATIONS}件未満と比較可能性の条件を満たさない系統は評価なし"
    )


_JST = ZoneInfo("Asia/Tokyo")


def _issue_line(issued: IssuedOut | None) -> str:
    if issued is None:
        return "未発行: 現在の集計から計算した評価"
    line = f"発行日: {issued.issued_at.astimezone(_JST).date().isoformat()}（算出方法 {issued.method_version}）"
    if issued.live_sourced_days > 0:
        line += f"。発行時点で観測の大半がライブの経路だった日 {issued.live_sourced_days}日間"
    return line


def _csv_response(response: ReportCardListResponse, credit: str | None) -> StreamingResponse:
    buf = io.StringIO()
    buf.write("﻿")  # BOM, so Excel reads the file as UTF-8
    w = csv.writer(buf)
    w.writerow([format_definition_csv_line(response.definition)])
    w.writerow([_grading_line()])
    w.writerow([_issue_line(response.issued)])
    if credit is not None:
        w.writerow([credit])
    w.writerow(_CSV_COLUMNS)
    w.writerows(_csv_row(card) for card in response.cards)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="report_cards_{response.month}.csv"'},
    )


@router.get("/report-cards", response_model=ReportCardListResponse)
@limiter.limit(DEFAULT_LIMIT)
async def report_cards(
    request: Request,
    month: str | None = Query(default=None, pattern=_MONTH_PATTERN, description="YYYY-MM; unset, the newest closed."),
    format: Literal["json", "csv"] | None = Query(default=None),
    lang: Literal["ja", "en"] | None = Query(
        default=None, description="format=csv only: the language of the data-source credit; unset, Accept-Language."
    ),
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
    _admin: User = Depends(require_admin),
) -> ReportCardListResponse | StreamingResponse:
    """Every route's card for a closed calendar month, one row per route: its
    letter or why it has none, and its figures. ``format=csv`` writes them with
    the reports' definition preamble."""
    if lang is not None and format != "csv":
        raise HTTPException(status_code=400, detail="lang only applies to format=csv")
    asked, latest = _resolve_month(month)
    read = await _month_cards(conn, ch, agency_id, asked)
    response = ReportCardListResponse(
        month=month_label(asked),
        latest_month=month_label(latest),
        cards=list(read.cards.values()),
        rules=read.rules,
        definition=read.definition,
        issued=read.issued,
    )
    if format == "csv":
        locale = lang or get_locale(request)
        feed_url = await conn.fetchval("SELECT feed_url FROM agencies WHERE agency_id = $1", agency_id)
        return _csv_response(response, credit_line(feed_url, locale))
    return response


class CouncilReportCardsResponse(BaseModel):
    """The route cards the council report lists beside its period, from one
    issued month (pipeline.reports.report_card_issue.council_month). ``state``
    ``issued``: ``month`` is that month, served as issued, with its stored
    cards, definition and rules. ``not_issued``: no closed month the period
    reaches has a current issue, and ``month`` is the newest of them.
    ``no_closed_month``: the period reaches no closed month, and ``month`` is
    None. ``issued``, ``definition`` and ``rules`` are None, and ``cards``
    empty, unless the state is ``issued``."""

    state: CouncilState
    month: str | None
    issued: IssuedOut | None
    cards: list[RouteCardOut]
    definition: DefinitionMeta | None
    rules: GradingRules | None


@router.get("/report-cards/council", response_model=CouncilReportCardsResponse)
@limiter.limit(DEFAULT_LIMIT)
async def council_report_cards(
    request: Request,
    from_: str | None = Query(default=None, alias="from", description="YYYY-MM-DD, the council report's start."),
    to: str | None = Query(default=None, description="YYYY-MM-DD, the council report's end."),
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
    _admin: User = Depends(require_admin),
) -> CouncilReportCardsResponse:
    """Every route's card for the council report over ``from`` to ``to``,
    resolved as the report resolves its period, from the newest closed month
    the period reaches that is issued. A month not issued is never computed
    here: the council report lists issued grades only."""
    period = clamp_range_ctx(from_=from_, to=to)
    latest = latest_closed_month(last_closed_jst_day())
    try:
        picked, read = await council_cards(conn, agency_id, period.from_date, period.to_date, latest)
    except IssueUnreadable as exc:
        raise _unreadable(exc) from exc
    return CouncilReportCardsResponse(
        state=picked.state,
        month=None if picked.month is None else month_label(picked.month),
        issued=None if read is None else read.issued,
        cards=[] if read is None else list(read.cards.values()),
        definition=None if read is None else read.definition,
        rules=None if read is None else read.rules,
    )


admin_router = APIRouter(prefix="/api/admin/agencies/{agency_id}/report-card-issues", tags=["admin"])


class IssueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: str = Field(pattern=_MONTH_PATTERN, description="YYYY-MM, a closed month.")
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("note")
    @classmethod
    def _blank_is_none(cls, v: str | None) -> str | None:
        return (v.strip() or None) if v is not None else None


class IssueCreated(IssuedOut):
    """The issue stored: its month, how many routes' cards it holds and how
    many carry each letter (``not_graded`` counting those with none)."""

    month: str
    route_count: int
    grade_counts: dict[str, int]


class WithdrawRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(max_length=2000)

    @field_validator("reason")
    @classmethod
    def _reason_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("reason must not be blank")
        return v.strip()


class WithdrawnOut(BaseModel):
    issue_id: int
    month: str
    withdrawn_at: AwareDatetime


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _already_issued(issued: IssuedOut | None) -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={"code": "already_issued", "issued": None if issued is None else issued.model_dump(mode="json")},
    )


@admin_router.post("", response_model=IssueCreated, status_code=201)
async def issue_report_cards(
    body: IssueRequest,
    request: Request,
    agency_id: int = Depends(get_agency),
    admin: User = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
) -> IssueCreated:
    """Store a closed month's cards as issued: both reads then serve them, not
    a computation from the current aggregates, until the issue is withdrawn.

    422 ``month_not_closed`` for a month with a day still open; 409
    ``aggregates_behind`` while the route aggregates do not yet reach the
    month's last day, which would issue a month missing its last days; 409
    ``already_issued`` while the month has a current issue, which is never
    replaced in place."""
    csrf_guard(request)
    asked, _ = _resolve_month(body.month)
    existing = await current_issue(conn, agency_id, asked)
    if existing is not None:
        raise _already_issued(existing)
    _, last = month_bounds(asked)
    built_through = await aggregates_built_through(conn, agency_id)
    if built_through is None or built_through < last:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "aggregates_behind",
                "built_through": None if built_through is None else built_through.isoformat(),
                "month_end": last.isoformat(),
            },
        )
    definition = await month_definition(conn, ch, agency_id, asked)
    cards = [card_out(card) for card in (await compute_report_cards(agency_id, asked, conn)).values()]
    live_sourced = await live_sourced_days(conn, agency_id, asked)
    counts = grade_counts(cards)
    try:
        async with conn.transaction():
            issued = await store_issue(
                conn,
                agency_id=agency_id,
                month=asked,
                issued_by=admin.user_id,
                definition=definition,
                cards=cards,
                live_sourced=live_sourced,
                note=body.note,
            )
            await record_admin_action(
                conn,
                actor_id=admin.user_id,
                action="report_card.issue",
                target_type="report_card_issue",
                target_id=issued.issue_id,
                after={
                    "issue_id": issued.issue_id,
                    "agency_id": agency_id,
                    "month": month_label(asked),
                    "method_version": issued.method_version,
                    "route_count": len(cards),
                    "grade_counts": counts,
                    "live_sourced_days": live_sourced,
                    "note": body.note,
                },
                ip=_client_ip(request),
            )
    except asyncpg.UniqueViolationError:
        raise _already_issued(await current_issue(conn, agency_id, asked)) from None
    return IssueCreated(**issued.model_dump(), month=month_label(asked), route_count=len(cards), grade_counts=counts)


@admin_router.post("/{issue_id}/withdraw", response_model=WithdrawnOut)
async def withdraw_report_card_issue(
    agency_id: int,
    issue_id: int,
    body: WithdrawRequest,
    request: Request,
    admin: User = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
) -> WithdrawnOut:
    """Withdraw an issue, for the reason given: its month is computed from the
    current aggregates again and can be issued anew. The issue and its cards
    are kept. Reached for a removed agency too, whose issues outlive it.

    404 ``issue_not_found`` when the agency has no such issue; 409
    ``already_withdrawn`` when it is withdrawn already."""
    csrf_guard(request)
    async with conn.transaction():
        withdrawn = await withdraw_issue(
            conn, agency_id=agency_id, issue_id=issue_id, withdrawn_by=admin.user_id, reason=body.reason
        )
        if withdrawn is None:
            if await issue_state(conn, agency_id, issue_id) is None:
                raise HTTPException(status_code=404, detail={"code": "issue_not_found"})
            raise HTTPException(status_code=409, detail={"code": "already_withdrawn"})
        await record_admin_action(
            conn,
            actor_id=admin.user_id,
            action="report_card.withdraw",
            target_type="report_card_issue",
            target_id=issue_id,
            before={"withdrawn_at": None},
            after={
                "issue_id": issue_id,
                "agency_id": agency_id,
                "month": month_label(withdrawn.month),
                "withdrawn_at": withdrawn.withdrawn_at.isoformat(),
            },
            reason=body.reason,
            ip=_client_ip(request),
        )
    return WithdrawnOut(issue_id=issue_id, month=month_label(withdrawn.month), withdrawn_at=withdrawn.withdrawn_at)
