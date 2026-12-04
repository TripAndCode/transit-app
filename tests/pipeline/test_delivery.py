"""Scheduled delivery end to end through the CLI commands, against the test
database, with the transports faked: the switch, the once-per-period
ledger, failure handling, the monthly council report's stamp, and that no
credential or address ever reaches the logs."""

from __future__ import annotations

import asyncio
import io
import logging
import os
import threading
import zipfile
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError

import psycopg2
import pytest

import gtfs_pipeline
from api.range import jst_today
from pipeline import flags
from pipeline.agg_registry import METHOD_VERSION
from pipeline.delivery import channels as ch
from pipeline.delivery import council as delivery_council
from pipeline.delivery import run as delivery_run
from pipeline.delivery.ledger import claim
from tests.fixtures.digest import DAY, EmptyChClient, seed_digest_day
from tests.fixtures.fake_smtp import install_fake_smtp

TOKEN = "s3cretWebhookToken"
WEBHOOK = f"https://hooks.slack.com/services/T000/B000/{TOKEN}"
PASSWORD = "smtp-pa55word-xyz"
USERNAME = "mailer-account"
ADDRESSES = ["planner@city.example.test", "council@city.example.test"]


@pytest.fixture(autouse=True)
def _delivery_env(monkeypatch):
    monkeypatch.setenv(ch.SLACK_WEBHOOK_ENV, WEBHOOK)
    monkeypatch.setenv(ch.SMTP_HOST_ENV, "smtp.example.test")
    monkeypatch.setenv(ch.SMTP_FROM_ENV, "digest@example.test")
    monkeypatch.setenv(ch.SMTP_USERNAME_ENV, USERNAME)
    monkeypatch.setenv(ch.SMTP_PASSWORD_ENV, PASSWORD)
    monkeypatch.setenv(ch.DIGEST_TO_ENV, ",".join(ADDRESSES))
    monkeypatch.setenv(ch.COUNCIL_TO_ENV, ",".join(ADDRESSES))
    monkeypatch.delenv("SCHEDULED_DELIVERY_ENABLED", raising=False)
    flags.reset_cache()
    with patch("pipeline.digest.build.get_client", return_value=EmptyChClient()):
        yield
    flags.reset_cache()


@pytest.fixture
def switched_on(monkeypatch):
    monkeypatch.setenv("SCHEDULED_DELIVERY_ENABLED", "1")
    flags.reset_cache()


@pytest.fixture
def slack(monkeypatch):
    """The webhook POST, recorded; set ``.fail`` to make it answer an error."""
    state = SimpleNamespace(posts=[], fail=None)

    def post(url, payload):
        if state.fail is not None:
            raise state.fail
        state.posts.append((url, payload))

    monkeypatch.setattr(ch, "post_webhook", post)
    return state


@pytest.fixture
def smtp(monkeypatch):
    return install_fake_smtp(monkeypatch)


def _digest(*to, final=False):
    gtfs_pipeline.cmd_digest(SimpleNamespace(day=DAY.isoformat(), locale="ja", to=list(to) or None, final=final))


def _sent(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT kind, period, scope, channel, snapshot_id FROM delivery_log ORDER BY channel")
        rows = cur.fetchall()
    pg_conn.rollback()
    return rows


def _emails(smtp):
    return [sent for server in smtp.instances for sent in server.sent]


def test_with_the_switch_off_nothing_is_sent_or_recorded(pg_conn, agency_id, slack, smtp, capsys, caplog):
    seed_digest_day(pg_conn, agency_id)
    with caplog.at_level(logging.WARNING):
        _digest("slack", "email")
    assert slack.posts == []
    assert smtp.instances == []
    assert _sent(pg_conn) == []
    assert capsys.readouterr().out == ""
    assert "scheduled_delivery_enabled is off" in caplog.text


def test_with_the_switch_off_stdout_still_prints(pg_conn, agency_id, slack, capsys):
    seed_digest_day(pg_conn, agency_id)
    _digest("stdout", "slack")
    assert "日次ダイジェスト 2026-04-02" in capsys.readouterr().out
    assert slack.posts == []


def test_the_digest_goes_to_slack_and_email_once_per_day(pg_conn, agency_id, switched_on, slack, smtp, capsys):
    seed_digest_day(pg_conn, agency_id)
    _digest("slack", "email")
    assert capsys.readouterr().out == ""
    ((url, payload),) = slack.posts
    assert url == WEBHOOK
    assert "日次ダイジェスト 2026-04-02" in payload["text"]
    assert f"算出方法: {METHOD_VERSION}" in payload["text"]
    ((message, _sender, envelope),) = _emails(smtp)
    assert envelope == ADDRESSES
    assert message["Subject"] == "日次ダイジェスト 2026-04-02"
    assert "44372" in message.get_body(("plain",)).get_content()
    assert _sent(pg_conn) == [
        ("digest", "2026-04-02", "ja", "email", None),
        ("digest", "2026-04-02", "ja", "slack", None),
    ]

    with patch("pipeline.digest.build.build_digest") as build:
        _digest("slack", "email")
    build.assert_not_called()
    assert len(slack.posts) == 1
    assert len(_emails(smtp)) == 1


def _add_agency(pg_conn, name):
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url) VALUES (%s, %s) RETURNING agency_id",
            (name, f"http://example.com/{name}.pb"),
        )
        added = cur.fetchone()[0]
    pg_conn.commit()
    return added


