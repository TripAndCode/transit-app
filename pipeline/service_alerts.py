"""GTFS-RT Service Alerts ingest: each agency's ``alerts_url``, read into
``service_alerts`` and shown as ``service_alert`` annotations
(:func:`pipeline.reports.annotations.service_alerts`).

The standalone poller runs :func:`ingest_all_alerts` every
``pipeline.poller.ALERTS_INTERVAL_SEC`` on its own thread, the cron poke runs it once per
poke, and ``gtfs_pipeline.py ingest_alerts`` runs it by hand or from any
other scheduler. It never shares a thread, connection or transaction with the
TripUpdates path, so nothing that happens here reaches a trip poll.

Security boundary: the URL is admin-set and the payload is the operator's.
- The URL is fetched only through :func:`pipeline.url_guard.safe_urlopen`
  (http(s), every redirect hop vetted, body capped at
  :data:`ALERTS_MAX_BYTES`, whole fetch within a deadline) and logged only
  through :func:`pipeline.url_guard.redact_url`.
- Every stored string is plain text: decoded with replacement, control,
  format (but the zero-width joiners) and line/paragraph-separator
  characters replaced by a space, cut on a character boundary to its
  column's length. Counts are capped too
  (:data:`MAX_ALERTS`, :data:`MAX_PERIODS`, :data:`MAX_ROUTE_CODES`), so a
  hostile feed costs at most a bounded number of bounded rows per poll.

A body that is not a FeedMessage (an error page, a truncated download) is a
failed fetch and touches nothing. A complete poll, an empty feed included,
marks the agency's alerts it did not carry as gone (``gone_at``); a poll cut
short at :data:`MAX_ALERTS` marks nothing gone. An alert that leaves the feed
keeps its row, its ``last_seen`` and the days it was seen on
(``seen_days``), which is what its marks are drawn from. An alert is
identified by what it says (:attr:`ParsedAlert.key`), because some feeds,
Hiroshima's among them, carry the same alert under a new entity id from one
fetch to the next.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from pipeline.route_catalog import route_code_sql
from pipeline.strategies._pb import _fields, is_feed_message
from pipeline.url_guard import FETCH_ERRORS, redact_url, redact_urls_in_text, safe_urlopen

logger = logging.getLogger(__name__)

FETCH_TIMEOUT_SEC = 15
FETCH_DEADLINE_SEC = 30
#: An alerts feed is text and selectors; a few megabytes is far beyond any
#: real one and still small enough to parse in memory.
ALERTS_MAX_BYTES = 4 * 1024 * 1024

MAX_ALERTS = 1000
#: The newest distinct days an alert's ``seen_days`` keeps: a year of
#: sightings bounds the row however long an alert stays in the feed.
MAX_SEEN_DAYS = 366
MAX_PERIODS = 16
MAX_ROUTE_CODES = 64
#: Informed entities read per alert; one alert per trip is the common shape,
#: and a route-wide alert rarely names more than a few dozen.
MAX_INFORMED = 1000
ENTITY_ID_MAX = 256
HEADER_MAX = 200
DESCRIPTION_MAX = 2000
SELECTOR_ID_MAX = 256

#: GTFS-RT's Alert.Cause and Alert.Effect, by wire value. A value missing from
#: the wire reads as the proto default (UNKNOWN_CAUSE, UNKNOWN_EFFECT), and so
#: does one this table does not know.
CAUSES = {
    1: "UNKNOWN_CAUSE",
    2: "OTHER_CAUSE",
    3: "TECHNICAL_PROBLEM",
    4: "STRIKE",
    5: "DEMONSTRATION",
    6: "ACCIDENT",
    7: "HOLIDAY",
    8: "WEATHER",
    9: "MAINTENANCE",
    10: "CONSTRUCTION",
    11: "POLICE_ACTIVITY",
    12: "MEDICAL_EMERGENCY",
    13: "SPECIAL_EVENT",
}
EFFECTS = {
    1: "NO_SERVICE",
    2: "REDUCED_SERVICE",
    3: "SIGNIFICANT_DELAYS",
    4: "DETOUR",
    5: "ADDITIONAL_SERVICE",
    6: "MODIFIED_SERVICE",
    7: "OTHER_EFFECT",
    8: "UNKNOWN_EFFECT",
    9: "STOP_MOVED",
    10: "NO_EFFECT",
    11: "ACCESSIBILITY_ISSUE",
}
_UNKNOWN_CAUSE, _UNKNOWN_EFFECT = 1, 8

# Field numbers (gtfs-realtime.proto).
_FEED_ENTITY = 2
_ENTITY_ID, _ENTITY_IS_DELETED, _ENTITY_ALERT = 1, 2, 5
_ALERT_ACTIVE_PERIOD, _ALERT_INFORMED, _ALERT_CAUSE, _ALERT_EFFECT = 1, 5, 6, 7
_ALERT_HEADER, _ALERT_DESCRIPTION = 10, 11
_RANGE_START, _RANGE_END = 1, 2
_SELECTOR_ROUTE_ID, _SELECTOR_TRIP = 2, 4
_TRIP_TRIP_ID, _TRIP_ROUTE_ID = 1, 5
_TRANSLATION, _TRANSLATION_TEXT, _TRANSLATION_LANGUAGE = 1, 1, 2

#: Translation order: Japanese, then English, then whatever came first.
_LANGUAGE_PREFERENCE = ("ja", "en")


class NotAFeed(ValueError):
    """The alerts URL answered with something that is not a GTFS-RT FeedMessage."""


#: A fetch that failed, or answered with something that is not a feed.
_FAILED_FETCH: tuple[type[BaseException], ...] = (*FETCH_ERRORS, NotAFeed)


@dataclass
class ParsedAlert:
    #: The feed entity's id, as this poll carried it; not an identity.
    entity_id: str
    #: (start, end) POSIX seconds, either None when that side is open.
    periods: list[tuple[int | None, int | None]]
    cause: str
    effect: str
    header: str
    description: str
    route_ids: list[str] = field(default_factory=list)
    trip_ids: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        """The alert's identity: a digest of everything it says (text,
        cause, effect, periods, informed routes and trips), so the same alert
        under a fresh entity id is the same row, and an edited one a new row."""
        said = [self.header, self.description, self.cause, self.effect, self.periods, self.route_ids, self.trip_ids]
        return hashlib.sha256(json.dumps(said, ensure_ascii=False).encode()).hexdigest()

    @property
    def names_routes(self) -> bool:
        """Whether an informed entity names a route or a trip. One that names
        only the agency, a route type or a stop leaves the alert agency-wide."""
        return bool(self.route_ids or self.trip_ids)


_ZERO_WIDTH_JOINERS = frozenset("\u200c\u200d")


def _blanked(ch: str) -> bool:
    """Control, format and line/paragraph-separator characters, but not the
    zero-width (non-)joiners, which belong to the text they sit in."""
    return unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp") and ch not in _ZERO_WIDTH_JOINERS


def _extends_previous(text: str, i: int) -> bool:
    """Whether ``text[i]`` belongs to the character before it: a combining
    mark, a zero-width joiner, or what a zero-width joiner joins."""
    ch = text[i]
    return unicodedata.category(ch) in ("Mn", "Mc", "Me") or ch in _ZERO_WIDTH_JOINERS or text[i - 1] == "\u200d"


def plain_text(raw: bytes | str, limit: int) -> str:
    """*raw* as plain text of at most *limit* characters: invalid UTF-8
    replaced; normalized to NFC; control (NUL included, which Postgres TEXT
    refuses), format (bidirectional overrides among them, the zero-width
    joiners kept) and line/paragraph-separator characters replaced by a
    space; runs of whitespace collapsed; and an over-long string cut with an
    ellipsis, before any character whose combining marks or joined
    characters the cut would split off."""
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
    text = unicodedata.normalize("NFC", text)
    text = "".join(" " if _blanked(ch) else ch for ch in text)
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    end = limit - 1
    while end > 0 and _extends_previous(text, end):
        end -= 1
    return text[:end] + "…"


def _first_int(fields: dict, number: int) -> int | None:
    value = fields.get(number, [None])[0]
    return value if isinstance(value, int) else None


def _first_text(fields: dict, number: int, limit: int) -> str | None:
    value = fields.get(number, [None])[0]
    if not isinstance(value, bytes):
        return None
    text = plain_text(value, limit)
    return text or None


def pick_translation(translated: bytes | None, limit: int) -> str:
    """The TranslatedString's text in Japanese, else English, else its first
    non-empty translation; a language tag matches by its primary subtag."""
    if not isinstance(translated, bytes):
        return ""
    found: list[tuple[str, str]] = []
    for item in _fields(translated).get(_TRANSLATION, []):
        if not isinstance(item, bytes):
            continue
        fields = _fields(item)
        text = _first_text(fields, _TRANSLATION_TEXT, limit)
        if text is None:
            continue
        language = (_first_text(fields, _TRANSLATION_LANGUAGE, 32) or "").lower().split("-")[0]
        found.append((language, text))
    for wanted in _LANGUAGE_PREFERENCE:
        for language, text in found:
            if language == wanted:
                return text
    return found[0][1] if found else ""


def _parse_alert(entity_id: str, body: bytes) -> ParsedAlert:
    fields = _fields(body)
    periods: list[tuple[int | None, int | None]] = []
    for raw in fields.get(_ALERT_ACTIVE_PERIOD, [])[:MAX_PERIODS]:
        if isinstance(raw, bytes):
            period = _fields(raw)
            periods.append((_first_int(period, _RANGE_START) or None, _first_int(period, _RANGE_END) or None))
    route_ids: set[str] = set()
    trip_ids: set[str] = set()
    for raw in fields.get(_ALERT_INFORMED, [])[:MAX_INFORMED]:
        if not isinstance(raw, bytes):
            continue
        selector = _fields(raw)
        if route_id := _first_text(selector, _SELECTOR_ROUTE_ID, SELECTOR_ID_MAX):
            route_ids.add(route_id)
        trip_raw = selector.get(_SELECTOR_TRIP, [None])[0]
        if isinstance(trip_raw, bytes):
            trip = _fields(trip_raw)
            if trip_route := _first_text(trip, _TRIP_ROUTE_ID, SELECTOR_ID_MAX):
                route_ids.add(trip_route)
            if trip_id := _first_text(trip, _TRIP_TRIP_ID, SELECTOR_ID_MAX):
                trip_ids.add(trip_id)
    cause = _first_int(fields, _ALERT_CAUSE)
    effect = _first_int(fields, _ALERT_EFFECT)
    return ParsedAlert(
        entity_id=entity_id,
        periods=periods,
        cause=CAUSES.get(cause if cause is not None else _UNKNOWN_CAUSE, CAUSES[_UNKNOWN_CAUSE]),
        effect=EFFECTS.get(effect if effect is not None else _UNKNOWN_EFFECT, EFFECTS[_UNKNOWN_EFFECT]),
        header=pick_translation(fields.get(_ALERT_HEADER, [None])[0], HEADER_MAX),
        description=pick_translation(fields.get(_ALERT_DESCRIPTION, [None])[0], DESCRIPTION_MAX),
        route_ids=sorted(route_ids),
        trip_ids=sorted(trip_ids),
    )


@dataclass
class ParsedFeed:
    alerts: list[ParsedAlert]
    #: The feed held more than :data:`MAX_ALERTS` alerts and the rest were
    #: not read, so an alert missing from ``alerts`` may still be in it.
    truncated: bool = False


def parse_feed(raw: bytes) -> ParsedFeed:
    """The feed's distinct Alert entities, at most :data:`MAX_ALERTS`, in
    feed order. An entity marked deleted or holding no alert is skipped, and
    one saying exactly what an earlier one said (the same
    :attr:`ParsedAlert.key`) is the same alert. Raises :class:`NotAFeed` when
    *raw* is not a FeedMessage."""
    if not is_feed_message(raw):
        raise NotAFeed("the alerts URL did not answer with a GTFS-RT FeedMessage")
    alerts: list[ParsedAlert] = []
    seen: set[str] = set()
    for entity_raw in _fields(raw).get(_FEED_ENTITY, []):
        if len(alerts) >= MAX_ALERTS:
            logger.warning("service alerts: the feed holds more than %d alerts; the rest are not read", MAX_ALERTS)
            return ParsedFeed(alerts, truncated=True)
        if not isinstance(entity_raw, bytes):
            continue
        entity = _fields(entity_raw)
        alert_body = entity.get(_ENTITY_ALERT, [None])[0]
        if not isinstance(alert_body, bytes) or _first_int(entity, _ENTITY_IS_DELETED):
            continue
        raw_id = entity.get(_ENTITY_ID, [None])[0]
        entity_id = plain_text(raw_id, ENTITY_ID_MAX) if isinstance(raw_id, bytes) else ""
        alert = _parse_alert(entity_id, alert_body)
        if alert.key in seen:
            continue
        seen.add(alert.key)
        alerts.append(alert)
    return ParsedFeed(alerts)


def parse_alerts(raw: bytes) -> list[ParsedAlert]:
    """:func:`parse_feed`'s alerts."""
    return parse_feed(raw).alerts


