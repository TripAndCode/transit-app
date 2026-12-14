"""Tests for the operations-status contract shared by ops components."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ops_status.py"
SPEC = importlib.util.spec_from_file_location("ops_status", SCRIPT)
assert SPEC and SPEC.loader
ops_status = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = ops_status
SPEC.loader.exec_module(ops_status)

OpsStatusError = ops_status.OpsStatusError

T0 = datetime(2026, 9, 11, 12, 0, 0, tzinfo=timezone.utc)


def utc(**offset_kwargs) -> datetime:
    return T0 + timedelta(**offset_kwargs)


# --- compute_age_seconds -----------------------------------------------------


def test_compute_age_seconds_none_without_last_success():
    assert ops_status.compute_age_seconds(T0, None) is None


def test_compute_age_seconds_normal_case():
    assert ops_status.compute_age_seconds(utc(seconds=90), T0) == 90


def test_compute_age_seconds_clamps_negative_to_zero():
    assert ops_status.compute_age_seconds(T0, utc(seconds=90)) == 0


def test_compute_age_seconds_rejects_naive_datetime():
    with pytest.raises(OpsStatusError, match="timezone-aware"):
        ops_status.compute_age_seconds(datetime(2026, 9, 11), T0)


# --- classify_state -----------------------------------------------------------


def test_classify_state_healthy_within_threshold():
    state, age = ops_status.classify_state(
        observed_at=utc(seconds=30),
        last_success_at=T0,
        healthy_max_age_seconds=60,
        stale_max_age_seconds=300,
        now=utc(seconds=30),
    )
    assert (state, age) == ("healthy", 30)


def test_classify_state_degraded_between_thresholds():
    state, age = ops_status.classify_state(
        observed_at=utc(seconds=120),
        last_success_at=T0,
        healthy_max_age_seconds=60,
        stale_max_age_seconds=300,
        now=utc(seconds=120),
    )
    assert (state, age) == ("degraded", 120)


def test_classify_state_stale_past_stale_threshold():
    state, age = ops_status.classify_state(
        observed_at=utc(seconds=400),
        last_success_at=T0,
        healthy_max_age_seconds=60,
        stale_max_age_seconds=300,
        now=utc(seconds=400),
    )
    assert (state, age) == ("stale", 400)


def test_classify_state_healthy_boundary_is_inclusive():
    state, _ = ops_status.classify_state(
        observed_at=utc(seconds=60),
        last_success_at=T0,
        healthy_max_age_seconds=60,
        stale_max_age_seconds=300,
        now=utc(seconds=60),
    )
    assert state == "healthy"


def test_classify_state_stale_boundary_is_inclusive_to_degraded():
    state, _ = ops_status.classify_state(
        observed_at=utc(seconds=300),
        last_success_at=T0,
        healthy_max_age_seconds=60,
        stale_max_age_seconds=300,
        now=utc(seconds=300),
    )
    assert state == "degraded"


def test_classify_state_failed_overrides_age_even_when_fresh():
    state, age = ops_status.classify_state(
        observed_at=utc(seconds=5),
        last_success_at=T0,
        healthy_max_age_seconds=60,
        stale_max_age_seconds=300,
        reported_failure=True,
        now=utc(seconds=5),
    )
    assert (state, age) == ("failed", 5)


def test_classify_state_failed_with_no_prior_success():
    state, age = ops_status.classify_state(
        observed_at=T0,
        last_success_at=None,
        healthy_max_age_seconds=60,
        stale_max_age_seconds=300,
        reported_failure=True,
        now=T0,
    )
    assert (state, age) == ("failed", None)


def test_classify_state_unknown_when_never_succeeded():
    state, age = ops_status.classify_state(
        observed_at=T0,
        last_success_at=None,
        healthy_max_age_seconds=60,
        stale_max_age_seconds=300,
        now=T0,
    )
    assert (state, age) == ("unknown", None)


def test_classify_state_unknown_when_observed_at_ahead_of_now_beyond_skew():
    state, age = ops_status.classify_state(
        observed_at=utc(seconds=1000),
        last_success_at=T0,
        healthy_max_age_seconds=60,
        stale_max_age_seconds=300,
        now=T0,
        max_clock_skew_seconds=300,
    )
    assert (state, age) == ("unknown", None)


def test_classify_state_healthy_when_observed_at_ahead_of_now_within_skew():
    state, _ = ops_status.classify_state(
        observed_at=utc(seconds=100),
        last_success_at=utc(seconds=90),
        healthy_max_age_seconds=60,
        stale_max_age_seconds=300,
        now=T0,
        max_clock_skew_seconds=300,
    )
    assert state == "healthy"


def test_classify_state_unknown_when_last_success_after_observed_at_beyond_skew():
    state, age = ops_status.classify_state(
        observed_at=T0,
        last_success_at=utc(seconds=1000),
        healthy_max_age_seconds=60,
        stale_max_age_seconds=300,
        now=T0,
        max_clock_skew_seconds=300,
    )
    assert (state, age) == ("unknown", None)


def test_classify_state_rejects_inverted_thresholds():
    with pytest.raises(OpsStatusError, match="stale_max_age_seconds"):
        ops_status.classify_state(
            observed_at=T0,
            last_success_at=T0,
            healthy_max_age_seconds=300,
            stale_max_age_seconds=60,
            now=T0,
        )


def test_classify_state_rejects_naive_observed_at():
    with pytest.raises(OpsStatusError, match="timezone-aware"):
        ops_status.classify_state(
            observed_at=datetime(2026, 9, 11),
            last_success_at=None,
            healthy_max_age_seconds=60,
            stale_max_age_seconds=300,
        )


# --- validate_details ---------------------------------------------------------


def test_validate_details_accepts_flat_scalars_and_lists():
    ops_status.validate_details({"agencies_ok": 5, "note": "fine", "ratio": 0.5, "flag": True, "tags": ["a", "b"]})


def test_validate_details_rejects_non_dict():
    with pytest.raises(OpsStatusError, match="must be an object"):
        ops_status.validate_details(["not", "a", "dict"])


def test_validate_details_rejects_too_many_keys():
    details = {f"k{i}": i for i in range(ops_status.MAX_DETAIL_KEYS + 1)}
    with pytest.raises(OpsStatusError, match="more than"):
        ops_status.validate_details(details)


def test_validate_details_rejects_malformed_key():
    with pytest.raises(OpsStatusError, match="lowercase_snake_case"):
        ops_status.validate_details({"Not-Valid-Key": 1})


def test_validate_details_rejects_oversized_key():
    long_key = "k" * (ops_status.MAX_DETAIL_KEY_LENGTH + 1)
    with pytest.raises(OpsStatusError, match="lowercase_snake_case"):
        ops_status.validate_details({long_key: 1})


@pytest.mark.parametrize(
    "key",
    ["api_key", "apikey", "access_token", "user_password", "db_credential", "ssh_key", "authorization_header"],
)
def test_validate_details_rejects_credential_like_keys(key):
    with pytest.raises(OpsStatusError, match="credential"):
        ops_status.validate_details({key: "x"})


@pytest.mark.parametrize("key", ["log", "logs", "traceback", "stacktrace", "stdout", "stderr"])
def test_validate_details_rejects_log_like_keys(key):
    with pytest.raises(OpsStatusError, match="log/traceback"):
        ops_status.validate_details({key: "x"})


def test_validate_details_allows_key_containing_log_as_substring_of_another_word():
    ops_status.validate_details({"catalog_size": 5})


def test_validate_details_rejects_nested_object():
    with pytest.raises(OpsStatusError, match="unsupported type"):
        ops_status.validate_details({"nested": {"a": 1}})


def test_validate_details_rejects_list_of_objects():
    with pytest.raises(OpsStatusError, match="unsupported type"):
        ops_status.validate_details({"items": [{"a": 1}]})


def test_validate_details_rejects_oversized_list():
    with pytest.raises(OpsStatusError, match="more than"):
        ops_status.validate_details({"items": list(range(ops_status.MAX_DETAIL_LIST_LENGTH + 1))})


def test_validate_details_rejects_oversized_string():
    with pytest.raises(OpsStatusError, match="exceeds"):
        ops_status.validate_details({"note": "x" * (ops_status.MAX_DETAIL_STRING_LENGTH + 1)})


def test_validate_details_allows_null_values():
    ops_status.validate_details({"last_error": None})


def test_validate_details_rejects_key_with_trailing_newline():
    # `_NAME_RE.match` would incorrectly accept this: `$` matches just before a
    # trailing "\n" as well as true end-of-string, and `.match()` never
    # requires consuming the whole string. `fullmatch` closes both gaps.
    with pytest.raises(OpsStatusError, match="lowercase_snake_case"):
        ops_status.validate_details({"abc\n": "value"})


# --- validate_component_status / build_status ---------------------------------


def _status(**overrides):
    fields = dict(
        component="github",
        state="healthy",
        observed_at=T0,
        last_success_at=T0,
        age_seconds=0,
        details={},
        schema_version=ops_status.SCHEMA_VERSION,
    )
    fields.update(overrides)
    return ops_status.ComponentStatus(**fields)


def test_validate_component_status_accepts_valid_status():
    ops_status.validate_component_status(_status())


def test_validate_component_status_rejects_wrong_schema_version():
    with pytest.raises(OpsStatusError, match="schema_version"):
        ops_status.validate_component_status(_status(schema_version=999))


def test_validate_component_status_rejects_bool_schema_version():
    # `bool` is a subclass of `int`, so `True != SCHEMA_VERSION` is False when
    # `SCHEMA_VERSION == 1`; guard against `bool` explicitly like `age_seconds` does.
    with pytest.raises(OpsStatusError, match="schema_version"):
        ops_status.validate_component_status(_status(schema_version=True))


def test_validate_component_status_rejects_unknown_component():
    with pytest.raises(OpsStatusError, match="unknown component"):
        ops_status.validate_component_status(_status(component="not_a_component"))


def test_validate_component_status_rejects_non_string_component_with_ops_status_error():
    # A list is unhashable, so `in COMPONENTS` (a frozenset) would raise a raw
    # `TypeError` instead of the module's own `OpsStatusError` unless the type
    # is checked first, mirroring `validate_document`'s same guard.
    with pytest.raises(OpsStatusError, match="component must be a string"):
        ops_status.validate_component_status(_status(component=["github"]))


def test_validate_component_status_rejects_unknown_state():
    with pytest.raises(OpsStatusError, match="unknown state"):
        ops_status.validate_component_status(_status(state="on_fire"))


def test_validate_component_status_rejects_non_string_state_with_ops_status_error():
    with pytest.raises(OpsStatusError, match="state must be a string"):
        ops_status.validate_component_status(_status(state=["healthy"]))


def test_validate_component_status_rejects_negative_age():
    with pytest.raises(OpsStatusError, match="age_seconds"):
        ops_status.validate_component_status(_status(age_seconds=-1))


def test_validate_component_status_rejects_naive_observed_at():
    with pytest.raises(OpsStatusError, match="timezone-aware"):
        ops_status.validate_component_status(_status(observed_at=datetime(2026, 9, 11)))


def test_validate_component_status_rejects_age_seconds_without_last_success():
    with pytest.raises(OpsStatusError, match="age_seconds must be null"):
        ops_status.validate_component_status(_status(state="healthy", last_success_at=None, age_seconds=100))


def test_validate_component_status_rejects_state_inconsistent_with_null_last_success():
    with pytest.raises(OpsStatusError, match="inconsistent with last_success_at being null"):
        ops_status.validate_component_status(_status(state="healthy", last_success_at=None, age_seconds=None))


def test_validate_component_status_accepts_unknown_or_failed_with_null_last_success():
    ops_status.validate_component_status(_status(state="unknown", last_success_at=None, age_seconds=None))
    ops_status.validate_component_status(_status(state="failed", last_success_at=None, age_seconds=None))


def test_validate_component_status_rejects_age_seconds_mismatched_with_last_success():
    with pytest.raises(OpsStatusError, match="inconsistent with observed_at/last_success_at"):
        ops_status.validate_component_status(
            _status(state="healthy", observed_at=T0, last_success_at=T0, age_seconds=99999)
        )


def test_validate_component_status_rejects_null_age_when_last_success_present_and_state_not_unknown():
    with pytest.raises(OpsStatusError, match="age_seconds must not be null"):
        ops_status.validate_component_status(
            _status(state="healthy", observed_at=T0, last_success_at=T0, age_seconds=None)
        )


def test_validate_component_status_allows_unknown_with_null_age_on_reversed_timestamps():
    ops_status.validate_component_status(
        _status(state="unknown", observed_at=T0, last_success_at=utc(seconds=1000), age_seconds=None)
    )


def test_validate_component_status_rejects_unknown_state_with_non_null_age_and_last_success():
    # `classify_state` never produces state="unknown" together with a non-null
    # age_seconds when last_success_at is present -- a hand-authored document
    # claiming otherwise must be rejected, not silently accepted.
    with pytest.raises(OpsStatusError, match="state must not be 'unknown'"):
        ops_status.validate_component_status(
            _status(state="unknown", observed_at=T0, last_success_at=T0, age_seconds=0, details={})
        )


def test_validate_component_status_enforces_max_payload_size_even_when_details_pass_individually():
    details = {f"field_{i:02d}": "x" * ops_status.MAX_DETAIL_STRING_LENGTH for i in range(ops_status.MAX_DETAIL_KEYS)}
    ops_status.validate_details(details)  # each field individually passes
    with pytest.raises(OpsStatusError, match=r"-byte limit"):
        ops_status.validate_component_status(_status(details=details))


def test_all_named_components_are_accepted():
    for component in ("github",):
        ops_status.validate_component_status(_status(component=component))


def test_build_status_derives_state_and_validates():
    status = ops_status.build_status(
        component="github",
        observed_at=utc(seconds=10),
        last_success_at=T0,
        healthy_max_age_seconds=60,
        stale_max_age_seconds=300,
        now=utc(seconds=10),
        details={"objects": 42},
    )
    assert status.state == "healthy"
    assert status.age_seconds == 10
    assert status.component == "github"


# --- to_json_dict / from_json_dict round trip ---------------------------------


def test_round_trip_preserves_fields():
    status = _status(details={"agencies": 3})
    document = ops_status.to_json_dict(status)
    restored = ops_status.from_json_dict(document)
    assert restored == status


def test_to_json_dict_uses_z_suffix_for_utc():
    document = ops_status.to_json_dict(_status())
    assert document["observed_at"].endswith("Z")
    assert document["last_success_at"].endswith("Z")


def test_to_json_dict_null_last_success_at():
    document = ops_status.to_json_dict(_status(last_success_at=None, age_seconds=None))
    assert document["last_success_at"] is None
    assert document["age_seconds"] is None


def test_from_json_dict_rejects_bad_timestamp():
    document = ops_status.to_json_dict(_status())
    document["observed_at"] = "not-a-timestamp"
    with pytest.raises(OpsStatusError, match="ISO 8601"):
        ops_status.from_json_dict(document)


def test_from_json_dict_copies_details_instead_of_aliasing():
    # `ComponentStatus` is a frozen, documented immutable snapshot; it must not
    # share a mutable `details` dict with the caller's parsed document.
    document = ops_status.to_json_dict(_status(details={"agencies": 3}))
    status = ops_status.from_json_dict(document)
    document["details"]["agencies"] = 999
    assert status.details["agencies"] == 3


# --- validate_document (raw dict / non-Python producer path) ------------------


def _document(**overrides):
    document = ops_status.to_json_dict(_status())
    document.update(overrides)
    return document


def test_validate_document_accepts_valid_document():
    ops_status.validate_document(_document())


def test_validate_document_rejects_non_object():
    with pytest.raises(OpsStatusError, match="JSON object"):
        ops_status.validate_document([1, 2, 3])


def test_validate_document_rejects_missing_field():
    document = _document()
    del document["age_seconds"]
    with pytest.raises(OpsStatusError, match="missing required field"):
        ops_status.validate_document(document)


def test_validate_document_rejects_unexpected_field():
    document = _document(extra_field="nope")
    with pytest.raises(OpsStatusError, match="unexpected field"):
        ops_status.validate_document(document)


def test_validate_document_rejects_wrong_schema_version():
    with pytest.raises(OpsStatusError, match="schema_version"):
        ops_status.validate_document(_document(schema_version=2))


def test_validate_document_rejects_bool_age_seconds():
    with pytest.raises(OpsStatusError, match="age_seconds"):
        ops_status.validate_document(_document(age_seconds=True))


def test_validate_document_rejects_bool_schema_version():
    # `bool` is a subclass of `int`, so `True != SCHEMA_VERSION` is False when
    # `SCHEMA_VERSION == 1`; guard against `bool` explicitly like `age_seconds` does.
    with pytest.raises(OpsStatusError, match="schema_version"):
        ops_status.validate_document(_document(schema_version=True))


def test_validate_document_rejects_non_string_component_with_ops_status_error():
    # A list is unhashable, so `in COMPONENTS` (a frozenset) would raise a raw
    # `TypeError` instead of the module's own `OpsStatusError` unless the type
    # is checked first -- and `collect_github_status.py`'s cache reader only
    # catches `OpsStatusError`.
    document = _document(component=["github"])
    with pytest.raises(OpsStatusError, match="component must be a string"):
        ops_status.validate_document(document)


def test_validate_document_rejects_non_string_state_with_ops_status_error():
    document = _document(state=["healthy"])
    with pytest.raises(OpsStatusError, match="state must be a string"):
        ops_status.validate_document(document)


def test_validate_document_rejects_age_seconds_without_last_success():
    document = _document(state="healthy", last_success_at=None, age_seconds=100)
    with pytest.raises(OpsStatusError, match="age_seconds must be null"):
        ops_status.validate_document(document)


def test_validate_document_rejects_state_inconsistent_with_null_last_success():
    document = _document(state="healthy", last_success_at=None, age_seconds=None)
    with pytest.raises(OpsStatusError, match="inconsistent with last_success_at being null"):
        ops_status.validate_document(document)


def test_validate_document_accepts_unknown_or_failed_with_null_last_success():
    ops_status.validate_document(_document(state="unknown", last_success_at=None, age_seconds=None))
    ops_status.validate_document(_document(state="failed", last_success_at=None, age_seconds=None))


def test_validate_document_rejects_age_seconds_mismatched_with_last_success():
    document = _document(state="healthy", age_seconds=99999)
    with pytest.raises(OpsStatusError, match="inconsistent with observed_at/last_success_at"):
        ops_status.validate_document(document)


def test_validate_document_rejects_oversized_payload():
    details = {f"field_{i:02d}": "x" * ops_status.MAX_DETAIL_STRING_LENGTH for i in range(ops_status.MAX_DETAIL_KEYS)}
    document = _document(details=details)
    with pytest.raises(OpsStatusError, match=r"-byte limit"):
        ops_status.validate_document(document)


def test_validate_document_round_trips_through_json_dumps_and_loads():
    document = _document()
    reloaded = json.loads(json.dumps(document))
    ops_status.validate_document(reloaded)
