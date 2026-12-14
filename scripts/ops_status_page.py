"""The admin board's operations collectors, run in isolation, with a short
human-facing reason for each non-healthy result.

The one collector is `scripts/collect_github_status.py`, which returns an
`scripts/ops_status.py`-contract `ComponentStatus` with its own failure and
fallback handling. This module adds two things on top:

- `collect_all` runs each collector behind its own `try`/`except`. A collector
  that raises becomes a synthesized `unknown` document (`_unknown_status`)
  carrying a short, already-bounded `collector_error` detail, never the raw
  exception traceback, matching the contract's "no raw logs" rule.
- `reason_for` explains a non-healthy document from its own already-bounded
  `details` bag, never inventing new facts or touching raw logs.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping

from scripts import ops_status
from scripts.collect_github_status import DEFAULT_CACHE_BASENAME as GITHUB_DEFAULT_CACHE_BASENAME
from scripts.collect_github_status import collect_github_status, redact_secrets

DEFAULT_LOCAL_REPO = Path("/root/transit-app")

# Thresholds are irrelevant to the resulting state here: `last_success_at=None`
# with `reported_failure=False` always classifies as `unknown` regardless of
# their value (see `ops_status.classify_state`); kept symbolic rather than
# arbitrary magic numbers only for readability.
_SYNTHETIC_UNKNOWN_THRESHOLD_SECONDS = 3600.0


def _truncate(text: str, limit: int = ops_status.MAX_DETAIL_STRING_LENGTH) -> str:
    """Collapse whitespace and cap length so a collector's exception message can never
    exceed the shared contract's own per-string bound or smuggle embedded newlines into
    the board's one-line detail."""

    collapsed = " ".join(text.split())
    return collapsed if len(collapsed) <= limit else collapsed[: limit - 1] + "…"


def _unknown_status(component: str, *, now: datetime, reason: str) -> dict:
    """A synthesized `unknown` document for a component whose collector itself could not
    run. Never fabricates a healthy/degraded/stale/failed verdict, and never carries more
    than a short, truncated summary of the failure -- `validate_details` would reject a
    raw traceback or credential-shaped key outright, but this stays well inside its bounds
    on purpose, not merely by luck of what `validate_details` happens to catch. Also runs
    the same GitHub-token scrub `collect_github_status.py` applies to its own diagnostic
    text: an exception surfaced from a `gh` subprocess failure could otherwise echo a
    credential embedded in a URL or header back into this bounded-but-still-visible
    detail field."""

    status = ops_status.build_status(
        component=component,
        observed_at=now,
        last_success_at=None,
        healthy_max_age_seconds=_SYNTHETIC_UNKNOWN_THRESHOLD_SECONDS,
        stale_max_age_seconds=_SYNTHETIC_UNKNOWN_THRESHOLD_SECONDS,
        details={"collector_error": _truncate(redact_secrets(reason))},
        now=now,
    )
    return ops_status.to_json_dict(status)


def _collect_github(*, local_repo: Path, cache_path: Path, now: datetime) -> dict:
    status = collect_github_status(repo=local_repo, cache_path=cache_path, now=now)
    return ops_status.to_json_dict(status)


def collect_all(
    *,
    local_repo: Path = DEFAULT_LOCAL_REPO,
    github_cache_path: Path | None = None,
    now: datetime | None = None,
) -> list[dict]:
    """Every collector's status document.

    Each collector call is individually isolated: a raised exception (any type --
    a collector's own module may raise an exception class loaded under a different
    identity than this module's own imports, see `scripts/collect_github_status.py`'s
    `_load_sibling`, so this deliberately does not rely on `isinstance`) degrades only
    that component to `unknown` via `_unknown_status`.
    """

    now = now or datetime.now(timezone.utc)
    github_cache_path = github_cache_path or (local_repo / GITHUB_DEFAULT_CACHE_BASENAME)

    jobs: list[tuple[str, Callable[[], dict]]] = [
        ("github", lambda: _collect_github(local_repo=local_repo, cache_path=github_cache_path, now=now)),
    ]

    documents: list[dict] = []
    for component, job in jobs:
        try:
            documents.append(job())
        except Exception as exc:
            documents.append(_unknown_status(component, now=now, reason=f"{type(exc).__name__}: {exc}"))
    return documents


def _generic_reason(state: str, age_seconds: int | None, last_success_at: str | None) -> str:
    if state == "unknown":
        if last_success_at is None:
            return "no successful observation has ever been recorded"
        return "state cannot be determined (clock skew or an internally inconsistent report)"
    if state == "failed":
        return "the component itself reported an explicit failure"
    if state == "stale":
        return (
            f"no successful update in {age_seconds}s, past the staleness threshold"
            if age_seconds is not None
            else ("no successful update on record")
        )
    if state == "degraded":
        return (
            f"running behind: {age_seconds}s since the last success"
            if age_seconds is not None
            else ("running behind schedule")
        )
    return f"state is {state}"


def _github_reason(details: Mapping[str, object]) -> str | None:
    parts: list[str] = []
    if details.get("last_error_kind"):
        parts.append(f"last GitHub check failed ({details['last_error_kind']})")
    conflicting = details.get("conflicting_pr_count") or 0
    if conflicting:
        parts.append(f"{conflicting} PR(s) conflicting")
    failing = details.get("failing_checks_pr_count") or 0
    if failing:
        parts.append(f"{failing} PR(s) with failing checks")
    return "; ".join(parts) or None


_SPECIFIC_REASON_BUILDERS: Mapping[str, Callable[[Mapping[str, object]], str | None]] = {
    "github": _github_reason,
}


def reason_for(document: dict) -> str | None:
    """A short, human-facing explanation for a non-healthy component, or `None` for a
    healthy one. In order: the collector's own error, a component-specific reason mined
    from its `details` (e.g. which PRs are conflicting), then a generic state-based
    explanation."""

    state = document["state"]
    if state == "healthy":
        return None

    details = document.get("details") or {}
    collector_error = details.get("collector_error")
    if collector_error:
        return _truncate(f"collector could not run: {collector_error}")

    builder = _SPECIFIC_REASON_BUILDERS.get(document.get("component", ""))
    specific = builder(details) if builder is not None else None
    if specific:
        return _truncate(specific)

    return _truncate(_generic_reason(state, document.get("age_seconds"), document.get("last_success_at")))
