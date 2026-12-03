"""Places: the stops of every operator that a rider takes for one stop.

Two operators serving one interchange use their own stop_ids and often their
own spelling of its name, so nothing in their feeds says the stops are one.
A place groups them: every live agency's stops with a position, linked in
pairs and taken as connected components, so a place is order-free and any
stop that links to no other is a place of its own. Every such stop has
exactly one place.

Two stops link when either holds:

- their names share a primary key (:func:`place_keys`) and they lie within
  :data:`SAME_NAME_RADIUS_M` of each other: the platforms of one interchange,
  of one operator or several, which can stand a few hundred metres apart
  around a junction or a station square;
- one of their name keys contains the other's, the shorter at least half the
  longer, and they lie within :data:`SIMILAR_NAME_RADIUS_M`: one place named
  two ways (郵便局前 and 高陽郵便局前), close enough that the name is not a
  coincidence.

Stops with unrelated names never link, however close: 八丁堀 and 立町 stand
side by side and are two places. A stop with no name gets a key unique to
itself (:func:`pipeline.stop_clusters.name_key_sql`), as does one whose
name is nothing but spaces, and links to nothing.

The tables are derived from ``static_stops`` and the agencies' deletion
flags alone, and are rebuilt in full whenever those change, compared by a
digest of the stops, taken in the database, and of this module's source and
the values it runs with (:func:`rule_text`), so a rule change rebuilds them
too. A place's id is a hash of its lowest member (agency_id, then stop_id in
code-point order): the same members give the same id on every
rebuild, and a place keeps its id when a platform joins it, unless the
newcomer sorts below its lowest member.

``name_en`` is NULL: no English stop name is loaded from any feed.
"""

from __future__ import annotations

import hashlib
import inspect
import logging
import re
import sys
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence
from typing import NamedTuple

import psycopg2.extras

from pipeline import runs as pipeline_runs
from pipeline.locks import STOP_PLACES_LOCK_KEY
from pipeline.stop_clusters import UNNAMED_PREFIX, name_key_sql

logger = logging.getLogger(__name__)

#: How far apart two stops sharing a name may stand and still be one place:
#: the spread of one interchange's platforms around a junction or a station
#: square, short of the next stop along a road.
SAME_NAME_RADIUS_M = 300

#: How far apart two stops with related but different names may stand: the
#: width of a road, so a shared word in two names nearby but apart does not
#: merge them.
SIMILAR_NAME_RADIUS_M = 50

PLACE_ID_HEX_DIGITS = 16

_KANJI_DIGITS = str.maketrans("一二三四五六七八九", "123456789")
_CHOME = re.compile(r"[一二三四五六七八九](?=丁目)")
_BRACKETED = re.compile(r"[(「『【\[〔〈]([^)」』】\]〕〉]*)[)」』】\]〕〉]")
_PLATFORM = re.compile(r"\d*番?(のりば|乗り場|乗場|番線)$")
_PLATFORM_NUMBER = re.compile(r"\d+番?")


class PlaceKeys(NamedTuple):
    """A stop name's keys: *primary* the name itself and each of its
    ・-separated parts, *aliases* those and the text in its brackets that
    names no platform."""

    primary: frozenset[str]
    aliases: frozenset[str]


def _trim(key: str) -> str:
    return key[:-1] if len(key) > 1 and key.endswith("前") else key


