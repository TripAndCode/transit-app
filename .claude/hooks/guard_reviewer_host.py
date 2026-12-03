"""PreToolUse(Bash) hook body for the branch-reviewer subagent: refuse what a
read-only reviewer must not do to the host every session shares.

`.claude/agents/branch-reviewer.md` registers this in its frontmatter, so it runs
only while a reviewer runs. Its Rules bar a reviewer from starting, stopping or
removing a Docker container or volume, directly or through a script or Make target
that does, from running a test that needs a database, and from installing an
environment. This hook refuses those commands:

- `docker`/`docker-compose` with any subcommand outside READ_ONLY_DOCKER. `exec` is
  read-only here because `docker compose exec clickhouse` is how dev ClickHouse is
  read; the dev-store guard judges what such a command writes;
- `scripts/run_full_ci.sh` and `scripts/run_integration_tests.sh`;
- a Make target in HOST_TARGETS;
- a dependency install or change through poetry, npm, pip or uv.

Statements are read with guard_git_shared's lexer, so a newline, `&&`, a backtick, a
line continuation, a shell `-c` script and `eval` are read the same way, a `#`
comment is prose, and a redirect (`>log`, `2>&1`) is no word of the command. A
command counts only in command position: after assignments, wrappers (`env`,
`time`, `xargs` ...) and the reserved words that open a compound command (`if`,
`do`, `{` ...), so `grep -n docker Makefile` passes. A command shlex cannot
tokenize is refused when it names any of them at all. Exit 2 = block, 0 = allow; an
unreadable payload or a crash blocks.

The hook stops a slip, not an adversary. Text it cannot see into passes: a script
piped or here-stringed into a shell, the contents of a script file or of a variable
handed to `sh -c`, a command another program starts (`python -c`, `env -S`, a shell
function), and installs through pnpm or yarn, which this repository does not use.
"""

from __future__ import annotations

import json
import re
import sys

from guard_dev_db import DOCKER_VALUE_FLAGS, normalise_docker
from guard_git_shared import SHELLS, logical_text, shell_tokens, statements

