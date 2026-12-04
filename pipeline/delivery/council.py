"""The monthly council report as a delivery: the previous calendar month's
council summary for one agency, frozen as a snapshot and written as the
workbook that snapshot's export writes.

The figures come from the council report screen's own code through the
snapshot create (``api.routers.snapshots.store_snapshot``), so the attached
workbook, the snapshot's link and its export all hold the same numbers, and
each carries the method version and the snapshot id. A retry for a month
whose snapshot this job already took reuses it rather than freezing a second
one.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, timedelta

from pipeline.delivery.channels import Attachment
from pipeline.freshness import aggregates_built_through
from pipeline.reports.definition import VALUE_BASIS, value_basis_text

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

_COPY: dict[tuple[str, str], str] = {
    ("snapshot_title", "ja"): "月次配信 {period}",
    ("snapshot_title", "en"): "Monthly delivery {period}",
    ("subject", "ja"): "協議会向けサマリー {period}: {agency}",
    ("subject", "en"): "Council summary {period}: {agency}",
    ("intro", "ja"): "{agency} の {first}〜{last}（日本時間）の協議会向けサマリーを添付します。",
    ("intro", "en"): "Attached is the council summary for {agency}, {first} to {last} (Japan time).",
    ("method", "ja"): "算出方法: {method}",
    ("method", "en"): "Method version: {method}",
    ("snapshot", "ja"): "スナップショット: {snapshot_id}",
    ("snapshot", "en"): "Snapshot: {snapshot_id}",
    ("link", "ja"): "固定リンク: {url}",
    ("link", "en"): "Permanent link: {url}",
    (
        "definitions",
        "ja",
    ): "各数値の定義・期間・観測数は、添付ファイルの各シートの見出しと「definitions」シートにあります。",
    ("definitions", "en"): (
        "Each figure's definition, period and number of observations are in the attached file's sheet headers "
        "and its definitions sheet."
    ),
    ("basis", "ja"): "数値の根拠: {value_basis}",
    ("basis", "en"): "Basis: the figures are {value_basis}.",
    ("footer", "ja"): "このメールは、このサイトの定期配信の設定により自動で送信されています。",
    ("footer", "en"): "This message is sent automatically by this site's scheduled delivery.",
}


class CouncilReportError(RuntimeError):
    """The month's report could not be made. The message carries no setting."""


@dataclass(frozen=True)
class CouncilReport:
    agency_id: int
    snapshot_id: str
    subject: str
    body: str
    attachment: Attachment


def _t(key: str, locale: str, **values: object) -> str:
    return _COPY[(key, "en" if locale == "en" else "ja")].format(**values)


def previous_month(today: date) -> tuple[date, date]:
    """The first and last day of the calendar month before *today*'s."""
    last = today.replace(day=1) - timedelta(days=1)
    return last.replace(day=1), last


def month_bounds(text: str) -> tuple[date, date]:
    """The first and last day of the month ``YYYY-MM``."""
    first = date.fromisoformat(f"{text}-01")
    following = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    return first, following - timedelta(days=1)


def snapshot_title(first: date, locale: str) -> str:
    return _t("snapshot_title", locale, period=f"{first:%Y-%m}")