def place_keys(name_key: str, unique: str) -> PlaceKeys:
    """The keys a stop's *name_key* is compared by. The name is NFKC-folded
    (full-width digits and brackets to ASCII), stripped of spaces, ヶ/ヵ read
    as ケ/カ, a kanji numeral before 丁目 read as a digit, a trailing
    platform (2番のりば) dropped and a trailing 前 dropped from each key.
    Bracketed text is an alias only, and never a platform (2番のりば, 3):
    a generic word in brackets (南口) would otherwise join unrelated stops by
    name. A part shorter than two characters is no key, though the whole
    name always is. An unnamed stop's key stands alone and has no aliases, so
    it matches only itself; a name of nothing but spaces is no name, and its
    key is made unique by *unique*, the stop's agency and stop_id."""
    if name_key.startswith(UNNAMED_PREFIX):
        return PlaceKeys(frozenset({name_key}), frozenset())
    name = re.sub(r"\s+", "", unicodedata.normalize("NFKC", name_key))
    if not name:
        return PlaceKeys(frozenset({f"{UNNAMED_PREFIX}{unique}"}), frozenset())
    name = name.replace("ヶ", "ケ").replace("ヵ", "カ")
    name = _CHOME.sub(lambda m: m.group(0).translate(_KANJI_DIGITS), name)
    outer = _PLATFORM.sub("", _BRACKETED.sub("", name)) or name
    whole = _trim(outer)
    primary = {whole} | {_trim(part) for part in outer.split("・") if len(_trim(part)) >= 2}
    bracketed = (_trim(_PLATFORM.sub("", text)) for text in _BRACKETED.findall(name))
    inner = {text for text in bracketed if len(text) >= 2 and not _PLATFORM_NUMBER.fullmatch(text)}
    return PlaceKeys(frozenset(primary), frozenset(primary | inner))


def _contains(a: str, b: str) -> bool:
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    return len(short) >= 2 and short in long and 2 * len(short) >= len(long)


def linked(a: PlaceKeys, b: PlaceKeys, distance_m: float) -> bool:
    """Whether two stops *distance_m* apart with keys *a* and *b* are one place.
    Containment always holds a name against the other stop's name: one
    stop's bracketed alias may match the other's name, but two aliases never
    match each other, so a shared bracketed word (南口) joins nothing."""
    if distance_m <= SAME_NAME_RADIUS_M and a.primary & b.primary:
        return True
    if distance_m > SIMILAR_NAME_RADIUS_M:
        return False
    return any(_contains(x, y) for x in a.aliases for y in b.primary) or any(
        _contains(x, y) for x in a.primary for y in b.aliases
    )


class Stop(NamedTuple):
    agency_id: int
    stop_id: str
    name_key: str
    stop_name: str | None
    lat: float
    lon: float


