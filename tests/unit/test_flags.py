"""Pure-logic tests for `pipeline.flags` -- the DB-backed feature-flag
registry with an env-var fallback. Lives under `tests/unit/` per AGENTS.md's
"pure logic tests bypass DB fixtures" convention: every test here forces the
DB read path to fail (an unreachable `DATABASE_URL`, or none at all) so the
env fallback is what's actually exercised, never a real Postgres.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from pipeline import flags


@pytest.fixture(autouse=True)
def _reset_flags_cache(monkeypatch):
    """Every test starts with a cold cache and no real DB to reach.

    `DATABASE_URL` points at a port nothing listens on, so `flags._load_all`
    fails fast (connection refused) and falls back to env defaults --
    exactly the "DB unreachable" contract this module promises.

    `reset_cache()` rather than `invalidate()`: an invalidated cache keeps
    its entries so a live override survives a failed re-read, and a
    synchronous reader is served those entries rather than blocking on the
    database. That is the production contract, and it would leak one test's
    resolved value into the next.
    """
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/nonexistent")
    flags.reset_cache()
    yield
    flags.reset_cache()


def test_flag_returns_env_default_when_db_unreachable(monkeypatch):
    monkeypatch.delenv("ASK_ROUTER_ENABLED", raising=False)
    assert flags.flag("ask_router_enabled", True) is True


def test_flag_reads_env_var_over_env_default(monkeypatch):
    monkeypatch.setenv("ASK_FOLLOWUP_ENABLED", "true")
    assert flags.flag("ask_followup_enabled", False) is True


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", " true "])
def test_flag_env_var_truthy_values(monkeypatch, value):
    monkeypatch.setenv("ASK_FOLLOWUP_ENABLED", value)
    assert flags.flag("ask_followup_enabled", False) is True


@pytest.mark.parametrize("value", ["0", "false", "no", "", "maybe"])
def test_flag_env_var_falsy_values(monkeypatch, value):
    monkeypatch.setenv("ASK_FOLLOWUP_ENABLED", value)
    assert flags.flag("ask_followup_enabled", True) is False


def test_flag_unknown_key_raises():
    with pytest.raises(KeyError):
        flags.flag("not_a_real_flag", False)


def test_flag_no_database_url_falls_back_to_env(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("PERF_DEBUG_ENABLED", "true")
    assert flags.flag("perf_debug_enabled", False) is True


def test_get_flag_state_reports_env_source_when_no_override(monkeypatch):
    monkeypatch.setenv("ASK_HISTORY_ENABLED", "false")
    state = flags.get_flag_state("ask_history_enabled")
    assert state.value is False
    assert state.source == "env"
    assert state.env_default is False  # actual env resolution, not the registry's unset-fallback literal
    assert state.updated_by is None
    assert state.reason is None


def test_cache_is_reused_within_ttl(monkeypatch):
    """A second call within the TTL window must not re-hit the DB -- verified
    indirectly: changing the env var mid-window must NOT change the answer,
    because the cached state (not a fresh env read) is what's returned."""
    monkeypatch.setenv("ASK_QUERY_LOG_ENABLED", "true")
    first = flags.flag("ask_query_log_enabled", True)
    monkeypatch.setenv("ASK_QUERY_LOG_ENABLED", "false")
    second = flags.flag("ask_query_log_enabled", True)
    assert first == second is True


def test_an_expired_cache_refreshes_behind_the_reader(monkeypatch):
    """`flag()` is called from async request handlers, so an expired window
    must not make the caller wait on the database. The read that finds the
    cache stale gets the old value and starts the refresh behind it."""
    monkeypatch.setenv("ASK_INTENT_CACHE_ENABLED", "true")
    assert flags.flag("ask_intent_cache_enabled", False) is True

    real_monotonic = time.monotonic
    monkeypatch.setattr(flags.time, "monotonic", lambda: real_monotonic() + flags._CACHE_TTL_SECONDS + 1)
    monkeypatch.setenv("ASK_INTENT_CACHE_ENABLED", "false")
    assert flags.flag("ask_intent_cache_enabled", False) is True, "the reader waited on the refresh"

    refresh = flags._refresh_thread
    assert refresh is not None
    refresh.join(timeout=5)
    assert flags.flag("ask_intent_cache_enabled", False) is False


def test_invalidate_is_honoured_by_the_next_async_read(monkeypatch):
    """`invalidate()` promises the next read sees the new value. The async
    read is what keeps that promise now, because it can do the blocking
    database read in a worker thread instead of on the event loop."""
    monkeypatch.setenv("WEATHER_INGEST_ENABLED", "true")
    assert flags.flag("weather_ingest_enabled", False) is True

    monkeypatch.setenv("WEATHER_INGEST_ENABLED", "false")
    flags.invalidate()
    assert asyncio.run(flags.aflag("weather_ingest_enabled")) is False