def test_an_unsettled_day_is_not_sent_until_it_settles(pg_conn, agency_id, switched_on, slack, smtp, capsys, caplog):
    """One agency without the day's figures yet: printed, but neither sent
    nor recorded, so the run after it settles sends the real figures."""
    seed_digest_day(pg_conn, agency_id)
    late = _add_agency(pg_conn, "遅れ交通")
    with caplog.at_level(logging.ERROR), pytest.raises(SystemExit) as exited:
        _digest("stdout", "slack", "email")
    assert exited.value.code == 1
    assert "日次ダイジェスト 2026-04-02" in capsys.readouterr().out
    assert slack.posts == [] and smtp.instances == []
    assert _sent(pg_conn) == []
    assert "not settled" in caplog.text

    seed_digest_day(pg_conn, late)
    _digest("slack", "email")
    assert len(slack.posts) == 1 and len(_emails(smtp)) == 1
    assert [row[3] for row in _sent(pg_conn)] == ["email", "slack"]


def test_the_final_run_sends_an_unsettled_day_labelled(pg_conn, agency_id, switched_on, slack, smtp):
    """The day's last run sends what there is, so a feed that died is
    reported rather than silencing the digest: the agency without figures is
    named as such, and the day is recorded as sent."""
    seed_digest_day(pg_conn, agency_id)
    _add_agency(pg_conn, "止まった交通")
    with pytest.raises(SystemExit):
        _digest("slack", "email")
    assert slack.posts == [] and _sent(pg_conn) == []

    _digest("slack", "email", final=True)
    ((_url, payload),) = slack.posts
    assert "### 止まった交通\n2026-04-02 のデータなし" in payload["text"]
    ((message, _sender, _envelope),) = _emails(smtp)
    assert "2026-04-02 のデータなし" in message.get_body(("plain",)).get_content()
    assert [row[3] for row in _sent(pg_conn)] == ["email", "slack"]


def test_a_day_not_yet_over_is_not_sent(pg_conn, agency_id, switched_on, slack):
    seed_digest_day(pg_conn, agency_id, jst_today())
    with pytest.raises(SystemExit) as exited:
        gtfs_pipeline.cmd_digest(SimpleNamespace(day=jst_today().isoformat(), locale="ja", to=["slack"], final=True))
    assert exited.value.code == 1
    assert slack.posts == []
    assert _sent(pg_conn) == []


def test_a_failed_channel_exits_nonzero_and_only_it_is_retried(pg_conn, agency_id, switched_on, slack, smtp):
    seed_digest_day(pg_conn, agency_id)
    slack.fail = ch.DeliveryError("the webhook answered HTTP 500")
    with pytest.raises(SystemExit) as exited:
        _digest("slack", "email")
    assert exited.value.code == 1
    assert len(_emails(smtp)) == 1
    assert [row[3] for row in _sent(pg_conn)] == ["email"]

    slack.fail = None
    _digest("slack", "email")
    assert len(slack.posts) == 1
    assert len(_emails(smtp)) == 1
    assert [row[3] for row in _sent(pg_conn)] == ["email", "slack"]


def test_a_missing_setting_stops_before_anything_is_sent(pg_conn, agency_id, switched_on, slack, smtp, monkeypatch):
    seed_digest_day(pg_conn, agency_id)
    monkeypatch.delenv(ch.DIGEST_TO_ENV)
    with pytest.raises(SystemExit) as exited:
        _digest("slack", "email")
    assert exited.value.code == 2
    assert slack.posts == [] and smtp.instances == []


def test_no_credential_or_address_reaches_the_output(
    pg_conn, agency_id, switched_on, smtp, monkeypatch, capsys, caplog
):
    """Both channels fail the way real servers fail, carrying the webhook URL
    and the credentials in their own exception text."""
    seed_digest_day(pg_conn, agency_id)

    class _Opener:
        def open(self, request, timeout=None):
            raise HTTPError(request.full_url, 403, f"invalid_token {request.full_url}", {}, io.BytesIO(b""))

    monkeypatch.setattr(ch.urllib.request, "build_opener", lambda *handlers: _Opener())
    smtp.login_error = ch.smtplib.SMTPAuthenticationError(535, f"auth failed {USERNAME} {PASSWORD}".encode())
    with caplog.at_level(logging.DEBUG), pytest.raises(SystemExit) as exited:
        _digest("slack", "email")
    assert exited.value.code == 1
    out = capsys.readouterr()
    for secret in (TOKEN, "T000/B000", PASSWORD, USERNAME, *ADDRESSES):
        assert secret not in caplog.text
        assert secret not in out.out + out.err
    assert "HTTP 403" in caplog.text
    assert "535" in caplog.text


