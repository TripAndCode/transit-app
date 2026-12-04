"""The two delivery transports, a Slack incoming webhook and SMTP, and their
settings.

Every setting comes from the environment. A webhook URL carries its
credential in its path, and an address list is personal data, so neither a
URL, an address nor a password ever reaches an exception message or a log
line: errors name the setting's variable, the exception's type and the
server's status code, nothing else.
"""

from __future__ import annotations

import json
import os
import re
import smtplib
import ssl
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Literal
from urllib.error import HTTPError
from urllib.parse import urlsplit

SLACK_WEBHOOK_ENV = "DELIVERY_SLACK_WEBHOOK_URL"
SMTP_HOST_ENV = "DELIVERY_SMTP_HOST"
SMTP_PORT_ENV = "DELIVERY_SMTP_PORT"
SMTP_SECURITY_ENV = "DELIVERY_SMTP_SECURITY"
SMTP_USERNAME_ENV = "DELIVERY_SMTP_USERNAME"
SMTP_PASSWORD_ENV = "DELIVERY_SMTP_PASSWORD"
SMTP_FROM_ENV = "DELIVERY_SMTP_FROM"
DIGEST_TO_ENV = "DELIVERY_DIGEST_EMAIL_TO"
COUNCIL_TO_ENV = "DELIVERY_COUNCIL_EMAIL_TO"

