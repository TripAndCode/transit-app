"""A stand-in for ``smtplib.SMTP``/``SMTP_SSL`` that records every call, so
delivery tests never open a socket to a mail server."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage


class FakeSMTP:
    """Stands in for smtplib.SMTP / SMTP_SSL and records every call."""

    instances: list[FakeSMTP] = []
    starttls_supported = True
    login_error: Exception | None = None
    refuse: dict = {}

    def __init__(self, host, port, timeout=None, context=None) -> None:
        self.host, self.port, self.timeout, self.context = host, port, timeout, context
        self.calls: list[str] = []
        self.sent: list[tuple[EmailMessage, str, list[str]]] = []
        FakeSMTP.instances.append(self)

    def ehlo(self) -> None:
        self.calls.append("ehlo")

    def starttls(self, context=None) -> None:
        if not self.starttls_supported:
            raise smtplib.SMTPNotSupportedError("STARTTLS extension not supported by server.")
        self.calls.append("starttls")

    def login(self, user, password) -> None:
        self.calls.append("login")
        if self.login_error is not None:
            raise self.login_error

    def send_message(self, message, from_addr=None, to_addrs=None) -> dict:
        self.calls.append("send")
        self.sent.append((message, from_addr, list(to_addrs or [])))
        return dict(self.refuse)

    def quit(self) -> None:
        self.calls.append("quit")

    def close(self) -> None:
        self.calls.append("close")


class FakeSMTPSSL(FakeSMTP):
    pass


def install_fake_smtp(monkeypatch) -> type[FakeSMTP]:
    """Swap the fakes in for :mod:`pipeline.delivery.channels`' server
    classes, starting from a server that accepts everything."""
    from pipeline.delivery import channels

    FakeSMTP.instances = []
    FakeSMTP.starttls_supported = True
    FakeSMTP.login_error = None
    FakeSMTP.refuse = {}
    monkeypatch.setattr(channels, "_SMTP", FakeSMTP)
    monkeypatch.setattr(channels, "_SMTP_SSL", FakeSMTPSSL)
    return FakeSMTP