# guard_dev_db compares lowered tokens, where docker's `-H` host flag reads as `-h`.
_DOCKER_VALUE_FLAGS = DOCKER_VALUE_FLAGS | {"-H"}
READ_ONLY_DOCKER = {
    ("ps",),
    ("inspect",),
    ("logs",),
    ("images",),
    ("version",),
    ("info",),
    ("help",),
    ("events",),
    ("wait",),
    ("exec",),
    ("top",),
    ("port",),
    ("stats",),
    ("diff",),
    ("history",),
    ("container", "ls"),
    ("container", "list"),
    ("container", "ps"),
    ("container", "inspect"),
    ("container", "logs"),
    ("container", "exec"),
    ("container", "top"),
    ("container", "port"),
    ("container", "stats"),
    ("container", "diff"),
    ("compose", "ps"),
    ("compose", "logs"),
    ("compose", "config"),
    ("compose", "exec"),
    ("compose", "top"),
    ("compose", "images"),
    ("compose", "ls"),
    ("compose", "port"),
    ("compose", "version"),
    ("volume", "ls"),
    ("volume", "list"),
    ("volume", "inspect"),
    ("network", "ls"),
    ("network", "list"),
    ("network", "inspect"),
    ("image", "ls"),
    ("image", "list"),
    ("image", "inspect"),
    ("image", "history"),
    ("system", "df"),
    ("system", "info"),
    ("system", "events"),
    ("context", "ls"),
    ("context", "show"),
    ("context", "inspect"),
}
# Docker subcommands that take a second word naming the action.
DOCKER_GROUPS = {"container", "compose", "volume", "network", "image", "system", "context"}
# `docker compose` options that take their value as the next token.
COMPOSE_VALUE_FLAGS = {
    "-f",
    "--file",
    "-p",
    "--project-name",
    "--profile",
    "--project-directory",
    "--env-file",
    "--ansi",
    "--progress",
    "--parallel",
}
# The Make targets whose recipe, or a target it runs, starts, stops or removes a
# container, installs an environment, or runs the database suite.
# tests/unit/test_guard_reviewer_host.py derives the set from the Makefile.
HOST_TARGETS = {
    "all",
    "bootstrap",
    "check",
    "ch-test",
    "ch-test-down",
    "db",
    "db-down",
    "frontend-build",
    "frontend-install",
    "geosql-down",
    "geosql-up",
    "install",
    "test",
}
# `make` with no target runs the Makefile's first one.
DEFAULT_GOAL = "all"
HOST_SCRIPTS = {"run_full_ci.sh", "run_integration_tests.sh"}
# npm's subcommands that change node_modules, with their aliases. A worktree's
# node_modules is often a link to the main checkout's.
_NPM_CHANGES = set(
    "ci ic clean-install install-clean isntall-clean install i in ins inst insta instal isnt isnta isntal "
    "isntall add install-test it install-ci-test cit clean-install-test sit uninstall unlink remove rm r un "
    "update up upgrade udpate rebuild rb link ln dedupe ddp prune".split()
)
INSTALLS = {
    "poetry": {"install", "sync", "add", "remove", "update", "lock", "self"},
    "npm": _NPM_CHANGES,
    "pip": {"install", "uninstall"},
    "pip3": {"install", "uninstall"},
    "uv": {"sync", "add", "remove", "lock"},
}
# Options of those tools that take their value as the next token.
INSTALL_VALUE_FLAGS = {"-C", "--directory", "-P", "--project", "--prefix", "-w", "--workspace"}
RUN_VALUE_FLAGS = {"--with", "--with-editable", "--with-requirements", "--python", "-p", "--package", "--extra"}
RUN_VALUE_FLAGS |= {"--group", "--env-file", "--index", "--directory", "--project"}
PYTHON_VALUE_FLAGS = {"-W", "-X"}
MAKE_VALUE_FLAGS = {"-C", "-f", "-I", "-o", "-W", "--directory", "--file", "--makefile", "--include-dir"}
# `make -j 4`: a job or load count is an option's value, never a target.
_MAKE_COUNT = re.compile(r"[0-9.]+")
# Words that run the command after them, each with its options that take their value
# as the next token: the word after a wrapper and its options is in command position.
WRAPPERS: dict[str, set[str]] = {
    "env": {"-u", "--unset", "-C", "--chdir"},
    "time": set(),
    "command": set(),
    "builtin": set(),
    "exec": {"-a"},
    "nohup": set(),
    "setsid": set(),
    "sudo": {"-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-T", "-U"},
    "caffeinate": {"-t", "-w"},
    "nice": {"-n", "--adjustment"},
    "timeout": {"-s", "--signal", "-k", "--kill-after"},
    "stdbuf": {"-i", "-o", "-e"},
    "watch": {"-n", "--interval"},
    "xargs": {"-a", "-d", "-E", "-I", "-J", "-L", "-n", "-P", "-R", "-s", "-S"},
    "source": set(),
    ".": set(),
}
# Reserved words that open or continue a compound command: the word after one is in
# command position (`if docker ...`, `do make test`, `{ npm ci; }`).
SHELL_KEYWORDS = {"!", "{", "if", "then", "elif", "else", "do", "while", "until"}
# Shell options that take their value as the next token; a `-o`/`-O` cluster
# (`-eo pipefail`) does too.
SHELL_VALUE_FLAGS = {"--rcfile", "--init-file"}
FIND_EXEC = {"-exec", "-execdir", "-ok", "-okdir"}
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
# For text shlex cannot tokenize: any of the refused commands named anywhere in it.
_RAW_HOST = re.compile(
    r"\bdocker(?:-compose)?\b|run_full_ci\.sh|run_integration_tests\.sh"
    r"|\bg?make\b[^;&|\n]*?(?<![\w-])(?:" + "|".join(sorted(HOST_TARGETS)) + r")(?![\w-])"
    r"|\b(?:poetry|npm|pip3?|uv)\b[^;&|\n]*?\b(?:install|ci|sync|add|remove|lock|update|uninstall|self)\b"
)

RULE = (
    "branch-reviewer.md's Rules: a reviewer never starts, stops or removes a Docker container or volume, "
    "runs a test that needs a database, or installs an environment. Report the question as an "
    "unconfirmed finding at confidence: low, naming the check that would confirm it."
)


def _command_words(statement: list[str]) -> list[str]:
    """The statement from its command word on, past assignments and wrappers."""
    i = 0
    while i < len(statement):
        word = statement[i]
        name = word.rsplit("/", 1)[-1]
        if _ASSIGNMENT.match(word) or word in SHELL_KEYWORDS:
            i += 1
        elif name == "command" and statement[i + 1 : i + 2] in (["-v"], ["-V"]):
            return []  # `command -v docker` names a command; it runs none
        elif name in WRAPPERS:
            value_flags = WRAPPERS[name]
            i += 1
            while i < len(statement) and (statement[i].startswith("-") or _ASSIGNMENT.match(statement[i])):
                i += 2 if statement[i] in value_flags else 1
            if name == "timeout" and i < len(statement):
                i += 1  # its duration
            if name == "watch":
                # watch joins its operands and hands them to `sh -c`.
                return ["sh", "-c", " ".join(statement[i:])] if i < len(statement) else []
        else:
            return statement[i:]
    return []


def _docker_action(words: list[str]) -> tuple[str, ...]:
    i = 1
    while i < len(words) and words[i].startswith("-"):
        i += 2 if words[i] in _DOCKER_VALUE_FLAGS else 1
    if i >= len(words):
        return ()
    first = words[i]
    if first not in DOCKER_GROUPS:
        return (first,)
    i += 1
    flags = COMPOSE_VALUE_FLAGS if first == "compose" else set()
    while i < len(words) and words[i].startswith("-"):
        i += 2 if words[i] in flags else 1
    return (first, words[i]) if i < len(words) else (first,)


