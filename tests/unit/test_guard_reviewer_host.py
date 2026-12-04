"""Behavioural tests for the branch-reviewer host guard (`.claude/hooks/guard-reviewer-host.sh`).

A reviewer reads; the containers, test databases and environments on this host
belong to every session on it. The hook, registered in branch-reviewer.md's
frontmatter, refuses a container lifecycle command, a script or Make target that
runs one or the database suite, and an environment install, and lets read-only
inspection and prose through. The commands are JSON payloads fed to the hook's
stdin; nothing here executes them.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOOKS = ROOT / ".claude" / "hooks"
HOOK = HOOKS / "guard-reviewer-host.sh"
sys.path.insert(0, str(HOOKS))

import guard_reviewer_host  # noqa: E402

BLOCKED = [
    pytest.param("docker run --rm -d --name probe clickhouse/clickhouse-server", id="docker-run"),
    pytest.param("docker rm -f transit-test-ch", id="docker-rm"),
    pytest.param("docker stop transit-test-pg", id="docker-stop"),
    pytest.param("docker start transit-test-pg", id="docker-start"),
    pytest.param("docker kill probe", id="docker-kill"),
    pytest.param("docker container rm probe", id="docker-container-rm"),
    pytest.param("docker volume rm transit_chdata", id="docker-volume-rm"),
    pytest.param("docker system prune -f", id="docker-system-prune"),
    pytest.param("docker compose up -d", id="compose-up"),
    pytest.param("docker compose -f tools/geosql/compose.yml down", id="compose-file-down"),
    pytest.param("docker compose --profile standalone restart", id="compose-profile-restart"),
    pytest.param("docker-compose down -v", id="docker-compose-binary"),
    pytest.param("/usr/local/bin/docker rm -f probe", id="docker-by-path"),
    pytest.param("docker --context default stop probe", id="docker-global-option"),
    pytest.param("docker ps -q | xargs docker rm -f", id="docker-rm-through-xargs"),
    pytest.param("sudo docker stop probe", id="docker-under-sudo"),
    pytest.param("cd /tmp && docker stop probe", id="docker-after-cd"),
    pytest.param("docker \\\n  stop probe", id="docker-line-continuation"),
    pytest.param('bash -c "docker rm -f probe"', id="docker-inside-bash-c"),
    pytest.param("echo `docker stop probe`", id="docker-in-backticks"),
    pytest.param("scripts/run_full_ci.sh", id="run-full-ci"),
    pytest.param("caffeinate -i ./scripts/run_full_ci.sh tests/unit", id="run-full-ci-wrapped"),
    pytest.param("bash scripts/run_full_ci.sh", id="run-full-ci-through-bash"),
    pytest.param("scripts/run_integration_tests.sh tests/api", id="run-integration-tests"),
    pytest.param("make ch-test", id="make-ch-test"),
    pytest.param("make ch-test-down", id="make-ch-test-down"),
    pytest.param("make db", id="make-db"),
    pytest.param("make -C /tmp/x test", id="make-test-dash-C"),
    pytest.param("make check", id="make-check"),
    pytest.param("PUSH_GATE_FULL_SUITE=1 make test", id="make-test-assignment"),
    pytest.param("make bootstrap", id="make-bootstrap"),
    pytest.param("make", id="make-default-goal"),
    pytest.param("make -j4", id="make-default-goal-with-option"),
    pytest.param("poetry install", id="poetry-install"),
    pytest.param("poetry -C .worktrees/x install --no-root", id="poetry-install-dash-C"),
    pytest.param("poetry run pip install lightgbm", id="pip-through-poetry-run"),
    pytest.param("python3 -m pip install requests", id="python-m-pip"),
    pytest.param("cd frontend && npm ci", id="npm-ci"),
    pytest.param("npm --prefix frontend install", id="npm-install-prefix"),
    pytest.param("npm i -D vitest", id="npm-i"),
    pytest.param("echo don't && docker stop probe", id="unlexable-docker"),
    pytest.param(">/tmp/out docker rm -f probe", id="docker-after-leading-redirect"),
    pytest.param("2>/dev/null docker stop probe", id="docker-after-leading-fd-redirect"),
    pytest.param("make test 2>&1 | tail -3", id="make-test-redirected"),
    pytest.param("# note \\\ndocker stop probe", id="docker-after-comment-with-backslash"),
    pytest.param("! docker stop probe", id="docker-after-bang"),
    pytest.param("{ docker stop probe; }", id="docker-in-brace-group"),
    pytest.param("if true; then docker rm probe; fi", id="docker-after-then"),
    pytest.param("for c in $(docker ps -q); do docker stop $c; done", id="docker-in-for-loop"),
    pytest.param("while read c; do make test; done", id="make-test-in-while-loop"),
    pytest.param("if make check; then echo ok; fi", id="make-check-as-condition"),
    pytest.param("make -j 4", id="make-default-goal-with-job-count"),
    pytest.param("make --jobs 4 -s", id="make-default-goal-with-long-job-count"),
    pytest.param('bash -o pipefail -c "docker rm -f probe"', id="docker-inside-bash-o-c"),
    pytest.param('bash -eo pipefail -c "npm ci"', id="npm-ci-inside-bash-clustered-o"),
    pytest.param("caffeinate -s make test", id="make-test-under-caffeinate-flag"),
    pytest.param("env -C /tmp docker rm probe", id="docker-under-env-chdir"),
    pytest.param("stdbuf -oL docker stop probe", id="docker-under-stdbuf"),
    pytest.param("find . -name x -exec docker rm {} \\;", id="docker-through-find-exec"),
    pytest.param("source scripts/run_full_ci.sh", id="run-full-ci-sourced"),
    pytest.param(". scripts/run_integration_tests.sh", id="run-integration-tests-dotted"),
    pytest.param("python3 -m poetry install", id="python-m-poetry"),
    pytest.param("poetry self update", id="poetry-self-update"),
    pytest.param("uv pip install requests", id="uv-pip-install"),
    pytest.param("uv sync", id="uv-sync"),
    pytest.param("python3 -u -m pip install requests", id="python-option-before-m-pip"),
    pytest.param("python3 -mpip install requests", id="python-attached-m-pip"),
    pytest.param("watch 'docker kill probe'", id="docker-quoted-under-watch"),
    pytest.param("cd frontend && npm ic", id="npm-ci-alias"),
    pytest.param("npm rebuild esbuild", id="npm-rebuild"),
    pytest.param("uv run -- make test", id="make-test-after-uv-run-dashdash"),
    pytest.param("uv run --with pytest make check", id="make-check-after-uv-run-option"),
]

ALLOWED = [
    pytest.param("docker ps --format '{{.Names}}'", id="docker-ps"),
    pytest.param("docker inspect transit-test-ch", id="docker-inspect"),
    pytest.param("docker logs --tail 50 transit-test-ch", id="docker-logs"),
    pytest.param("docker compose ps", id="compose-ps"),
    pytest.param(
        "docker compose exec clickhouse clickhouse-client --query 'SELECT count() FROM updates'",
        id="compose-exec-read",
    ),
    pytest.param("docker volume ls", id="volume-ls"),
    pytest.param("docker --context default ps", id="docker-global-option-ps"),
    pytest.param("grep -n docker Makefile", id="grep-docker"),
    pytest.param('rg "docker rm -f" .claude', id="rg-docker-prose"),
    pytest.param('echo "make ch-test"', id="echo-prose"),
    pytest.param("command -v docker >/dev/null || exit 1", id="command-v-docker"),
    pytest.param("git log --oneline -5", id="git-log"),
    pytest.param("make -n check-aggs", id="make-other-target"),
    pytest.param("make git-cleanup", id="make-git-cleanup"),
    pytest.param("poetry run pytest tests/unit -q", id="poetry-run-pytest"),
    pytest.param("poetry env info --path", id="poetry-env-info"),
    pytest.param("npm run typecheck", id="npm-run"),
    pytest.param("npm ls vitest", id="npm-ls"),
    pytest.param("python3 -m pytest tests/unit/test_x.py", id="python-m-pytest"),
    pytest.param("sed -n 1,40p scripts/run_full_ci.sh", id="read-run-full-ci"),
    pytest.param("make lint 2>&1 | tail -3", id="make-other-target-redirected"),
    pytest.param("ls  # then docker stop probe", id="docker-in-comment"),
    pytest.param("docker -H unix:///var/run/docker.sock ps", id="docker-host-flag-ps"),
    pytest.param("docker help", id="docker-help"),
    pytest.param("docker events --since 5m", id="docker-events"),
    pytest.param("if grep -q docker Makefile; then echo yes; fi", id="docker-as-grep-pattern-in-if"),
    pytest.param("for f in *.py; do wc -l $f; done", id="read-in-for-loop"),
    pytest.param('bash -o pipefail -c "git log -1 | cat"', id="read-inside-bash-o-c"),
    pytest.param("find . -name '*.py' -exec grep -l docker {} +", id="read-through-find-exec"),
    pytest.param("make -j 4 lint", id="make-other-target-with-job-count"),
    pytest.param("caffeinate -i python3 -m pytest tests/unit", id="python-m-pytest-under-caffeinate"),
    pytest.param("uv pip list", id="uv-pip-list"),
    pytest.param("python3 -X dev -m pytest tests/unit", id="python-option-before-m-pytest"),
    pytest.param("python3 -c 'import sys' -m pip install x", id="python-c-argv"),
    pytest.param("watch -n 5 'docker ps'", id="docker-ps-under-watch"),
    pytest.param("uv run -- pytest tests/unit", id="pytest-after-uv-run-dashdash"),
    pytest.param("", id="empty"),
]


def _run(command: str) -> subprocess.CompletedProcess[str]:
    payload = json.dumps({"tool_input": {"command": command}})
    return subprocess.run([str(HOOK)], input=payload, text=True, capture_output=True)


@pytest.mark.parametrize("command", BLOCKED)
def test_host_changes_are_blocked(command):
    result = _run(command)
    assert result.returncode == 2, result.stderr
    assert "BLOCKED" in result.stderr


@pytest.mark.parametrize("command", ALLOWED)
def test_reading_is_allowed(command):
    result = _run(command)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("payload", ["", "not json", '{"tool_input": "docker stop x"}', "[]"])
def test_unreadable_input_is_refused(payload):
    result = subprocess.run([str(HOOK)], input=payload, text=True, capture_output=True)
    assert result.returncode == 2


def _makefile_rules() -> dict[str, tuple[list[str], list[str]]]:
    """Each Makefile target's prerequisites and recipe commands, continuation lines joined."""
    rules: dict[str, tuple[list[str], list[str]]] = {}
    current: list[str] = []
    lines = (ROOT / "Makefile").read_text().replace("\\\n", " ").splitlines()
    for line in lines:
        rule = re.match(r"^([A-Za-z0-9_.-]+(?:\s+[A-Za-z0-9_.-]+)*)\s*:(?![=:])(.*)$", line)
        if rule and not line.startswith("\t"):
            prereqs = rule.group(2).split("#", 1)[0].split()
            current = []
            for target in rule.group(1).split():
                rules.setdefault(target, ([], []))[0].extend(prereqs)
                current.append(target)
        elif line.startswith("\t") and current:
            command = line.strip().lstrip("@-+").replace("$(MAKE)", "make").replace("$$", "$")
            for target in current:
                rules[target][1].append(command)
        elif line and not line.startswith("#"):
            current = []
    return rules


def test_host_targets_match_the_makefile():
    rules = _makefile_rules()

    def runs(command: str) -> list[str]:
        words = command.split()
        return words[1:] if words[:1] == ["make"] else []

    host = {
        target
        for target, (_, recipe) in rules.items()
        if any(not runs(c) and guard_reviewer_host.verdict(c) for c in recipe)
    }
    changed = True
    while changed:
        changed = False
        for target, (prereqs, recipe) in rules.items():
            reached = set(prereqs) | {t for c in recipe for t in runs(c)}
            if target not in host and reached & host:
                host.add(target)
                changed = True
    assert host - {".PHONY"} == guard_reviewer_host.HOST_TARGETS
    first = next(target for target in rules if target != ".PHONY")
    assert first == guard_reviewer_host.DEFAULT_GOAL


def test_the_guard_is_registered_in_the_reviewer_frontmatter():
    text = (ROOT / ".claude" / "agents" / "branch-reviewer.md").read_text()
    frontmatter = text.split("---", 2)[1]
    assert "guard-reviewer-host.sh" in frontmatter
    assert "PreToolUse" in frontmatter