def components(count: int, links: Iterable[tuple[int, int]]) -> list[list[int]]:
    """The connected components of *count* nodes joined by *links*, each in
    ascending order, listed by their first node. Independent of the links'
    order."""
    parent = list(range(count))

    def root(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for a, b in links:
        ra, rb = root(a), root(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    groups: dict[int, list[int]] = {}
    for node in range(count):
        groups.setdefault(root(node), []).append(node)
    return sorted(groups.values(), key=lambda members: members[0])


def place_id(agency_id: int, stop_id: str) -> str:
    """The id of the place whose lowest member is (*agency_id*, *stop_id*)."""
    digest = hashlib.sha256(f"{agency_id}\x1f{stop_id}".encode()).hexdigest()
    return digest[:PLACE_ID_HEX_DIGITS]


def place_name(stops: Sequence[Stop]) -> str | None:
    """The name most of a place's stops carry; on a tie the shortest, then
    the first in code-point order. None when none has a name."""
    names = Counter(s.stop_name for s in stops if s.stop_name and s.stop_name.strip())
    if not names:
        return None
    return min(names, key=lambda name: (-names[name], len(name), name))


class Place(NamedTuple):
    place_id: str
    name_ja: str | None
    lat: float
    lon: float
    members: tuple[tuple[int, str], ...]


def stop_keys(stop: Stop) -> PlaceKeys:
    return place_keys(stop.name_key, f"{stop.agency_id}:{stop.stop_id}")


def build_places(stops: Sequence[Stop], candidates: Iterable[tuple[int, int, float]]) -> list[Place]:
    """The places of *stops*, sorted by (agency_id, stop_id) in code-point
    order, from the *candidates* (index, index, metres apart) that may link:
    every pair the rule could link must be among them."""
    keys = [stop_keys(s) for s in stops]
    links = ((a, b) for a, b, metres in candidates if linked(keys[a], keys[b], metres))
    places = []
    for group in components(len(stops), links):
        members = [stops[i] for i in group]
        lowest = members[0]
        places.append(
            Place(
                place_id(lowest.agency_id, lowest.stop_id),
                place_name(members),
                round(sum(s.lat for s in members) / len(members), 7),
                round(sum(s.lon for s in members) / len(members), 7),
                tuple((s.agency_id, s.stop_id) for s in members),
            )
        )
    return places


# Code-point order (COLLATE "C"), as Python sorts, so the lowest member and
# with it the place id do not depend on the database's collation.
_LIVE_STOPS = f"""
    SELECT s.agency_id, s.stop_id, {name_key_sql(across_agencies=True)} AS name_key, s.stop_name,
           ST_Y(s.geom) AS lat, ST_X(s.geom) AS lon
    FROM static_stops s
    JOIN agencies a USING (agency_id)
    WHERE a.deleted_at IS NULL AND s.geom IS NOT NULL
"""
_STOPS_SQL = f'{_LIVE_STOPS} ORDER BY s.agency_id, s.stop_id COLLATE "C"'
# The same rows, digested in the database, so a run whose stops did not move
# reads none of them.
_STOPS_DIGEST_SQL = f"""
    SELECT md5(COALESCE(string_agg(json_build_array(agency_id, stop_id, name_key, stop_name, lat, lon)::text,
                                   E'\\n' ORDER BY agency_id, stop_id COLLATE "C"), ''))
    FROM ({_LIVE_STOPS}) live
"""

# Every pair the rule could link and no more than the index can bound: all
# pairs within the similar-name radius, and pairs sharing a primary key within
# the same-name radius. linked() decides.
_CANDIDATES_SQL = """
    SELECT a.i, b.i, ST_Distance(a.geog, b.geog)
    FROM _place_stops a
    JOIN _place_stops b ON b.i > a.i AND ST_DWithin(a.geog, b.geog, %(same)s)
    WHERE a.keys && b.keys OR ST_DWithin(a.geog, b.geog, %(similar)s)
"""


def rule_text() -> str:
    """What decides the places beyond the stops, so a change rebuilds them:
    this module's whole source and the values it runs with, the name key from
    pipeline.stop_clusters included."""
    return "\n".join(
        [
            inspect.getsource(sys.modules[__name__]),
            name_key_sql(across_agencies=True),
            repr((SAME_NAME_RADIUS_M, SIMILAR_NAME_RADIUS_M, PLACE_ID_HEX_DIGITS, UNNAMED_PREFIX)),
            # NFKC folds names by the Unicode tables of the running Python.
            unicodedata.unidata_version,
            repr((_KANJI_DIGITS, _CHOME.pattern, _BRACKETED.pattern, _PLATFORM.pattern, _PLATFORM_NUMBER.pattern)),
            _STOPS_SQL,
            _STOPS_DIGEST_SQL,
            _CANDIDATES_SQL,
        ]
    )


def inputs_digest(stops_md5: str) -> str:
    """The digest a rebuild compares with the last one's: the rule's, and
    *stops_md5*, the database's digest of the stops (_STOPS_DIGEST_SQL)."""
    return hashlib.sha256(f"{rule_text()}\n{stops_md5}".encode()).hexdigest()


def _candidates(cur, stops: Sequence[Stop]) -> list[tuple[int, int, float]]:
    cur.execute(
        "CREATE TEMP TABLE _place_stops (i INTEGER PRIMARY KEY, geog geography(Point, 4326) NOT NULL, "
        "keys TEXT[] NOT NULL) ON COMMIT DROP"
    )
    psycopg2.extras.execute_values(
        cur,
        "INSERT INTO _place_stops (i, geog, keys) VALUES %s",
        [(i, s.lon, s.lat, sorted(stop_keys(s).primary)) for i, s in enumerate(stops)],
        template="(%s, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, %s)",
        page_size=5000,
    )
    cur.execute("CREATE INDEX ON _place_stops USING GIST (geog)")
    cur.execute("ANALYZE _place_stops")
    cur.execute(_CANDIDATES_SQL, {"same": SAME_NAME_RADIUS_M, "similar": SIMILAR_NAME_RADIUS_M})
    candidates = [(a, b, float(metres)) for a, b, metres in cur.fetchall()]
    cur.execute("DROP TABLE _place_stops")
    return candidates


def _digests(cur) -> tuple[str, str | None]:
    """The digest of the stops and the rule now, and the last build's."""
    cur.execute(_STOPS_DIGEST_SQL)
    digest = inputs_digest(cur.fetchone()[0])
    cur.execute("SELECT digest FROM stop_place_builds")
    built = cur.fetchone()
    return digest, None if built is None else built[0]


def is_stale(conn) -> bool:
    """Whether the stops or the rule moved since the last build: a read of
    its own, rolled back, which writes nothing."""
    with conn.cursor() as cur:
        digest, built = _digests(cur)
    conn.rollback()
    return digest != built


def rebuild(conn, *, force: bool = False) -> bool:
    """Bring the places to every live agency's stops, in *conn*'s open
    transaction, without committing; whether they were rewritten. Unless
    *force*, nothing is written when the stops and the rule are the ones the
    last rebuild read."""
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(%s)", (STOP_PLACES_LOCK_KEY,))
        digest, built = _digests(cur)
        if not force and built == digest:
            return False
        cur.execute(_STOPS_SQL)
        stops = sorted((Stop(*row) for row in cur.fetchall()), key=lambda s: (s.agency_id, s.stop_id))
        places = build_places(stops, _candidates(cur, stops))
        cur.execute("DELETE FROM stop_place_members")
        cur.execute("DELETE FROM stop_places")
        psycopg2.extras.execute_values(
            cur,
            "INSERT INTO stop_places (place_id, name_ja, name_en, geom) VALUES %s",
            [(p.place_id, p.name_ja, p.lon, p.lat) for p in places],
            template="(%s, %s, NULL, ST_SetSRID(ST_MakePoint(%s, %s), 4326))",
            page_size=5000,
        )
        psycopg2.extras.execute_values(
            cur,
            "INSERT INTO stop_place_members (place_id, agency_id, stop_id) VALUES %s",
            [(p.place_id, agency_id, stop_id) for p in places for agency_id, stop_id in p.members],
            page_size=5000,
        )
        cur.execute(
            "INSERT INTO stop_place_builds (only_row, digest, built_at) VALUES (TRUE, %s, clock_timestamp()) "
            "ON CONFLICT (only_row) DO UPDATE SET digest = EXCLUDED.digest, built_at = EXCLUDED.built_at",
            (digest,),
        )
    shared = sum(1 for p in places if len({agency for agency, _ in p.members}) > 1)
    logger.info(f"  stop_places: {len(places):,} places from {len(stops):,} stops, {shared:,} of several operators")
    return True


def refresh(conn) -> bool:
    """Rebuild the places if their inputs moved, in a transaction of its own,
    committed; whether they were rewritten. A rebuild is recorded as a
    ``places`` run, so the admin board shows one that keeps failing; a run
    whose inputs did not move records nothing. A failure is rolled back,
    leaving the last places standing: the caller's own work, already
    committed, does not depend on them, and the next call retries. Call it
    with nothing uncommitted on *conn*: its first read is rolled back."""
    try:
        if not is_stale(conn):
            return False
        with pipeline_runs.record_run(conn, "places") as run:
            rewritten = rebuild(conn)
            conn.commit()
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) FROM stop_places")
                run.rows = cur.fetchone()[0]
            conn.rollback()
            run.status = "ok" if rewritten else "unchanged"
        return rewritten
    except Exception:
        conn.rollback()
        logger.exception("stop_places: rebuild failed; the previous places stand")
        return False