def test_a_second_run_waits_for_the_first_and_then_sends_nothing(pg_conn):
    """Two timer runs at once: the second blocks on the first's uncommitted
    claim and, once it commits, finds the message sent."""
    url = os.environ["DATABASE_URL"]
    first, second = psycopg2.connect(url), psycopg2.connect(url)
    outcome: list[bool] = []
    try:
        with claim(first, "digest", "2026-04-02", "ja", "slack") as mine:
            assert mine

            def run_second():
                with claim(second, "digest", "2026-04-02", "ja", "slack") as theirs:
                    outcome.append(theirs)

            thread = threading.Thread(target=run_second)
            thread.start()
            thread.join(0.5)
            assert thread.is_alive(), "the second run should wait on the first's claim"
        thread.join(5)
        assert outcome == [False]
    finally:
        first.close()
        second.close()


def test_a_failed_send_leaves_no_claim(pg_conn):
    with pytest.raises(RuntimeError), claim(pg_conn, "digest", "2026-04-02", "ja", "slack") as mine:
        assert mine
        raise RuntimeError("send failed")
    assert _sent(pg_conn) == []
    with claim(pg_conn, "digest", "2026-04-02", "ja", "slack") as mine:
        assert mine


# The monthly council report


MONTH_DAYS = [date(2026, 5, 14), date(2026, 5, 20)]


MONTH_LAST = date(2026, 5, 31)


async def _seed_month(agency_id, *, built_through: date | None = MONTH_LAST):
    """Two observed days in May, and the aggregates built through
    *built_through*, as analyze leaves them once each day is in."""
    import asyncpg

    from tests.fixtures.route_dist import seed_route_dist_day

    conn = await asyncpg.connect(os.environ["DATABASE_URL"])
    try:
        for day in MONTH_DAYS:
            await seed_route_dist_day(conn, agency_id, "A", day, [0] * 10 + [400] * 15)
            await seed_route_dist_day(conn, agency_id, "B", day, [0] * 20 + [2000] * 5)
        if built_through is not None:
            await _build_through(conn, agency_id, built_through)
    finally:
        await conn.close()


async def _build_through(conn, agency_id, day):
    await conn.execute(
        "INSERT INTO agg_route_daily (agency_id, date, route_code, service_type, avg_delay_sec, worst_delay_sec, "
        "trips_observed, samples, last_seen_at, sum_delay_sec) VALUES ($1, $2, 'A', '', 0, 0, 1, 1, now(), 0)",
        agency_id,
        day,
    )


def _council(month="2026-05", locale="ja"):
    gtfs_pipeline.cmd_deliver_council_report(SimpleNamespace(month=month, locale=locale, agency_id=[]))


def _workbook_text(content: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(content)) as book:
        return "".join(book.read(name).decode() for name in book.namelist() if name.endswith(".xml"))


def _snapshots(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT snapshot_id, created_by, method_version, params->>'from', params->>'to' FROM snapshots")
        rows = cur.fetchall()
    pg_conn.rollback()
    return rows


def test_the_council_report_is_off_with_the_switch(pg_conn, agency_id, ch_client, smtp):
    asyncio.run(_seed_month(agency_id))
    _council()
    assert smtp.instances == []
    assert _snapshots(pg_conn) == []


def test_the_monthly_report_carries_its_method_version_and_snapshot_id(
    pg_conn, agency_id, ch_client, switched_on, smtp
):
    asyncio.run(_seed_month(agency_id))
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO agencies (agency_name, feed_url) VALUES ('データなし交通', 'http://example.com/2.pb')")
    pg_conn.commit()
    _council()  # The agency with no observations in May gets no report and is no failure.

    ((snapshot_id, created_by, method_version, first, last),) = _snapshots(pg_conn)
    assert (created_by, method_version, first, last) == (None, METHOD_VERSION, "2026-05-01", "2026-05-31")
    ((message, _sender, envelope),) = _emails(smtp)
    assert envelope == ADDRESSES
    body = message.get_body(("plain",)).get_content()
    assert f"算出方法: {METHOD_VERSION}" in body
    assert snapshot_id in body
    assert "2026-05-01〜2026-05-31" in body
    (attachment,) = list(message.iter_attachments())
    assert attachment.get_filename() == f"council_summary_2026-05-01_2026-05-31_snapshot_{snapshot_id}.xlsx"
    workbook = _workbook_text(attachment.get_content())
    assert METHOD_VERSION in workbook
    assert snapshot_id in workbook
    assert _sent(pg_conn) == [("council_report", "2026-05", f"agency {agency_id} ja", "email", snapshot_id)]
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT actor_id FROM admin_audit WHERE action = 'snapshot.create' AND target_id = %s", (snapshot_id,)
        )
        assert cur.fetchall() == [(None,)]
    pg_conn.rollback()

    _council()
    assert len(_emails(smtp)) == 1
    assert len(_snapshots(pg_conn)) == 1


