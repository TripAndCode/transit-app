"""Tests for scripts/ops_status_page.py: the admin board's collectors, each run in
isolation, and the short reason given for a non-healthy one.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from scripts import ops_status_page
from scripts.ops_status import build_status, to_json_dict

T0 = datetime(2026, 9, 12, 12, 0, 0, tzinfo=timezone.utc)


def make_component(
    component: str,
    *,
    state_kwargs: dict | None = None,
) -> dict:
    kwargs: dict[str, Any] = dict(
        component=component,
        observed_at=T0,
        last_success_at=T0 - timedelta(minutes=5),
        healthy_max_age_seconds=3600,
        stale_max_age_seconds=7200,
        details={},
        now=T0,
    )
    kwargs.update(state_kwargs or {})
    return to_json_dict(build_status(**kwargs))


# ── collect_all: per-collector isolation ──────────────────────────────────


def test_collect_all_returns_the_github_component_on_success(monkeypatch):
    monkeypatch.setattr(
        ops_status_page,
        "collect_github_status",
        lambda **kw: build_status(
            component="github",
            observed_at=T0,
            last_success_at=T0 - timedelta(minutes=1),
            healthy_max_age_seconds=3600,
            stale_max_age_seconds=7200,
            details={},
            now=T0,
        ),
    )

    documents = ops_status_page.collect_all(now=T0)

    assert [d["component"] for d in documents] == ["github"]
    assert documents[0]["state"] == "healthy"


def test_collect_all_turns_a_raising_collector_into_unknown(monkeypatch):
    def boom(**kw):
        raise RuntimeError("gh not found")

    monkeypatch.setattr(ops_status_page, "collect_github_status", boom)

    (document,) = ops_status_page.collect_all(now=T0)

    assert document["component"] == "github"
    assert document["state"] == "unknown"
    assert "gh not found" in document["details"]["collector_error"]


def test_unknown_status_reason_is_bounded_and_single_line():
    reason = "boom: " + ("x" * 500) + "\nsome traceback line"
    doc = ops_status_page._unknown_status("github", now=T0, reason=reason)
    assert doc["state"] == "unknown"
    assert "\n" not in doc["details"]["collector_error"]
    assert len(doc["details"]["collector_error"]) <= 200


def test_unknown_status_scrubs_embedded_github_tokens():
    reason = "HTTPError: authorization failed for token ghp_1234567890abcdefabcdefabcdefabcdef"
    doc = ops_status_page._unknown_status("github", now=T0, reason=reason)
    assert "ghp_1234567890abcdefabcdefabcdefabcdef" not in doc["details"]["collector_error"]
    assert "[REDACTED]" in doc["details"]["collector_error"]


# ── reason_for ──────────────────────────────────────────────────────────────


def test_reason_for_healthy_is_none():
    doc = make_component("github")
    assert ops_status_page.reason_for(doc) is None


def test_reason_for_collector_error_takes_priority():
    doc = ops_status_page._unknown_status("github", now=T0, reason="RuntimeError: gh not found")
    reason = ops_status_page.reason_for(doc)
    assert reason is not None
    assert "collector could not run" in reason
    assert "gh not found" in reason


def test_reason_for_github_summarizes_prs():
    doc = make_component(
        "github",
        state_kwargs={
            "reported_failure": True,
            "details": {"conflicting_pr_count": 2, "failing_checks_pr_count": 1},
        },
    )
    reason = ops_status_page.reason_for(doc)
    assert reason is not None
    assert "2 PR(s) conflicting" in reason
    assert "1 PR(s) with failing checks" in reason


def test_reason_for_github_last_error_kind():
    doc = make_component(
        "github",
        state_kwargs={"last_success_at": None, "details": {"last_error_kind": "rate_limited"}},
    )
    reason = ops_status_page.reason_for(doc)
    assert reason is not None
    assert "rate_limited" in reason


def test_reason_for_github_with_nothing_specific_falls_back_to_the_generic_reason():
    doc = make_component("github", state_kwargs={"reported_failure": True})
    assert ops_status_page.reason_for(doc) == "the component itself reported an explicit failure"


def test_reason_for_generic_stale_mentions_age():
    doc = make_component(
        "github",
        state_kwargs={
            "observed_at": T0,
            "last_success_at": T0 - timedelta(hours=3),
            "healthy_max_age_seconds": 60,
            "stale_max_age_seconds": 3600,
        },
    )
    reason = ops_status_page.reason_for(doc)
    assert reason is not None
    assert "past the staleness threshold" in reason


def test_reason_for_generic_unknown_never_succeeded():
    doc = make_component("github", state_kwargs={"last_success_at": None})
    assert ops_status_page.reason_for(doc) == "no successful observation has ever been recorded"