def _make_targets(words: list[str]) -> list[str]:
    targets: list[str] = []
    i = 1
    while i < len(words):
        word = words[i]
        if word in MAKE_VALUE_FLAGS:
            i += 2
            continue
        if not word.startswith("-") and not _ASSIGNMENT.match(word) and not _MAKE_COUNT.fullmatch(word):
            targets.append(word)
        i += 1
    return targets


def _shell_script(words: list[str]) -> str | list[str] | None:
    """What `bash ...` runs: the `-c` script as text, or the script file and its
    arguments as words."""
    inline = False
    j = 1
    while j < len(words):
        word = words[j]
        if word == "--":
            j += 1
            break
        if word.startswith("--"):
            j += 2 if word in SHELL_VALUE_FLAGS else 1
        elif len(word) > 1 and word[0] in "-+":
            inline = inline or (word[0] == "-" and "c" in word[1:])
            j += 2 if word[-1] in "oO" else 1
        else:
            break
    if j >= len(words):
        return None
    return words[j] if inline else words[j:]


def _python_module(words: list[str]) -> list[str] | None:
    """`python [options] -m module args`: the module and its arguments."""
    j = 1
    while j < len(words) and words[j].startswith("-"):
        word = words[j]
        if word == "-m":
            return words[j + 1 :]
        if word.startswith("-m"):
            return [word[2:], *words[j + 1 :]]
        if word.startswith("-c"):
            return None  # the rest is the inline program's argv
        j += 2 if word in PYTHON_VALUE_FLAGS else 1
    return None


def _run_command(words: list[str]) -> list[str]:
    """The command after `poetry run`/`uv run` and their options."""
    j = 0
    while j < len(words) and words[j].startswith("-"):
        if words[j] == "--":
            return words[j + 1 :]
        j += 2 if words[j] in RUN_VALUE_FLAGS else 1
    return words[j:]


def _first_operand(words: list[str]) -> int:
    """The index of the first word after `words[0]` that is not an option or an
    option's value."""
    i = 1
    while i < len(words) and words[i].startswith("-"):
        i += 2 if words[i] in INSTALL_VALUE_FLAGS else 1
    return i


def statement_verdict(statement: list[str]) -> str | None:
    words = normalise_docker(_command_words(statement))
    if not words:
        return None
    name = words[0].rsplit("/", 1)[-1]
    if name in SHELLS:
        script = _shell_script(words)
        if isinstance(script, str):
            return verdict(script)
        # `bash script.sh`: the script is the command.
        return statement_verdict(script) if script else None
    if name == "eval":
        return verdict(" ".join(words[1:]))
    if name == "find":
        for j, word in enumerate(words):
            if word in FIND_EXEC:
                end = next((k for k in range(j + 1, len(words)) if words[k] in {";", "+"}), len(words))
                reason = statement_verdict(words[j + 1 : end])
                if reason:
                    return reason
        return None
    if name.startswith("python"):
        module = _python_module(words)
        return statement_verdict(module) if module else None
    if name == "docker":
        action = _docker_action(words)
        if action and action not in READ_ONLY_DOCKER:
            return f"`docker {' '.join(action)}` changes a container, image, volume or network"
        return None
    if name in HOST_SCRIPTS:
        return f"`{name}` starts and removes its own containers"
    if name in {"make", "gmake"}:
        host = sorted(set(_make_targets(words) or [DEFAULT_GOAL]) & HOST_TARGETS)
        if host:
            return f"`make {' '.join(host)}` starts or stops a container, installs, or runs the database suite"
        return None
    if name in INSTALLS:
        i = _first_operand(words)
        subcommand = words[i] if i < len(words) else None
        if name in {"poetry", "uv"} and subcommand == "run":
            return statement_verdict(_run_command(words[i + 1 :]))
        if name == "uv" and subcommand == "pip":
            return statement_verdict(words[i:])
        if subcommand in INSTALLS[name]:
            return f"`{name} {subcommand}` installs or changes an environment"
    return None


def verdict(command: str) -> str | None:
    command = logical_text(command)
    try:
        tokens = shell_tokens(command)
    except ValueError:
        found = _RAW_HOST.search(command)
        return f"this command could not be parsed and names `{found.group(0)}`" if found else None
    for statement in statements(tokens):
        reason = statement_verdict(statement)
        if reason:
            return reason
    return None


def main() -> int:
    try:
        command = json.load(sys.stdin)["tool_input"]["command"]
        if not isinstance(command, str):
            raise TypeError("command is not a string")
    except (ValueError, KeyError, TypeError, AttributeError):
        sys.stderr.write("BLOCKED: guard-reviewer-host could not read the tool input to judge it.\n")
        return 2
    reason = verdict(command)
    if reason is None:
        return 0
    sys.stderr.write(f"BLOCKED: {reason}. {RULE}\n")
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        sys.stderr.write(f"BLOCKED: guard-reviewer-host failed before it could judge this command ({exc!r}).\n")
        sys.exit(2)