def test_a_retried_month_reuses_its_snapshot(pg_conn, agency_id, ch_client, switched_on, smtp):
    asyncio.run(_seed_month(agency_id))
    smtp.login_error = ch.smtplib.SMTPAuthenticationError(535, b"try later")
    with pytest.raises(SystemExit) as exited:
        _council()
    assert exited.value.code == 1
    assert _sent(pg_conn) == []

    smtp.login_error = None
    _council()
    ((snapshot_id, *_rest),) = _snapshots(pg_conn)
    sent = [m for m, _s, _e in _emails(smtp)]
    assert len(sent) == 1
    assert snapshot_id in sent[0].get_body(("plain",)).get_content()


def test_a_month_whose_aggregates_stop_short_is_neither_frozen_nor_sent(
    pg_conn, agency_id, ch_client, switched_on, smtp
):
    """A snapshot is frozen for good, so a month is reported only once the
    aggregates reach its last day."""
    asyncio.run(_seed_month(agency_id, built_through=date(2026, 5, 20)))
    with pytest.raises(SystemExit) as exited:
        _council()
    assert exited.value.code == 1
    assert _snapshots(pg_conn) == [] and _sent(pg_conn) == [] and smtp.instances == []

    async def settle():
        import asyncpg

        conn = await asyncpg.connect(os.environ["DATABASE_URL"])
        try:
            await _build_through(conn, agency_id, MONTH_LAST)
        finally:
            await conn.close()

    asyncio.run(settle())
    _council()
    assert len(_snapshots(pg_conn)) == 1 and len(_emails(smtp)) == 1


def test_a_month_not_yet_over_is_refused(pg_conn, agency_id, switched_on, smtp):
    with pytest.raises(SystemExit) as exited:
        _council(f"{jst_today():%Y-%m}")
    assert exited.value.code == 2
    assert _snapshots(pg_conn) == [] and smtp.instances == []


def test_each_language_sends_the_same_snapshot(pg_conn, agency_id, ch_client, switched_on, smtp):
    asyncio.run(_seed_month(agency_id))
    _council(locale="ja")
    _council(locale="en")
    ((snapshot_id, *_rest),) = _snapshots(pg_conn)
    bodies = [m.get_body(("plain",)).get_content() for m, _s, _e in _emails(smtp)]
    assert len(bodies) == 2
    assert all(snapshot_id in body for body in bodies)
    assert f"Method version: {METHOD_VERSION}" in bodies[1]


def test_two_runs_at_once_freeze_one_snapshot(pg_conn, agency_id, ch_client):
    asyncio.run(_seed_month(agency_id))

    async def both():
        return await asyncio.gather(
            *(
                delivery_council.render_council_report(
                    os.environ["DATABASE_URL"], agency_id, date(2026, 5, 1), MONTH_LAST, locale
                )
                for locale in ("ja", "en")
            )
        )

    first, second = asyncio.run(both())
    assert first.snapshot_id == second.snapshot_id
    assert len(_snapshots(pg_conn)) == 1


@pytest.mark.parametrize("stage", ["claim", "observations"])
def test_a_database_error_for_one_agency_leaves_the_others_sent(
    pg_conn, agency_id, ch_client, switched_on, smtp, monkeypatch, stage
):
    """The first agency's statement fails and leaves the connection's
    transaction aborted; the second agency's report still goes out."""
    second = _add_agency(pg_conn, "二番目交通")
    asyncio.run(_seed_month(agency_id))
    asyncio.run(_seed_month(second))
    module, name = (delivery_run, "claim") if stage == "claim" else (delivery_council, "has_observations")
    real = getattr(module, name)
    calls: list[int] = []

    def failing_once(conn, *args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            with conn.cursor() as cur:
                cur.execute("SELECT 1/0")
        return real(conn, *args, **kwargs)

    monkeypatch.setattr(module, name, failing_once)
    with pytest.raises(SystemExit) as exited:
        _council()
    assert exited.value.code == 1
    assert [row[2] for row in _sent(pg_conn)] == [f"agency {second} ja"]
    assert len(_emails(smtp)) == 1