def test_a_sync_read_after_invalidate_serves_the_cached_value_and_schedules_the_re_read(monkeypatch):
    """The synchronous path never blocks the caller on Postgres when it has
    something to serve, but it must not leave the owed re-read to an async
    caller that a pipeline or CLI process never has."""
    monkeypatch.setattr(flags, "_refresh_thread", None)
    monkeypatch.setenv("WEATHER_INGEST_ENABLED", "true")
    assert flags.flag("weather_ingest_enabled", False) is True

    monkeypatch.setenv("WEATHER_INGEST_ENABLED", "false")
    flags.invalidate()
    assert flags.flag("weather_ingest_enabled", False) is True, "the reader waited on the refresh"

    assert flags._owed_refresh is not None, "no re-read was scheduled behind the synchronous reader"
    flags._owed_refresh[1].result(timeout=_HANG_GUARD_SECONDS)
    assert flags.flag("weather_ingest_enabled", False) is False
    assert flags._refresh_owed is False


def test_sync_readers_in_the_owed_window_share_one_background_re_read(monkeypatch):
    """A burst of synchronous readers right after a write must not each start
    a thread; the first one's refresh is still running and absorbs the rest."""
    monkeypatch.setattr(flags, "_refresh_thread", None)
    monkeypatch.setattr(flags, "_load_overrides", lambda: {})
    flags.warm()

    release = threading.Event()
    calls = 0

    def slow_load() -> dict:
        nonlocal calls
        calls += 1
        assert release.wait(_HANG_GUARD_SECONDS)
        return {}

    monkeypatch.setattr(flags, "_load_overrides", slow_load)
    flags.invalidate()
    for _ in range(5):
        flags.get_flag_state("weather_ingest_enabled")
    release.set()
    assert flags._owed_refresh is not None
    flags._owed_refresh[1].result(timeout=_HANG_GUARD_SECONDS)
    assert calls == 1


def test_sync_and_async_readers_in_one_owed_window_share_one_re_read(monkeypatch):
    """The synchronous reader joins the same re-read the async readers wait
    on, rather than starting a second `feature_flags` query beside it."""
    monkeypatch.setattr(flags, "_load_overrides", lambda: {})
    flags.warm()

    release = threading.Event()
    calls = 0

    def slow_load() -> dict:
        nonlocal calls
        calls += 1
        assert release.wait(_HANG_GUARD_SECONDS)
        return {}

    monkeypatch.setattr(flags, "_load_overrides", slow_load)
    flags.invalidate()
    flags.get_flag_state("weather_ingest_enabled")

    async def async_reader_joins_then_release() -> None:
        reader = asyncio.ensure_future(flags.aget_flag_state("weather_ingest_enabled"))
        await asyncio.sleep(0)
        release.set()
        await reader

    asyncio.run(async_reader_joins_then_release())
    assert calls == 1


def test_a_failed_owed_re_read_keeps_the_override_for_the_ttl(monkeypatch):
    """The documented cost of failing closed: when the re-read an
    `invalidate()` owes cannot reach the database, the last-known override is
    carried forward and the TTL re-armed, so readers keep the pre-write value
    until the next refresh rather than retrying on every read."""
    monkeypatch.setattr(flags, "_load_overrides", lambda: {"weather_ingest_enabled": (False, "incident", 1, None)})
    flags.warm()

    monkeypatch.setattr(flags, "_load_overrides", lambda: None)
    flags.invalidate()
    flags.get_flag_state("weather_ingest_enabled")
    assert flags._owed_refresh is not None
    flags._owed_refresh[1].result(timeout=_HANG_GUARD_SECONDS)

    state = flags.get_flag_state("weather_ingest_enabled")
    assert (state.value, state.source) == (False, "override")
    assert flags._peek("weather_ingest_enabled")[1] == flags._FRESH


def test_a_crashed_owed_re_read_is_logged_when_no_reader_waits_on_it(monkeypatch, caplog):
    """A synchronous reader never collects the shared re-read's result, so in
    a process with no async reader a crash inside it would otherwise vanish
    with the future."""
    monkeypatch.setattr(flags, "_load_overrides", lambda: {})
    flags.warm()

    def broken_load() -> dict:
        raise RuntimeError("unexpected override shape")

    monkeypatch.setattr(flags, "_load_overrides", broken_load)
    flags.invalidate()
    with caplog.at_level("ERROR", logger=flags.__name__):
        flags.get_flag_state("weather_ingest_enabled")
        assert flags._owed_refresh is not None
        assert isinstance(flags._owed_refresh[1].exception(timeout=_HANG_GUARD_SECONDS), RuntimeError)
    assert any(record.exc_info and "unexpected override shape" in str(record.exc_info[1]) for record in caplog.records)