def _link(snapshot_id: str) -> str | None:
    """The snapshot's page on this site, when the site has a public https
    address; a local address would mean nothing to the reader."""
    base = (os.environ.get("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    return f"{base}/s/{snapshot_id}" if base.startswith("https://") else None


def message_body(*, agency: str, first: date, last: date, method: str, snapshot_id: str, locale: str) -> str:
    lang = "en" if locale == "en" else "ja"
    lines = [
        _t("intro", lang, agency=agency, first=first.isoformat(), last=last.isoformat()),
        "",
        _t("method", lang, method=method),
        _t("snapshot", lang, snapshot_id=snapshot_id),
    ]
    link = _link(snapshot_id)
    if link is not None:
        lines.append(_t("link", lang, url=link))
    lines += [
        "",
        _t("definitions", lang),
        _t("basis", lang, value_basis=value_basis_text(VALUE_BASIS, lang)),
        "",
        _t("footer", lang),
    ]
    return "\n".join(lines) + "\n"


_OBSERVED_SQL = """
    SELECT EXISTS (
        SELECT 1 FROM agg_route_daily_dist
        WHERE agency_id = %s AND date BETWEEN %s AND %s AND samples > 0
    )
"""


def has_observations(conn, agency_id: int, first: date, last: date) -> bool:
    """Whether the agency's aggregates hold any stop event in the month. A
    month without one would freeze and mail a report of blanks, so it is left
    unsent, and sent by a later run once its days are ingested."""
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute(_OBSERVED_SQL, (agency_id, first, last))
        found = bool(cur.fetchone()[0])
    conn.rollback()
    return found


def aggregates_reach(conn, agency_id: int, last: date) -> bool:
    """Whether the agency's aggregates are built through *last*, the month's
    last day. A snapshot is frozen for good, so one taken before then would
    hold the month without its last days."""
    conn.rollback()
    built_through = aggregates_built_through(conn, agency_id)
    conn.rollback()
    return built_through is not None and built_through >= last


# The job's snapshots are found by every language's title, since each holds
# the report in both languages whichever language's run froze it.
_EXISTING_SQL = """
    SELECT snapshot_id FROM snapshots
    WHERE screen = 'council_report' AND agency_id = $1 AND created_by IS NULL AND title = ANY($2::text[])
      AND params->>'from' = $3 AND params->>'to' = $4
    ORDER BY created_at DESC
    LIMIT 1
"""


async def render_council_report(db_url: str, agency_id: int, first: date, last: date, locale: str) -> CouncilReport:
    """Freeze (or reuse) the month's council report snapshot for *agency_id*
    and write it as a workbook in *locale*. Raises
    :class:`CouncilReportError` for anything the report screen would refuse."""
    import asyncpg
    from fastapi import HTTPException

    from api.clickhouse import get_ch_client
    from api.deps import PG_SESSION_SETTINGS
    from api.office_files import workbook_bytes
    from api.routers.snapshots import SnapshotCreate, SnapshotQuery, snapshot_council_document, store_snapshot
    from pipeline import retained_reads

    titles = [snapshot_title(first, lang) for lang in ("ja", "en")]
    conn = await asyncpg.connect(db_url, server_settings=PG_SESSION_SETTINGS)
    try:
        ch = await get_ch_client()
        try:
            # One run at a time per agency and month finds or freezes the
            # snapshot, so two runs at once freeze one between them.
            async with conn.transaction():
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtext($1))", f"council_report:{agency_id}:{first:%Y-%m}"
                )
                snapshot_id = await conn.fetchval(_EXISTING_SQL, agency_id, titles, first.isoformat(), last.isoformat())
                if snapshot_id is None:
                    query = SnapshotQuery.model_validate({"from": first.isoformat(), "to": last.isoformat()})
                    with retained_reads.recording() as reads:
                        created = await store_snapshot(
                            SnapshotCreate(
                                screen="council_report",
                                agency_id=agency_id,
                                query=query,
                                title=snapshot_title(first, locale),
                            ),
                            conn=conn,
                            ch=ch,
                            created_by=None,
                        )
                    await reads.verify(conn)
                    snapshot_id = created.snapshot_id
            document = await snapshot_council_document(conn, snapshot_id, locale)
            row = await conn.fetchrow(
                "SELECT agency_name, method_version FROM snapshots WHERE snapshot_id = $1", snapshot_id
            )
        except HTTPException as exc:
            raise CouncilReportError(
                f"the council report for agency {agency_id} was refused (HTTP {exc.status_code}: {exc.detail})"
            ) from None
        except retained_reads.RangeNotRetained as exc:
            raise CouncilReportError(f"the council report for agency {agency_id} was refused: {exc}") from None
        finally:
            await ch.close()
    finally:
        await conn.close()

    period = f"{first:%Y-%m}"
    return CouncilReport(
        agency_id=agency_id,
        snapshot_id=snapshot_id,
        subject=_t("subject", locale, period=period, agency=row["agency_name"]),
        body=message_body(
            agency=row["agency_name"],
            first=first,
            last=last,
            method=row["method_version"],
            snapshot_id=snapshot_id,
            locale=locale,
        ),
        attachment=Attachment(f"{document.file_stem}.xlsx", XLSX_TYPE, workbook_bytes(document)),
    )
