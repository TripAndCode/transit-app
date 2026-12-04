"""What `gtfs_pipeline.py digest --to ...` and `deliver-council-report` run:
check the switch, resolve every requested channel's settings before anything
is built or sent, then send each channel its message once
(:mod:`pipeline.delivery.ledger`).

A channel that fails is logged by its name and the redacted reason, and the
other channels still get their message; the caller exits nonzero.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone

from pipeline.delivery import channels as ch
from pipeline.delivery.ledger import Channel, Kind, claim
from pipeline.digest.models import DigestData
from pipeline.flags import read_flag_state_on

logger = logging.getLogger(__name__)

DELIVERY_FLAG = "scheduled_delivery_enabled"

Send = Callable[[str, str, Sequence[ch.Attachment]], None]


@dataclass(frozen=True)
class Target:
    channel: Channel
    send: Send


def delivery_enabled(conn) -> bool:
    """The switch, its override read on the run's own connection: a failed
    read raises instead of reading as the env default."""
    return read_flag_state_on(conn, DELIVERY_FLAG).value


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def digest_unsettled(data: DigestData, today: date, *, final: bool = False) -> str | None:
    """Why the digest for *data*'s day is not yet to be sent, or None when it
    is. A sent digest is never sent again, and the poller analyzes a day from
    its live polls before the archive replaces it, so an earlier run of the
    day waits for every agency that recorded the day to read it from the
    archive. An agency that recorded no day is labelled and does not wait,
    unless the aggregates lag data ClickHouse holds (`is_stale`) or that
    could not be checked: then its missing day may only be unanalyzed. The
    day's *final* run sends what there is, labelled, so a dead feed is
    reported rather than silencing the digest. *today* is the current
    service date, and a day not yet over as a service day is never sent."""
    if data.target_day >= today:
        return f"the service day {data.target_day} has not ended in Japan time"
    if final:
        return None
    provisional = [s for s in data.sections if s.source in ("live", "unknown")]
    if provisional:
        return f"{len(provisional)} agencies' day is not yet read from the archive"
    if not data.staleness_known:
        return "the aggregates' freshness could not be checked"
    stale = [s for s in data.sections if s.is_stale]
    if stale:
        return f"the aggregates lag for {len(stale)} agencies"
    if not any(s.source == "archive" for s in data.sections):
        return "no agency has recorded the day yet"
    return None


def _email_sender(config: ch.SmtpConfig, to: list[str]) -> Send:
    def send(subject: str, text: str, attachments: Sequence[ch.Attachment]) -> None:
        refused = ch.send_email(config, to, ch.build_email(config, subject, text, attachments))
        if refused:
            logger.warning("delivery: the mail server refused %d of %d recipients", refused, len(to))

    return send


def _slack_sender(config: ch.SlackConfig) -> Send:
    def send(subject: str, text: str, attachments: Sequence[ch.Attachment]) -> None:
        ch.send_slack(config, text)

    return send


def resolve_targets(names: Sequence[str], recipients_env: str, env: Mapping[str, str]) -> list[Target]:
    """One target per channel named, in order. Raises
    :class:`~pipeline.delivery.channels.DeliveryConfigError` for the first
    channel whose settings are missing or invalid, before anything is sent."""
    targets: list[Target] = []
    for name in dict.fromkeys(names):
        if name == "slack":
            targets.append(Target("slack", _slack_sender(ch.slack_config(env))))
        elif name == "email":
            config = ch.smtp_config(env)
            targets.append(Target("email", _email_sender(config, ch.recipients(recipients_env, env))))
        else:
            raise ch.DeliveryConfigError(f"unknown delivery channel {name!r}")
    return targets


def deliver(
    conn,
    targets: Sequence[Target],
    *,
    kind: Kind,
    period: str,
    scope: str,
    subject: str,
    text: str,
    attachments: Sequence[ch.Attachment] = (),
    snapshot_id: str | None = None,
) -> int:
    """Send the message to each target not yet sent it for this period;
    how many targets failed."""
    failures = 0
    for target in targets:
        label = f"{kind} {period} ({scope}) to {target.channel}"
        try:
            with claim(conn, kind, period, scope, target.channel, snapshot_id=snapshot_id) as mine:
                if not mine:
                    logger.info("delivery: %s was already sent; not sent again", label)
                    continue
                target.send(subject, text, attachments)
        except ch.DeliveryError as exc:
            failures += 1
            logger.error("delivery: %s failed: %s", label, exc)
            continue
        except Exception as exc:
            failures += 1
            logger.error("delivery: %s failed (%s)", label, type(exc).__name__)
            continue
        logger.info("delivery: sent %s", label)
    return failures
