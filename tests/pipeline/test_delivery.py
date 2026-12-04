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
from pipeline import flags
from pipeline.agg_registry import METHOD_VERSION
from pipeline.delivery import channels as ch
from pipeline.delivery.ledger import claim
from tests.fixtures.fake_smtp import install_fake_smtp
from tests.pipeline.test_digest_build import DAY, _EmptyChClient, _seed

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
    with patch("pipeline.digest.build.get_client", return_value=_EmptyChClient()):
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


def _digest(*to):
    gtfs_pipeline.cmd_digest(SimpleNamespace(day=DAY.isoformat(), locale="ja", to=list(to) or None))


def _sent(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT kind, period, scope, channel, snapshot_id FROM delivery_log ORDER BY channel")
        rows = cur.fetchall()
    pg_conn.rollback()
    return rows


def _emails(smtp):
    return [sent for server in smtp.instances for sent in server.sent]


def test_with_the_switch_off_nothing_is_sent_or_recorded(pg_conn, agency_id, slack, smtp, capsys, caplog):
    _seed(pg_conn, agency_id)
    with caplog.at_level(logging.WARNING):
        _digest("slack", "email")
    assert slack.posts == []
    assert smtp.instances == []
    assert _sent(pg_conn) == []
    assert capsys.readouterr().out == ""
    assert "scheduled_delivery_enabled is off" in caplog.text


def test_with_the_switch_off_stdout_still_prints(pg_conn, agency_id, slack, capsys):
    _seed(pg_conn, agency_id)
    _digest("stdout", "slack")
    assert "日次ダイジェスト 2026-04-02" in capsys.readouterr().out
    assert slack.posts == []


def test_the_digest_goes_to_slack_and_email_once_per_day(pg_conn, agency_id, switched_on, slack, smtp, capsys):
    _seed(pg_conn, agency_id)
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

    _digest("slack", "email")
    assert len(slack.posts) == 1
    assert len(_emails(smtp)) == 1


def test_a_failed_channel_exits_nonzero_and_only_it_is_retried(pg_conn, agency_id, switched_on, slack, smtp):
    _seed(pg_conn, agency_id)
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
    _seed(pg_conn, agency_id)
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
    _seed(pg_conn, agency_id)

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


async def _seed_month(agency_id):
    import asyncpg

    from tests.fixtures.route_dist import seed_route_dist_day

    conn = await asyncpg.connect(os.environ["DATABASE_URL"])
    try:
        for day in MONTH_DAYS:
            await seed_route_dist_day(conn, agency_id, "A", day, [0] * 10 + [400] * 15)
            await seed_route_dist_day(conn, agency_id, "B", day, [0] * 20 + [2000] * 5)
    finally:
        await conn.close()


def _council(month="2026-05"):
    gtfs_pipeline.cmd_deliver_council_report(SimpleNamespace(month=month, locale="ja", agency_id=[]))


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
