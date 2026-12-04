"""The delivery transports: the webhook host pin, the webhook POST itself
against a local HTTP server, and SMTP against a fake server class. Nothing
here reaches the network beyond 127.0.0.1."""

from __future__ import annotations

import json
import smtplib
import threading
import time
from collections.abc import Iterator
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from pipeline.delivery import channels as ch
from tests.fixtures.fake_smtp import FakeSMTP, FakeSMTPSSL, install_fake_smtp

WEBHOOK = "https://hooks.slack.com/services/T000/B000/s3cretWebhookToken"
PASSWORD = "smtp-pa55word-xyz"


@pytest.mark.parametrize(
    "url",
    [
        "http://hooks.slack.com/services/T000/B000/x",
        "https://hooks.slack.com.evil.test/services/T000/B000/x",
        "https://evil.test/hooks.slack.com/services/x",
        "https://user:pw@hooks.slack.com/services/T000/B000/x",
        "https://hooks.slack.com:8443/services/T000/B000/x",
        "https://hooks.slack.com/",
        "https://hooks.slack.com:notaport/x",
        "hooks.slack.com/services/T000/B000/x",
    ],
)
def test_only_an_https_slack_webhook_is_accepted(url):
    with pytest.raises(ch.DeliveryConfigError) as raised:
        ch.validate_slack_webhook_url(url)
    for part in ("T000", "evil", "user:pw", "8443", "notaport"):
        assert part not in str(raised.value)


@pytest.mark.parametrize("url", [WEBHOOK, "https://hooks.slack.com:443/services/T000/B000/x"])
def test_a_slack_webhook_url_is_accepted(url):
    ch.validate_slack_webhook_url(url)


def test_a_refused_webhook_url_is_never_posted_to(monkeypatch):
    posted: list = []
    monkeypatch.setattr(ch, "post_webhook", lambda url, payload: posted.append(url))
    with pytest.raises(ch.DeliveryConfigError):
        ch.send_slack(ch.SlackConfig("https://example.test/services/T000/B000/x"), "text")
    assert posted == []


def test_feed_text_cannot_mention_the_whole_workspace(monkeypatch):
    posted: list = []
    monkeypatch.setattr(ch, "post_webhook", lambda url, payload: posted.append(payload))
    ch.send_slack(ch.SlackConfig(WEBHOOK), "route <!channel> & <https://evil.test|click>")
    assert posted == [{"text": "route &lt;!channel&gt; &amp; &lt;https://evil.test|click&gt;"}]


class _Server:
    def __init__(self, handler: type[BaseHTTPRequestHandler]) -> None:
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.httpd.daemon_threads = True
        self.received: list[bytes] = []
        self.httpd.received = self.received  # type: ignore[attr-defined]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}/services/T000/B000/s3cretWebhookToken"

    def __enter__(self) -> _Server:
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def _handler(status: int, body: bytes = b"ok", *, delay: float = 0.0, location: str | None = None):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            self.server.received.append(self.rfile.read(length))  # type: ignore[attr-defined]
            time.sleep(delay)
            self.send_response(status)
            if location:
                self.send_header("Location", location)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass

        do_GET = do_POST

        def log_message(self, *args) -> None:
            pass

    return Handler


def test_the_webhook_receives_the_payload_as_json():
    with _Server(_handler(200)) as server:
        ch.post_webhook(server.url, {"text": "日次ダイジェスト"})
    assert [json.loads(b) for b in server.received] == [{"text": "日次ダイジェスト"}]


def test_an_error_status_fails_without_the_url_in_the_message():
    with _Server(_handler(500, b"invalid_token")) as server:
        with pytest.raises(ch.DeliveryError) as raised:
            ch.post_webhook(server.url, {"text": "x"})
    assert "HTTP 500" in str(raised.value)
    assert "s3cretWebhookToken" not in str(raised.value)
    assert "127.0.0.1" not in str(raised.value)


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_a_redirect_is_not_followed(status):
    with _Server(_handler(200)) as elsewhere:
        with _Server(_handler(status, b"", location=elsewhere.url)) as server:
            with pytest.raises(ch.DeliveryError):
                ch.post_webhook(server.url, {"text": "x"})
    assert len(server.received) == 1
    assert elsewhere.received == []


def test_a_slow_webhook_times_out(monkeypatch):
    monkeypatch.setattr(ch, "SEND_TIMEOUT_SEC", 0.3)
    with _Server(_handler(200, delay=2.0)) as server:
        started = time.monotonic()
        with pytest.raises(ch.DeliveryError) as raised:
            ch.post_webhook(server.url, {"text": "x"})
    assert time.monotonic() - started < 1.5
    assert "s3cretWebhookToken" not in str(raised.value)


def test_an_unreachable_webhook_fails_without_the_url():
    with pytest.raises(ch.DeliveryError) as raised:
        ch.post_webhook("http://127.0.0.1:9/services/T000/B000/s3cretWebhookToken", {"text": "x"})
    assert "s3cretWebhookToken" not in str(raised.value)


def test_only_the_response_cap_is_read(monkeypatch):
    monkeypatch.setattr(ch, "MAX_RESPONSE_BYTES", 16)
    with _Server(_handler(200, b"x" * 4096)) as server:
        ch.post_webhook(server.url, {"text": "x"})


# SMTP


@pytest.fixture
def fake_smtp(monkeypatch) -> Iterator[type[FakeSMTP]]:
    yield install_fake_smtp(monkeypatch)