#: The one host an incoming webhook may post to. The URL is the operator's,
#: but a typo'd or swapped value would otherwise send the digest anywhere.
SLACK_HOST = "hooks.slack.com"
SEND_TIMEOUT_SEC = 20
#: Slack answers ``ok``; anything longer than this is not its answer.
MAX_RESPONSE_BYTES = 64 * 1024
_DEFAULT_PORTS = {"starttls": 587, "ssl": 465}
_ADDRESS = re.compile(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[^@\s,;<>\"]+")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")

Security = Literal["starttls", "ssl"]

# Module attributes rather than direct references, so a test swaps in a fake
# server for the real class.
_SMTP = smtplib.SMTP
_SMTP_SSL = smtplib.SMTP_SSL


class DeliveryConfigError(ValueError):
    """A channel's settings are missing or invalid. The message names the
    variable, never its value."""


class DeliveryError(RuntimeError):
    """A channel did not accept a message. The message carries no URL,
    address or credential."""


@dataclass(frozen=True)
class SlackConfig:
    webhook_url: str = field(repr=False)


@dataclass(frozen=True)
class SmtpConfig:
    host: str
    port: int
    security: Security
    sender: str = field(repr=False)
    username: str | None = field(default=None, repr=False)
    password: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Attachment:
    filename: str
    content_type: str
    content: bytes


def validate_slack_webhook_url(url: str) -> None:
    """Refuse anything but ``https://hooks.slack.com/<path>`` on the default
    port, without userinfo."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise DeliveryConfigError(f"${SLACK_WEBHOOK_ENV} is not a URL") from None
    if (
        parts.scheme != "https"
        or parts.hostname != SLACK_HOST
        or port not in (None, 443)
        or parts.username is not None
        or parts.password is not None
        or not parts.path.strip("/")
    ):
        raise DeliveryConfigError(f"${SLACK_WEBHOOK_ENV} is not an https://{SLACK_HOST}/ incoming webhook URL")


def slack_config(env: Mapping[str, str] = os.environ) -> SlackConfig:
    url = (env.get(SLACK_WEBHOOK_ENV) or "").strip()
    if not url:
        raise DeliveryConfigError(f"${SLACK_WEBHOOK_ENV} is not set")
    validate_slack_webhook_url(url)
    return SlackConfig(url)


def _required(env: Mapping[str, str], name: str) -> str:
    value = (env.get(name) or "").strip()
    if not value:
        raise DeliveryConfigError(f"${name} is not set")
    return value


def smtp_config(env: Mapping[str, str] = os.environ) -> SmtpConfig:
    host = _required(env, SMTP_HOST_ENV)
    raw_security = (env.get(SMTP_SECURITY_ENV) or "starttls").strip().lower()
    if raw_security not in _DEFAULT_PORTS:
        raise DeliveryConfigError(f"${SMTP_SECURITY_ENV} must be starttls or ssl")
    security: Security = "ssl" if raw_security == "ssl" else "starttls"
    raw_port = (env.get(SMTP_PORT_ENV) or "").strip()
    try:
        port = int(raw_port) if raw_port else _DEFAULT_PORTS[security]
    except ValueError:
        raise DeliveryConfigError(f"${SMTP_PORT_ENV} is not a port number") from None
    sender = _required(env, SMTP_FROM_ENV)
    if not _ADDRESS.fullmatch(sender):
        raise DeliveryConfigError(f"${SMTP_FROM_ENV} is not an email address")
    username = (env.get(SMTP_USERNAME_ENV) or "").strip() or None
    password = env.get(SMTP_PASSWORD_ENV) or None
    if (username is None) != (password is None):
        raise DeliveryConfigError(f"${SMTP_USERNAME_ENV} and ${SMTP_PASSWORD_ENV} are set together or not at all")
    return SmtpConfig(host, port, security, sender, username, password)


def recipients(name: str, env: Mapping[str, str] = os.environ) -> list[str]:
    """The comma-separated address list in ``$name``."""
    listed = [a.strip() for a in (env.get(name) or "").split(",") if a.strip()]
    if not listed:
        raise DeliveryConfigError(f"${name} lists no address")
    bad = sum(1 for a in listed if not _ADDRESS.fullmatch(a))
    if bad:
        raise DeliveryConfigError(f"${name}: {bad} of {len(listed)} entries are not email addresses")
    return listed


def slack_escape(text: str) -> str:
    """*text* with Slack's three control characters escaped. Agency and route
    names are the feed's text, and an unescaped ``<!channel>`` in one would
    notify a whole workspace."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def post_webhook(url: str, payload: dict) -> None:
    """POST *payload* as JSON to *url*: no redirect followed, within
    :data:`SEND_TIMEOUT_SEC`, reading at most :data:`MAX_RESPONSE_BYTES` of
    the answer. Anything but a 2xx raises :class:`DeliveryError`."""
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(request, timeout=SEND_TIMEOUT_SEC) as response:
            response.read(MAX_RESPONSE_BYTES)
    except HTTPError as exc:
        code = exc.code
        exc.close()
        raise DeliveryError(f"the webhook answered HTTP {code}") from None
    except (OSError, ValueError) as exc:
        raise DeliveryError(f"the webhook could not be reached ({type(exc).__name__})") from None


def send_slack(config: SlackConfig, text: str) -> None:
    validate_slack_webhook_url(config.webhook_url)
    post_webhook(config.webhook_url, {"text": slack_escape(text)})


def _header_text(text: str) -> str:
    return _CONTROL.sub(" ", text).strip()


def build_email(config: SmtpConfig, subject: str, body: str, attachments: Sequence[Attachment] = ()) -> EmailMessage:
    """A plain-text message. Its To header names the sender alone: the
    recipients travel in the envelope only, so no reader sees the others'
    addresses."""
    message = EmailMessage()
    message["From"] = config.sender
    message["To"] = config.sender
    message["Subject"] = _header_text(subject)
    message.set_content(body, subtype="plain", charset="utf-8")
    for item in attachments:
        maintype, _, subtype = item.content_type.partition("/")
        message.add_attachment(item.content, maintype=maintype, subtype=subtype, filename=item.filename)
    return message


def _connect(config: SmtpConfig) -> smtplib.SMTP:
    context = ssl.create_default_context()
    if config.security == "ssl":
        return _SMTP_SSL(config.host, config.port, timeout=SEND_TIMEOUT_SEC, context=context)
    server = _SMTP(config.host, config.port, timeout=SEND_TIMEOUT_SEC)
    try:
        server.ehlo()
        # Raises SMTPNotSupportedError on a server without STARTTLS: the
        # message is never sent in the clear.
        server.starttls(context=context)
        server.ehlo()
    except BaseException:
        server.close()
        raise
    return server


def send_email(config: SmtpConfig, to: Sequence[str], message: EmailMessage) -> int:
    """Send *message* to every address of *to*; how many of them the server
    refused. One refused address does not undo the others' delivery, so it is
    not a failure; every address refused is."""
    try:
        server = _connect(config)
        try:
            if config.username is not None and config.password is not None:
                server.login(config.username, config.password)
            refused = server.send_message(message, from_addr=config.sender, to_addrs=list(to))
        finally:
            try:
                server.quit()
            except (smtplib.SMTPException, OSError):
                server.close()
    except smtplib.SMTPResponseException as exc:
        raise DeliveryError(f"the mail server answered {exc.smtp_code} ({type(exc).__name__})") from None
    except smtplib.SMTPRecipientsRefused:
        raise DeliveryError(f"the mail server refused all {len(to)} recipients") from None
    except (smtplib.SMTPException, OSError) as exc:
        raise DeliveryError(f"the mail server could not be reached or refused ({type(exc).__name__})") from None
    return len(refused)