def test_a_sync_read_with_nothing_cached_still_reads_inline(monkeypatch):
    """Nothing cached means nothing to serve; the first read of a process is
    the one place the synchronous path may block."""
    monkeypatch.setattr(flags, "_refresh_thread", None)
    monkeypatch.setattr(flags, "_load_overrides", lambda: {"weather_ingest_enabled": (True, "set", 1, None)})
    owed_before = flags._owed_refresh
    assert flags.get_flag_state("weather_ingest_enabled").source == "override"
    assert flags._refresh_thread is None
    assert flags._owed_refresh is owed_before


def test_a_forced_refresh_runs_in_a_worker_thread_not_on_the_event_loop(monkeypatch):
    """The whole point of the async variants: the psycopg2 round trip must
    happen off the loop thread, or every other request stalls behind it."""
    monkeypatch.setattr(flags, "_load_overrides", lambda: {})
    flags.warm()

    real_refresh = flags._refresh
    refresh_threads: list[int] = []

    def _recording_refresh() -> None:
        refresh_threads.append(threading.get_ident())
        real_refresh()

    monkeypatch.setattr(flags, "_refresh", _recording_refresh)
    monkeypatch.setenv("WEATHER_INGEST_ENABLED", "true")
    flags.invalidate()

    async def _read() -> tuple[flags.FlagState, int]:
        return await flags.aget_flag_state("weather_ingest_enabled"), threading.get_ident()

    state, loop_thread = asyncio.run(_read())
    assert state.value is True
    assert refresh_threads, "the forced refresh never ran"
    assert loop_thread not in refresh_threads, "the refresh ran on the event loop thread"


def test_an_async_read_of_a_fresh_cache_does_not_refresh_at_all(monkeypatch):
    monkeypatch.setenv("ASK_QUERY_LOG_ENABLED", "true")
    assert asyncio.run(flags.aflag("ask_query_log_enabled")) is True

    def _must_not_be_called():
        raise AssertionError("a fresh cache was re-read")

    monkeypatch.setattr(flags, "_load_overrides", _must_not_be_called)
    assert asyncio.run(flags.aflag("ask_query_log_enabled")) is True


def test_aget_flag_state_rejects_an_unknown_key():
    with pytest.raises(KeyError):
        asyncio.run(flags.aget_flag_state("not_a_real_flag"))


def test_reset_cache_forgets_even_an_override(monkeypatch):
    monkeypatch.setattr(flags, "_load_overrides", lambda: {"weather_ingest_enabled": (True, "pilot", 1, None)})
    flags.warm()
    assert flags.get_flag_state("weather_ingest_enabled").source == "override"

    monkeypatch.setattr(flags, "_load_overrides", lambda: None)
    flags.reset_cache()
    monkeypatch.setenv("WEATHER_INGEST_ENABLED", "false")
    assert flags.get_flag_state("weather_ingest_enabled").source == "env"


def test_registry_covers_every_known_gated_env_var():
    """Every gated env var must stay registered -- a name dropped from the
    registry silently stops being overridable from
    the admin UI (the call site would still work off its env default, but a
    PATCH against it would 404/never apply)."""
    expected = {
        "ASK_ROUTER_ENABLED",
        "ASK_LLM_ENABLED",
        "ASK_FOLLOWUP_ENABLED",
        "ASK_HISTORY_ENABLED",
        "ASK_INTENT_CACHE_ENABLED",
        "ASK_QUERY_LOG_ENABLED",
        "WEATHER_INGEST_ENABLED",
        "OPENAPI_DOCS_ENABLED",
        "PERF_DEBUG_ENABLED",
        "ML_FORECAST_ENABLED",
        "UPDATES_PRUNE_ENABLED",
        "SCHEDULED_DELIVERY_ENABLED",
    }
    assert {d.env_var for d in flags.REGISTRY} == expected


def test_an_override_row_for_a_retired_flag_is_ignored(monkeypatch):
    """A `feature_flags` row outlives its registry entry when a flag is
    retired. Readers resolve only registered keys, so the stale row must
    neither crash the refresh nor surface as a flag, and it must not disturb a
    live flag's override beside it."""
    stale = (True, "left over", 1, None)
    monkeypatch.setattr(
        flags,
        "_load_overrides",
        lambda: {"retired_flag_enabled": stale, "weather_ingest_enabled": (True, "set", 1, None)},
    )
    flags.reset_cache()
    flags.warm()

    assert flags.get_flag_state("weather_ingest_enabled").source == "override"
    with pytest.raises(KeyError):
        flags.get_flag_state("retired_flag_enabled")
    assert set(flags._build_states({"retired_flag_enabled": stale})) == {d.key for d in flags.REGISTRY}