def _config(security="starttls") -> ch.SmtpConfig:
    return ch.SmtpConfig("smtp.example.test", 587, security, "digest@example.test", "user", PASSWORD)


def _message(config=None) -> EmailMessage:
    return ch.build_email(config or _config(), "subject", "body")


def test_starttls_comes_before_the_login(fake_smtp):
    ch.send_email(_config(), ["a@example.test"], _message())
    (server,) = fake_smtp.instances
    assert server.calls.index("starttls") < server.calls.index("login") < server.calls.index("send")
    assert server.timeout == ch.SEND_TIMEOUT_SEC


def test_ssl_connects_with_tls_from_the_start(fake_smtp):
    ch.send_email(_config("ssl"), ["a@example.test"], _message())
    (server,) = fake_smtp.instances
    assert isinstance(server, FakeSMTPSSL)
    assert server.context is not None
    assert "starttls" not in server.calls


def test_a_server_without_starttls_never_gets_the_message(fake_smtp):
    fake_smtp.starttls_supported = False
    with pytest.raises(ch.DeliveryError):
        ch.send_email(_config(), ["a@example.test"], _message())
    (server,) = fake_smtp.instances
    assert "login" not in server.calls and "send" not in server.calls


def test_a_refused_login_names_no_credential(fake_smtp):
    fake_smtp.login_error = smtplib.SMTPAuthenticationError(535, f"bad credentials for user / {PASSWORD}".encode())
    with pytest.raises(ch.DeliveryError) as raised:
        ch.send_email(_config(), ["a@example.test"], _message())
    assert "535" in str(raised.value)
    assert PASSWORD not in str(raised.value)


def test_recipients_travel_in_the_envelope_only(fake_smtp):
    config = _config()
    to = ["a@example.test", "b@example.test"]
    attachment = ch.Attachment("report.xlsx", "application/vnd.ms-excel", b"PK\x03\x04")
    ch.send_email(config, to, ch.build_email(config, "件名\r\nBcc: x@evil.test", "本文", [attachment]))
    ((message, sender, envelope),) = fake_smtp.instances[0].sent
    assert envelope == to
    assert sender == "digest@example.test"
    assert "a@example.test" not in message.as_string()
    assert message["Subject"] == "件名 Bcc: x@evil.test"
    assert message["Bcc"] is None
    assert message.get_body(("plain",)).get_content().strip() == "本文"
    (part,) = list(message.iter_attachments())
    assert part.get_filename() == "report.xlsx"
    assert part.get_content() == b"PK\x03\x04"


def test_some_refused_recipients_are_counted_not_failed(fake_smtp):
    fake_smtp.refuse = {"b@example.test": (550, b"no such user")}
    assert ch.send_email(_config(), ["a@example.test", "b@example.test"], _message()) == 1


def test_smtp_settings_come_from_the_environment():
    env = {
        ch.SMTP_HOST_ENV: "smtp.example.test",
        ch.SMTP_FROM_ENV: "digest@example.test",
        ch.SMTP_SECURITY_ENV: "ssl",
        ch.SMTP_USERNAME_ENV: "user",
        ch.SMTP_PASSWORD_ENV: PASSWORD,
    }
    config = ch.smtp_config(env)
    assert (config.host, config.port, config.security, config.password) == ("smtp.example.test", 465, "ssl", PASSWORD)
    assert PASSWORD not in repr(config)
    assert ch.smtp_config({**env, ch.SMTP_SECURITY_ENV: ""}).port == 587


@pytest.mark.parametrize(
    "env, named",
    [
        ({}, ch.SMTP_HOST_ENV),
        ({ch.SMTP_HOST_ENV: "h"}, ch.SMTP_FROM_ENV),
        ({ch.SMTP_HOST_ENV: "h", ch.SMTP_FROM_ENV: "a@b.test", ch.SMTP_SECURITY_ENV: "none"}, ch.SMTP_SECURITY_ENV),
        ({ch.SMTP_HOST_ENV: "h", ch.SMTP_FROM_ENV: "a@b.test", ch.SMTP_PASSWORD_ENV: PASSWORD}, ch.SMTP_USERNAME_ENV),
    ],
)
def test_a_missing_smtp_setting_is_named_without_its_value(env, named):
    with pytest.raises(ch.DeliveryConfigError) as raised:
        ch.smtp_config(env)
    assert named in str(raised.value)
    assert PASSWORD not in str(raised.value)


def test_an_address_list_names_counts_never_addresses():
    assert ch.recipients("TO", {"TO": " a@example.test, b@example.test ,"}) == ["a@example.test", "b@example.test"]
    with pytest.raises(ch.DeliveryConfigError) as raised:
        ch.recipients("TO", {"TO": "a@example.test, not-an-address"})
    assert "1 of 2" in str(raised.value)
    assert "not-an-address" not in str(raised.value)
    with pytest.raises(ch.DeliveryConfigError):
        ch.recipients("TO", {})


def test_the_webhook_setting_is_validated_when_read():
    with pytest.raises(ch.DeliveryConfigError):
        ch.slack_config({ch.SLACK_WEBHOOK_ENV: "https://example.test/x"})
    assert ch.slack_config({ch.SLACK_WEBHOOK_ENV: WEBHOOK}).webhook_url == WEBHOOK
    assert "s3cret" not in repr(ch.slack_config({ch.SLACK_WEBHOOK_ENV: WEBHOOK}))
