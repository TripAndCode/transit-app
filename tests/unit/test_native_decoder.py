"""The native GTFS-RT decoder (``native/``) against the Python reader it stands in for.

``decode_trip_updates`` must yield the Python reader's result for every input: the
native decoder either returns exactly that, or None, after which the Python reader
decodes the feed. Random well-formed feeds check the first half and must never come
back None, since a fast path that falls back on real feeds would only compare Python
with itself. Damaged copies of them check that whatever the native decoder accepts,
it reads as Python does.

The tests that need the module skip where it is not installed, which is every job
but CI's ``native`` job; that job sets ``TRANSIT_NATIVE_REQUIRED=1`` so a build that
failed to install fails here instead of skipping.
"""

import importlib
import os
import random
import sys
import types

import pytest

from pipeline.clickhouse import TRIP_LEVEL_STOP_SEQUENCE
from pipeline.strategies import static_join as sj

_SEEDS = 1500


@pytest.fixture
def native():
    if os.environ.get("TRANSIT_NATIVE_REQUIRED") == "1":
        return importlib.import_module("transit_native")
    return pytest.importorskip("transit_native")


def _varint(v: int) -> bytes:
    out = bytearray()
    while True:
        byte, v = v & 0x7F, v >> 7
        if not v:
            out.append(byte)
            return bytes(out)
        out.append(byte | 0x80)


def _tag(number: int, wire: int) -> bytes:
    return _varint(number << 3 | wire)


def _ld(number: int, payload: bytes) -> bytes:
    return _tag(number, 2) + _varint(len(payload)) + payload


def _int(rng: random.Random, number: int, value: int) -> bytes:
    """An integer field in any wire encoding the Python reader turns into an int."""
    wire = rng.choice((0, 0, 0, 1, 5))
    if wire == 0:
        return _tag(number, 0) + _varint(value % (1 << 64))
    if wire == 1:
        return _tag(number, 1) + (value % (1 << 64)).to_bytes(8, "little")
    return _tag(number, 5) + (value % (1 << 32)).to_bytes(4, "little")


def _text(rng: random.Random) -> bytes:
    alphabet = "AZaz09_-:.駅バス停🚌"
    return "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 12))).encode()


def _unknown(rng: random.Random) -> bytes:
    number = rng.choice((6, 7, 9, 15, 16, 100, 2047))
    kind = rng.randrange(4)
    if kind == 0:
        return _tag(number, 0) + _varint(rng.getrandbits(64))
    if kind == 1:
        return _tag(number, 1) + rng.randbytes(8)
    if kind == 2:
        return _tag(number, 5) + rng.randbytes(4)
    return _ld(number, rng.randbytes(rng.randint(0, 6)))


def _maybe(rng: random.Random, p: float = 0.6) -> bool:
    return rng.random() < p


def _repeat(rng: random.Random, part) -> bytes:
    """One or occasionally two occurrences, so first-occurrence-wins is exercised."""
    return part() + (part() if _maybe(rng, 0.1) else b"")


def _fields_shuffled(rng: random.Random, parts: list[bytes]) -> bytes:
    parts = parts + [_unknown(rng) for _ in range(rng.randint(0, 2))]
    rng.shuffle(parts)
    return b"".join(parts)


def _seq(rng: random.Random) -> int:
    return rng.choice(
        (
            rng.randint(0, 200),
            TRIP_LEVEL_STOP_SEQUENCE - 1,
            TRIP_LEVEL_STOP_SEQUENCE,
            TRIP_LEVEL_STOP_SEQUENCE + 1,
            rng.getrandbits(32),
        )
    )


def _delay(rng: random.Random) -> int:
    return rng.choice((rng.randint(-3600, 3600), rng.randint(-(1 << 31), (1 << 31) - 1), rng.getrandbits(64)))


def _stop_time_update(rng: random.Random) -> bytes:
    parts = []
    if _maybe(rng, 0.9):
        parts.append(_repeat(rng, lambda: _int(rng, 1, _seq(rng))))
    for number in (2, 3):
        if _maybe(rng):
            event = _fields_shuffled(rng, [_int(rng, 1, _delay(rng))] if _maybe(rng, 0.9) else [])
            parts.append(_repeat(rng, lambda n=number, e=event: _ld(n, e)))
    if _maybe(rng):
        parts.append(_repeat(rng, lambda: _ld(4, _text(rng))))
    if _maybe(rng, 0.3):
        parts.append(_int(rng, 5, rng.choice((0, 1, 2, 3, rng.getrandbits(40)))))
    return _fields_shuffled(rng, parts)


def _trip_update(rng: random.Random) -> bytes:
    parts = []
    if _maybe(rng, 0.95):
        descriptor = []
        if _maybe(rng, 0.95):
            descriptor.append(_repeat(rng, lambda: _ld(1, _text(rng) if _maybe(rng, 0.1) else b"T" + _text(rng))))
        if _maybe(rng):
            descriptor.append(_ld(5, _text(rng)))
        if _maybe(rng, 0.3):
            descriptor.append(_int(rng, 4, rng.choice((0, 1, 2, 3, 5, 7))))
        parts.append(_repeat(rng, lambda: _ld(1, _fields_shuffled(rng, descriptor))))
    parts.extend(_ld(2, _stop_time_update(rng)) for _ in range(rng.randint(0, 6)))
    return _fields_shuffled(rng, parts)