def test_registry_keys_are_unique():
    keys = [d.key for d in flags.REGISTRY]
    assert len(keys) == len(set(keys))


def test_registry_env_defaults_match_prior_hardcoded_defaults():
    """Locks each flag's registry fallback to its call sites' literal default
    -- a silent flip here would change production behavior for every
    deployment that has never set the env var and never touched the admin UI."""
    expected_defaults = {
        "ask_router_enabled": True,
        "ask_llm_enabled": True,
        "ask_followup_enabled": False,
        "ask_history_enabled": True,
        "ask_intent_cache_enabled": False,
        "ask_query_log_enabled": True,
        "weather_ingest_enabled": False,
        "openapi_docs_enabled": False,
        "perf_debug_enabled": False,
        "ml_forecast": False,
        "updates_prune_enabled": False,
        "scheduled_delivery_enabled": False,
    }
    assert {d.key: d.env_default for d in flags.REGISTRY} == expected_defaults


def test_registry_label_keys_are_i18n_keys_not_literal_text():
    """Labels are i18n keys the frontend resolves via `t()`, never literal
    Japanese/English strings baked into the API response."""
    for definition in flags.REGISTRY:
        assert definition.label_key.startswith("admin.flags.")


def test_an_override_survives_a_database_read_failure(monkeypatch):
    """A kill switch is used during an incident, which is exactly when the
    database may also be unwell. Losing the override then would switch the
    feature back on at the worst possible moment."""
    monkeypatch.setenv("ASK_INTENT_CACHE_ENABLED", "true")
    monkeypatch.setattr(flags, "_load_overrides", lambda: {"ask_intent_cache_enabled": (False, "incident", 1, None)})
    flags.invalidate()
    assert flags.flag("ask_intent_cache_enabled", False) is False

    monkeypatch.setattr(flags, "_load_overrides", lambda: None)
    flags.invalidate()
    flags.warm()
    state = flags.get_flag_state("ask_intent_cache_enabled")
    assert state.value is False, "the override was lost when the read failed"
    assert state.source == "override"


def test_an_env_change_still_lands_while_the_database_is_unreadable(monkeypatch):
    """Only overrides are held back. A flag nobody has overridden keeps
    following its env var, so a local toggle is not silently inert."""
    monkeypatch.setattr(flags, "_load_overrides", lambda: None)
    monkeypatch.setenv("WEATHER_INGEST_ENABLED", "true")
    flags.invalidate()
    assert flags.flag("weather_ingest_enabled", False) is True

    monkeypatch.setenv("WEATHER_INGEST_ENABLED", "false")
    flags.invalidate()
    flags.warm()
    assert flags.flag("weather_ingest_enabled", False) is False


def test_a_missing_table_is_not_treated_as_a_read_failure(monkeypatch):
    """A fresh deployment pending the migration genuinely has no overrides,
    so env is the right answer rather than something to hold onto."""
    monkeypatch.setattr(flags, "_load_overrides", lambda: {})
    monkeypatch.setenv("WEATHER_INGEST_ENABLED", "true")
    flags.invalidate()
    assert flags.get_flag_state("weather_ingest_enabled").source == "env"


def test_an_unrecognised_env_value_keeps_the_flags_own_default(monkeypatch):
    """An unrecognised value must not disable a default-on switch: those
    are off only for an explicit false value, and a deployment that set one
    to `on` or `enabled` would otherwise go dark."""
    monkeypatch.setenv("ASK_QUERY_LOG_ENABLED", "on")
    flags.invalidate()
    assert flags.flag("ask_query_log_enabled", True) is True

    monkeypatch.setenv("ASK_QUERY_LOG_ENABLED", "false")
    flags.invalidate()
    flags.warm()
    assert flags.flag("ask_query_log_enabled", True) is False

    monkeypatch.setenv("ASK_INTENT_CACHE_ENABLED", "nonsense")
    flags.invalidate()
    flags.warm()
    assert flags.flag("ask_intent_cache_enabled", False) is False


#: How long a stand-in database read may be held before a watchdog releases
#: it. Only a regression -- a reader that waits on the held read -- ever runs
#: into it, and the watchdog turns that hang into a failure; a passing run
#: releases the read itself long before.
_HANG_GUARD_SECONDS = 10.0


