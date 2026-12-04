"""What each channel has accepted, in ``delivery_log``, so a timer that fires
twice for one period sends once.

:func:`claim` inserts the message's row inside a transaction that stays open
while the message is sent, and commits it only once the channel accepted it.
A second run for the same row waits on that uncommitted insert, then finds
the row and sends nothing. A failed send rolls the row back, so the next run
retries it. Delivery is therefore once per period and channel, with one
window: a process killed after the channel accepted a message but before the
commit leaves no row, and the next run sends that message again.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal

Kind = Literal["digest", "council_report"]
Channel = Literal["slack", "email"]

_CLAIM_SQL = """
    INSERT INTO delivery_log (kind, period, scope, channel, snapshot_id)
    VALUES (%s, %s, %s, %s, %s)
    ON CONFLICT DO NOTHING
    RETURNING 1
"""
_SENT_SQL = "SELECT 1 FROM delivery_log WHERE kind = %s AND period = %s AND scope = %s AND channel = %s"


def already_sent(conn, kind: Kind, period: str, scope: str, channel: Channel) -> bool:
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute(_SENT_SQL, (kind, period, scope, channel))
        found = cur.fetchone() is not None
    conn.rollback()
    return found


@contextmanager
def claim(
    conn, kind: Kind, period: str, scope: str, channel: Channel, *, snapshot_id: str | None = None
) -> Iterator[bool]:
    """Yield True when this run is to send the message, False when a run has
    already sent it. Leaving the block normally records it as sent; an
    exception from the block rolls the claim back and propagates."""
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute(_CLAIM_SQL, (kind, period, scope, channel, snapshot_id))
        mine = cur.fetchone() is not None
    if not mine:
        conn.rollback()
        yield False
        return
    try:
        yield True
    except BaseException:
        conn.rollback()
        raise
    conn.commit()