def fetch_alerts(url: str) -> bytes:
    deadline = time.monotonic() + FETCH_DEADLINE_SEC
    with safe_urlopen(url, timeout=FETCH_TIMEOUT_SEC, max_bytes=ALERTS_MAX_BYTES, deadline=deadline) as resp:
        return resp.read()


_TRIP_ROUTES_SQL = (
    f"SELECT trip_id, {route_code_sql('route_id')} FROM static_trips "
    "WHERE agency_id = %s AND trip_id = ANY(%s) AND route_id IS NOT NULL"
)
_ROUTE_CODES_SQL = f"SELECT r, {route_code_sql('r')} FROM unnest(%s::text[]) AS r"


def resolve_route_codes(cur, agency_id: int, alerts: list[ParsedAlert]) -> dict[str, list[str]]:
    """Each alert's route codes: its informed route ids, and the routes its
    informed trips run in the agency's loaded timetable, through the one
    route-code rule. A trip the timetable lacks resolves to nothing. The
    list is not capped: :func:`store_alerts` decides what too many means."""
    trip_ids = sorted({t for a in alerts for t in a.trip_ids})
    route_ids = sorted({r for a in alerts for r in a.route_ids})
    trip_code: dict[str, str] = {}
    route_code: dict[str, str] = {}
    if trip_ids:
        cur.execute(_TRIP_ROUTES_SQL, (agency_id, trip_ids))
        trip_code = {row[0]: row[1] for row in cur.fetchall()}
    if route_ids:
        cur.execute(_ROUTE_CODES_SQL, (route_ids,))
        route_code = {row[0]: row[1] for row in cur.fetchall()}
    resolved: dict[str, list[str]] = {}
    for a in alerts:
        codes = {route_code[r] for r in a.route_ids if r in route_code}
        codes |= {trip_code[t] for t in a.trip_ids if t in trip_code}
        resolved[a.key] = sorted({plain_text(c, SELECTOR_ID_MAX) for c in codes})
    return resolved