@contextmanager
def _held_read() -> Iterator[threading.Event]:
    """An event a stand-in `_load_overrides` blocks on, set on leaving the block."""
    release = threading.Event()
    watchdog = threading.Timer(_HANG_GUARD_SECONDS, release.set)
    watchdog.start()
    try:
        yield release
    finally:
        release.set()
        watchdog.cancel()


def test_a_slow_refresh_does_not_block_readers(monkeypatch):
    """`flag()` is called from async request handlers, so a refresh must
    never be something a caller waits on -- not even by way of the lock the
    refresh holds while it swaps its result in.

    The refresh is held inside its database read for as long as the readers
    run, so every reader that returns before the read is released was
    answered without waiting on it.
    """
    key = "ask_intent_cache_enabled"
    monkeypatch.setattr(flags, "_load_overrides", lambda: {key: (False, "cached", 1, None)})
    flags.warm()

    in_read = threading.Event()
    served: list[bool] = []
    with _held_read() as release:

        def held_load():
            in_read.set()
            release.wait()
            return {key: (True, "refreshed", 1, None)}

        monkeypatch.setattr(flags, "_load_overrides", held_load)
        flags._cache_expires_at = 0.0
        served.append(flags.flag(key, True))  # starts the refresh behind this reader
        assert in_read.wait(_HANG_GUARD_SECONDS), "an expired read did not start a refresh"
        for _ in range(3):
            # Expired again mid-refresh, so each read also passes through the
            # "is a refresh already running" check under the cache lock.
            flags._cache_expires_at = 0.0
            served.append(flags.flag(key, True))
        waited = release.is_set()
    assert not waited, "a reader waited on the refresh"
    assert served == [False] * 4

    if flags._refresh_thread is not None:
        flags._refresh_thread.join(timeout=_HANG_GUARD_SECONDS)
    assert flags.get_flag_state(key).reason == "refreshed"


def test_a_refresh_that_began_before_a_write_cannot_overwrite_it(monkeypatch):
    """A background refresh started by an expiry can still be reading when
    an admin PATCH lands. Finishing last must not make it win: its data
    predates the write, and the PATCH is promised the next read sees the
    new value."""
    key = "ask_intent_cache_enabled"
    monkeypatch.setattr(flags, "_load_overrides", lambda: {})
    flags.warm()

    pre_write_read = threading.Event()
    calls = {"n": 0}
    with _held_read() as release:

        def staged_load():
            calls["n"] += 1
            if calls["n"] == 1:
                pre_write_read.set()
                release.wait()
                return {key: (True, "before-the-write", 1, None)}
            return {key: (False, "after-the-write", 1, None)}

        monkeypatch.setattr(flags, "_load_overrides", staged_load)
        flags._cache_expires_at = 0.0
        flags.flag(key, True)  # starts the pre-write read in the background
        assert pre_write_read.wait(_HANG_GUARD_SECONDS), "an expired read did not start a refresh"

        flags.invalidate()  # the PATCH
        assert asyncio.run(flags.aget_flag_state(key)).reason == "after-the-write"
    # Released only now, so the pre-write read is certain to finish last.
    if flags._refresh_thread is not None:
        flags._refresh_thread.join(timeout=_HANG_GUARD_SECONDS)

    state = flags.get_flag_state(key)
    assert state.reason == "after-the-write", "a refresh that predates the write overwrote it"
    assert state.value is False


def test_a_superseded_first_refresh_resolves_from_env_rather_than_raising(monkeypatch):
    """A refresh discards its result when a write supersedes it. If that
    happens to the very first refresh in a process, nothing has ever been
    cached -- and `flag()` is documented never to raise, because it is read
    from request paths as a kill switch."""
    monkeypatch.setattr(flags, "_cache", {})
    monkeypatch.setattr(flags, "_committed_seq", 0)

    def load_then_supersede():
        # Stand in for an admin PATCH landing while this read is in flight.
        flags.invalidate()
        return {}

    monkeypatch.setattr(flags, "_load_overrides", load_then_supersede)
    monkeypatch.setenv("WEATHER_INGEST_ENABLED", "true")

    state = flags.get_flag_state("weather_ingest_enabled")
    assert state.value is True
    assert state.source == "env"


def test_ml_forecast_is_registered_and_defaults_off():
    assert flags._BY_KEY["ml_forecast"].env_default is False
    assert flags.flag("ml_forecast", False) is False


def test_the_retired_flags_are_not_registered():
    """Migration 0108 deletes these overrides because no switch reads them."""
    assert not {"login_required", "copilot_insight_enabled"} & {flag.key for flag in flags.REGISTRY}