def _feed(rng: random.Random) -> bytes:
    header = _ld(1, b"2.0") + _int(rng, 3, rng.getrandbits(31))
    parts = [_ld(1, header)]
    for i in range(rng.randint(0, 8)):
        entity = [_ld(1, f"e{i}".encode())]
        if _maybe(rng, 0.85):
            entity.append(_repeat(rng, lambda: _ld(3, _trip_update(rng))))
        else:
            entity.append(_ld(4, rng.randbytes(5)))
        parts.append(_ld(2, _fields_shuffled(rng, entity)))
    return _fields_shuffled(rng, parts)


def _python(data: bytes):
    """The Python reader's result, or the exception type it raises partway."""
    out = []
    try:
        for trip in sj._decode_trip_updates_py(data):
            out.append(trip)
    except Exception as exc:
        return type(exc)
    return out


def _as_tuples(trips) -> list:
    return [(t.trip_id, t.route_id, t.schedule_relationship, [tuple(s) for s in t.stop_time_updates]) for t in trips]


def test_every_well_formed_feed_takes_the_native_path_and_reads_as_python_does(native):
    for seed in range(_SEEDS):
        data = _feed(random.Random(seed))
        expected = _python(data)
        assert isinstance(expected, list), f"seed {seed}: the generator built a feed Python cannot read"
        got = native.decode_trip_updates(data)
        assert got is not None, f"seed {seed}: a well-formed feed fell back to Python"
        assert got == _as_tuples(expected), f"seed {seed}"
        assert list(sj.decode_trip_updates(data)) == expected, f"seed {seed}"


def test_whatever_native_accepts_from_a_damaged_feed_reads_as_python_does(native):
    accepted = refused = 0
    for seed in range(_SEEDS):
        rng = random.Random(seed)
        data = bytearray(_feed(rng))
        if not data:
            continue
        match rng.randrange(3):
            case 0:
                del data[rng.randrange(len(data)) :]
            case 1:
                data[rng.randrange(len(data))] = rng.randrange(256)
            case 2:
                at = rng.randrange(len(data) + 1)
                data[at:at] = rng.randbytes(rng.randint(1, 4))
        damaged = bytes(data)
        expected = _python(damaged)
        got = native.decode_trip_updates(damaged)
        if got is None:
            refused += 1
        else:
            accepted += 1
            assert isinstance(expected, list), f"seed {seed}: native read a feed Python raises on"
            assert got == _as_tuples(expected), f"seed {seed}"
        public = _python_public(damaged)
        assert public == expected, f"seed {seed}"
    # Both outcomes must be common, or this test checks only one side.
    assert accepted > _SEEDS // 10
    assert refused > _SEEDS // 10


def _python_public(data: bytes):
    out = []
    try:
        for trip in sj.decode_trip_updates(data):
            out.append(trip)
    except Exception as exc:
        return type(exc)
    return out


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("truncated length", _ld(2, b"\x1a\x05\x0a")),
        ("group wire type", _ld(1, b"") + _tag(9, 3)),
        ("field number 0", _tag(0, 0) + b"\x01"),
        ("varint entity", _tag(2, 0) + b"\x01"),
        ("invalid UTF-8 trip_id", _ld(2, _ld(3, _ld(1, _ld(1, b"\xff"))))),
        ("varint trip descriptor", _ld(2, _ld(3, _tag(1, 0) + b"\x01"))),
        ("varint stop_id", _ld(2, _ld(3, _ld(1, _ld(1, b"T")) + _ld(2, _tag(4, 0) + b"\x01")))),
        ("eleven-byte varint", _tag(9, 0) + b"\xff" * 10 + b"\x01"),
    ],
)
def test_input_python_reads_leniently_falls_back(native, name, data):
    assert native.decode_trip_updates(data) is None, name
    assert _python_public(data) == _python(data)


def test_native_and_python_agree_on_the_trip_level_key(native):
    assert native.TRIP_LEVEL_STOP_SEQUENCE == TRIP_LEVEL_STOP_SEQUENCE


def test_a_module_built_for_another_trip_level_key_is_not_used(monkeypatch, caplog):
    fake = types.ModuleType("transit_native")
    fake.TRIP_LEVEL_STOP_SEQUENCE = TRIP_LEVEL_STOP_SEQUENCE - 1  # type: ignore[attr-defined]
    fake.decode_trip_updates = lambda _data: []  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "transit_native", fake)
    assert sj._load_native_decoder() is None
    assert "decoding in Python" in caplog.text


def test_without_the_module_every_feed_decodes_in_python(monkeypatch):
    monkeypatch.setattr(sj, "_native_decode", None)
    data = _feed(random.Random(0))
    assert list(sj.decode_trip_updates(data)) == _python(data)