def _instant(seconds: int | None) -> datetime | None:
    if seconds is None:
        return None
    try:
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _bounds(periods: list[tuple[int | None, int | None]]) -> tuple[datetime | None, datetime | None]:
    """The earliest start and latest end over every period, each None when
    some period leaves that side open or there is no period."""
    if not periods:
        return None, None
    starts = [_instant(s) for s, _ in periods]
    ends = [_instant(e) for _, e in periods]
    return (
        None if any(s is None for s in starts) else min(s for s in starts if s is not None),
        None if any(e is None for e in ends) else max(e for e in ends if e is not None),
    )


# The key is everything the alert says, so a sighting moves only last_seen,
# reach_to, the entity id it carried, the days it was seen on and its routes,
# and clears gone_at unless a later poll than this one found the alert gone.
# Routes merge: a sighting that resolves fewer, as after a timetable rollover
# retires some of the alert's trips, keeps the routes found before, and an
# alert whose routes outgrow MAX_ROUTE_CODES covers the agency.
# first_seen stays the first poll that carried it.
_MERGED_ROUTES = (
    "(SELECT array_agg(DISTINCT c ORDER BY c) FROM unnest(service_alerts.route_codes || EXCLUDED.route_codes) c)"
)
_WIDENED = (
    f"(service_alerts.scope = 'agency' OR EXCLUDED.scope = 'agency' "
    f"OR cardinality({_MERGED_ROUTES}) > {MAX_ROUTE_CODES})"
)
_UPSERT_SQL = f"""
    INSERT INTO service_alerts (
        agency_id, alert_key, entity_id, first_seen, last_seen, seen_days, period_starts, period_ends,
        active_from, active_to, reach_to, cause, effect, header, description, scope, route_codes
    ) VALUES %s
    ON CONFLICT (agency_id, alert_key) DO UPDATE SET
        entity_id = EXCLUDED.entity_id,
        last_seen = GREATEST(service_alerts.last_seen, EXCLUDED.last_seen),
        seen_days = ARRAY(
            SELECT d FROM (
                SELECT DISTINCT d FROM unnest(service_alerts.seen_days || EXCLUDED.seen_days) d
                ORDER BY d DESC LIMIT {MAX_SEEN_DAYS}
            ) newest ORDER BY d
        ),
        gone_at = CASE WHEN service_alerts.gone_at > EXCLUDED.last_seen THEN service_alerts.gone_at END,
        reach_to = GREATEST(service_alerts.reach_to, EXCLUDED.reach_to),
        scope = CASE WHEN {_WIDENED} THEN 'agency' ELSE 'route' END,
        route_codes = CASE WHEN {_WIDENED} THEN '{{}}'::text[] ELSE COALESCE({_MERGED_ROUTES}, '{{}}') END
"""
_UPSERT_TEMPLATE = (
    "(%s, %s, %s, %s, %s, %s::date[], %s::timestamptz[], %s::timestamptz[], %s, %s, %s, %s, %s, %s, %s, %s, %s::text[])"
)
# A complete poll's absent alerts: still unmarked ones only, so gone_at stays
# the first poll that missed the alert, and none sighted after this poll
# fetched (a slower concurrent run's poll is older than a faster one's).
_GONE_SQL = (
    "UPDATE service_alerts SET gone_at = %s "
    "WHERE agency_id = %s AND gone_at IS NULL AND last_seen < %s AND NOT (alert_key = ANY(%s))"
)

_JST = ZoneInfo("Asia/Tokyo")


def jst_date(moment: datetime) -> date:
    """The civil date in Japan of *moment*, which ``seen_days`` holds."""
    return moment.astimezone(_JST).date()


def store_alerts(conn, agency_id: int, alerts: list[ParsedAlert], seen_at: datetime, *, complete: bool = True) -> int:
    """Upsert *alerts* as seen at *seen_at*, the instant the poll was fetched,
    in one transaction, and return how many distinct alerts that was. When
    *complete*, *alerts* is the whole feed, so the agency's alerts it lacks
    are marked gone; otherwise they are left as they are."""
    from psycopg2.extras import execute_values

    first: dict[str, ParsedAlert] = {}
    for a in alerts:
        first.setdefault(a.key, a)
    distinct = list(first.values())
    with conn:
        with conn.cursor() as cur:
            codes = resolve_route_codes(cur, agency_id, distinct)
            rows = []
            for a in distinct:
                active_from, active_to = _bounds(a.periods)
                route_scoped = a.names_routes and len(codes[a.key]) <= MAX_ROUTE_CODES
                rows.append(
                    (
                        agency_id,
                        a.key,
                        a.entity_id,
                        seen_at,
                        seen_at,
                        [jst_date(seen_at)],
                        [_instant(s) for s, _ in a.periods],
                        [_instant(e) for _, e in a.periods],
                        active_from,
                        active_to,
                        _reach_to(a.periods, seen_at),
                        a.cause,
                        a.effect,
                        a.header,
                        a.description,
                        "route" if route_scoped else "agency",
                        codes[a.key] if route_scoped else [],
                    )
                )
            if rows:
                execute_values(cur, _UPSERT_SQL, rows, template=_UPSERT_TEMPLATE)
            if complete:
                cur.execute(_GONE_SQL, (seen_at, agency_id, seen_at, [a.key for a in distinct]))
    return len(distinct)


def _reach_to(periods: list[tuple[int | None, int | None]], seen_at: datetime) -> datetime:
    """The latest instant the alert can be drawn on, as of this sighting: the
    sighting itself when it has no period or an open end (an open end is
    drawn to the last day seen), else its latest period end. The upsert keeps
    the greatest over every sighting."""
    ends = [_instant(e) for _, e in periods]
    if not periods or any(e is None for e in ends):
        return max([seen_at, *(e for e in ends if e is not None)])
    return max(e for e in ends if e is not None)


_AGENCIES_SQL = (
    "SELECT agency_id, alerts_url FROM agencies WHERE deleted_at IS NULL AND alerts_url IS NOT NULL ORDER BY agency_id"
)


@dataclass
class AlertsOutcome:
    stored: dict[int, int] = field(default_factory=dict)
    failed: list[int] = field(default_factory=list)
    #: Agencies whose feed held more than :data:`MAX_ALERTS` alerts: stored as
    #: far as read, nothing marked gone.
    truncated: list[int] = field(default_factory=list)


def ingest_all_alerts(
    conn,
    *,
    fetch: Callable[[str], bytes] = fetch_alerts,
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> AlertsOutcome:
    """Fetch and store every live agency's alerts feed, each agency on its
    own: a fetch, parse or store that fails is logged and counted, and the
    next agency goes ahead. *conn* is a psycopg2 connection."""
    with conn:
        with conn.cursor() as cur:
            cur.execute(_AGENCIES_SQL)
            roster = [(row[0], row[1]) for row in cur.fetchall()]
    outcome = AlertsOutcome()
    for agency_id, url in roster:
        try:
            seen_at = clock()
            feed = parse_feed(fetch(url))
            if feed.truncated:
                outcome.truncated.append(agency_id)
            outcome.stored[agency_id] = store_alerts(conn, agency_id, feed.alerts, seen_at, complete=not feed.truncated)
        except _FAILED_FETCH as exc:
            outcome.failed.append(agency_id)
            logger.warning(
                "service alerts: agency %s fetch of %s failed: %s: %s",
                agency_id,
                redact_url(url),
                type(exc).__name__,
                redact_urls_in_text(str(exc)),
            )
        except Exception as exc:
            outcome.failed.append(agency_id)
            logger.error(
                "service alerts: agency %s alerts not stored: %s: %s",
                agency_id,
                type(exc).__name__,
                redact_urls_in_text(str(exc)),
            )
    return outcome


def run_alerts_ingest(db_url: str | None = None) -> AlertsOutcome:
    """:func:`ingest_all_alerts` on a connection of its own (``DATABASE_URL``
    when *db_url* is None), closed afterwards."""
    from pipeline.stores import open_stores

    with open_stores(db_url) as stores:
        stores.conn.autocommit = False
        return ingest_all_alerts(stores.conn)
