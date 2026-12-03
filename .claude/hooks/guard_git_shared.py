"""PreToolUse(Bash) hook body: refuse the git commands that damage a shared clone.

Several sessions, each in its own worktree, share one clone: one stash stack, one
`main`, one remote. AGENTS.md forbids three commands outright, and this hook refuses
them so a session cannot run one by mistake:

- a push that lands on `main`: a `main` destination in any refspec (`main`,
  `HEAD:main`, `feature:refs/heads/main`, `:main`, `--delete origin main`),
  `--all`/`--mirror`/`--branches`, or a push of the current branch (`HEAD`, `@`, or
  no refspec at all) while `main` is the checked-out branch of the directory the push
  runs in. A tags-only push (`--tags` without `--follow-tags`) moves no branch and
  passes there;
- a force-push spelled `--force`, `-f` or `+refspec`, which can drop commits another
  session pushed. `--force-with-lease` on its own is the sanctioned spelling and
  passes; `--force` written beside it is refused all the same, so the lease form is
  the only one a session learns to write;
- `git stash pop`, `drop` or `clear`, which rewrite the one stash stack every worktree
  sees. `stash apply`, `list`, `show`, `branch` and `push` leave the other entries
  alone and pass.

Reads the tool input JSON on stdin; exit 2 = block, 0 = allow. An unreadable payload
is refused, as the dev-store guard does.

Decisions are made on shlex-tokenized statements, so a `git` reached through `-C`, a
global option, a wrapper (`time`, `env`), `&&`/`;`/`|` or a newline, a backtick
substitution, a shell `-c` script or `eval` is read the same way, and a statement
continued over a backslash-newline is read whole, while the words inside a commit
message, a grep pattern, an echo or a `#` comment are prose and pass. A comment
opens only at a `#` that starts a word and ends at its newline, a backslash before
it notwithstanding, as in the shell. A redirect (`2>&1`, `&>log`, `>/dev/null`) is
no argument on either path: its operator, target and descriptor are dropped and
the words after it still belong to the command. A command shlex cannot tokenize (an
unbalanced quote, usually an apostrophe) is read line by line for the same shapes
instead. Its quoting is unknown there, so a push's arguments end where a statement
does or at a `#` that starts a word, a push written after such a `#` is still read,
and a push of the checked-out branch is refused when the text holds a `cd` or `-C`,
because the directory it runs in is then unknown.

Known gaps, still allowed: a destination that is computed (`git push origin
"$BRANCH"`) or written as `heads/main` rather than `main` or `refs/heads/main`, a
script runner outside sh/bash/zsh/dash/ksh `-c` and `eval`, a `cd` whose target is
computed, bare or `-` (home and the previous directory), or inside a subshell, and
a git alias, and a command substitution inside double quotes
(`echo "$(git push origin main)"`), which is left unread because a commit message
built with `"$(cat <<'EOF' ...)"` names forbidden commands as prose. shlex keeps no
trace of quoting, so a quoted argument made only of redirect characters (`'>'`) is
taken for a redirect and hides the word after it, and a digit-only word just before
a redirect is taken for its descriptor. A heredoc body line is read as a statement
like any other, so prose there can block instead; put such text in a file. A crash
inside this module blocks rather than allows, since an unchecked command is the
failure this hook exists to prevent.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys

PROTECTED = {"main", "refs/heads/main"}
# Refspec sources that name whatever branch is checked out.
CURRENT_BRANCH = {"HEAD", "@"}
# Global git options that take their value as the next token, ahead of the subcommand.
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source"}
# Push options that take their value as the next token.
PUSH_VALUE_OPTIONS = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
# git accepts any unambiguous prefix of a long option (`--mirr`), so the ones this
# hook reads are resolved against the full list rather than matched literally.
PUSH_LONG_OPTIONS = (
    "--all",
    "--atomic",
    "--branches",
    "--delete",
    "--dry-run",
    "--exec",
    "--follow-tags",
    "--force",
    "--force-if-includes",
    "--force-with-lease",
    "--ipv4",
    "--ipv6",
    "--mirror",
    "--no-verify",
    "--porcelain",
    "--progress",
    "--prune",
    "--push-option",
    "--quiet",
    "--receive-pack",
    "--recurse-submodules",
    "--repo",
    "--set-upstream",
    "--signed",
    "--tags",
    "--thin",
    "--verbose",
    "--verify",
)
# Stash options that take their value as the next token, so the value is not read as
# the stash subcommand (`git stash -m pop` saves with the message "pop").
STASH_VALUE_OPTIONS = {"-m", "--message"}
STASH_REWRITES = {"pop", "drop", "clear"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
# A backtick opens or closes a command substitution, whose command runs.
OPERATOR_CHARS = "();<>|&`\n"
# Characters that end a statement. A redirect that carries one of them (`2>&1`,
# `&>`, `>|`) ends none, so the arguments written after it still belong to the
# command before it.
_STATEMENT_END = set(";|&()`\n")
_REDIRECT_OPS = re.compile(r">&|<&|&>|>\|")

# For text shlex cannot tokenize: git, optional global options (with a value that is
# not itself the subcommand), then the subcommand.
_RAW_GIT = r"\bgit\b(?:\s+-\S+(?:\s+(?!push\b|stash\b)[^-\s]\S*)?)*"
RAW_STASH = re.compile(_RAW_GIT + r"\s+stash\s+(?:-\S+\s+)*['\"]?(pop|drop|clear)\b")
# A push's own arguments on an unlexed line end where a statement does, as in
# `statements`, or at a `#` that starts a word.
_RAW_STATEMENT_END = "[" + re.escape("".join(sorted(_STATEMENT_END))) + "]"
RAW_PUSH = re.compile(_RAW_GIT + r"\s+push\b(.*?)(?=\s*" + _RAW_STATEMENT_END + r"|\s+#|$)")
# A redirect on an unlexed line: a descriptor number that starts a word, the operator,
# and the file or descriptor it names (`2>&1`, `&>log`, `main>/dev/null`).
_RAW_REDIRECTION = re.compile(r"(?:(?<=\s)\d+)?(?:&>>?|[<>]+[&|]?)\s*[^\s;&|()<>`]*")
# A `cd` or `-C` in unlexed text moves where a push runs to a directory left unread.
RAW_MOVES = re.compile(r"(?:^|[\s;&|(`])cd\b|\s-C")
# Characters after which a `#` starts a word, and so a comment.
_WORD_BOUNDARY = " \t\n;&|()<>`"


def logical_text(text: str) -> str:
    """The text as the shell reads its statements: each backslash-newline line
    continuation dropped (outside quotes and inside double quotes; a backslash is
    literal inside single quotes) and each `#` comment removed up to, not including,
    its newline."""
    out: list[str] = []
    quote: str | None = None
    word_start = True
    i = 0
    while i < len(text):
        ch = text[i]
        if quote == "'":
            out.append(ch)
            if ch == "'":
                quote = None
        elif ch == "\\" and i + 1 < len(text):
            if text[i + 1] != "\n":
                out.append(text[i : i + 2])
                word_start = False
            i += 2
            continue
        elif ch == "#" and quote is None and word_start:
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
            continue
        else:
            out.append(ch)
            if quote is None and ch in "'\"":
                quote = ch
            elif ch == quote:
                quote = None
            word_start = quote is None and ch in _WORD_BOUNDARY
        i += 1
    return "".join(out)


def shell_tokens(text: str) -> list[str]:
    """Shell words and operator runs of `logical_text` output. A newline ends a
    statement like `;` (shlex treats it as whitespace), so it is an operator here;
    one inside quotes stays content. Comments are already gone, and shlex's own
    commenter would also cut a word at a `#` inside it, so it is off."""
    lexer = shlex.shlex(text, posix=True, punctuation_chars=OPERATOR_CHARS)
    lexer.commenters = ""
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    return list(lexer)


def _ends_statement(token: str) -> bool:
    if not token or not set(token) <= set(OPERATOR_CHARS):
        return False
    return bool(set(_REDIRECT_OPS.sub("", token)) & _STATEMENT_END)


def _without_redirects(statement: list[str]) -> list[str]:
    """`statement` with each redirect taken out: the operator, the file or
    descriptor it names, and a descriptor number written before it (`2>&1`), none of
    which is an argument of the command."""
    out: list[str] = []
    tokens = iter(statement)
    for token in tokens:
        if set(token) <= set(OPERATOR_CHARS) and set(token) & set("<>"):
            if out and out[-1].isdigit():
                out.pop()
            next(tokens, None)
            continue
        out.append(token)
    return out


def statements(tokens: list[str]) -> list[list[str]]:
    out: list[list[str]] = []
    current: list[str] = []
    for token in [*tokens, ";"]:
        if _ends_statement(token):
            words = _without_redirects(current)
            if words:
                out.append(words)
            current = []
        else:
            current.append(token)
    return out


def _resolve(base: str, path: str) -> str:
    return os.path.join(base, os.path.expanduser(path))


def current_branch(directory: str) -> str | None:
    """The branch checked out in `directory`, or None when that cannot be read (no
    repository there, a detached HEAD, a missing directory)."""
    try:
        result = subprocess.run(
            ["git", "-C", directory, "symbolic-ref", "--short", "-q", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def stash_verdict(args: list[str]) -> str | None:
    k = 0
    while k < len(args) and args[k].startswith("-"):
        k += 2 if args[k] in STASH_VALUE_OPTIONS else 1
    if k < len(args) and args[k] in STASH_REWRITES:
        return (
            f"git stash {args[k]} — the stash stack is shared by every worktree of this clone, and this rewrites it. "
            "Restore an entry with `git stash apply <sha>` and set work aside with a WIP commit instead (AGENTS.md)."
        )
    return None


def _long_option(name: str) -> str:
    """`name` resolved the way git resolves it: itself when it is a full option, else
    the one option it is an unambiguous prefix of, else unchanged."""
    if name in PUSH_LONG_OPTIONS:
        return name
    candidates = [option for option in PUSH_LONG_OPTIONS if option.startswith(name)]
    return candidates[0] if len(candidates) == 1 else name


def _push_shape(args: list[str]) -> tuple[bool, bool, bool, list[str]]:
    """(force, everything, tags_only, destinations) of a push's arguments. `force` is
    the unleased spelling only: `--force`, a short cluster holding `f`, or `+refspec`.
    `everything` covers `--all`/`--mirror`/`--branches` and the refspecs that push every
    branch without naming one: a `*` pattern and the bare matching `:`. With `--repo`
    the remote is not a positional, so every positional is a refspec."""
    force = everything = tags = follow_tags = repo_given = False
    positionals: list[str] = []
    k = 0
    while k < len(args):
        arg = args[k]
        if arg == "--":
            positionals.extend(args[k + 1 :])
            break
        if arg.startswith("--"):
            name = _long_option(arg.split("=", 1)[0])
            if name in PUSH_VALUE_OPTIONS and "=" not in arg:
                repo_given = repo_given or name == "--repo"
                k += 2
                continue
            if name == "--force":
                force = True
            elif name in ("--all", "--mirror", "--branches"):
                everything = True
            elif name == "--tags":
                tags = True
            elif name == "--follow-tags":
                follow_tags = True
            elif name == "--repo":
                repo_given = True
            k += 1
            continue
        if arg.startswith("-") and len(arg) > 1:
            # In a short cluster everything after `o` is that option's value, so only
            # the letters before it are flags; a bare trailing `o` takes the next token.
            flags, has_o, value = arg[1:].partition("o")
            if "f" in flags:
                force = True
            k += 2 if has_o and not value else 1
            continue
        positionals.append(arg)
        k += 1
    destinations = []
    for spec in positionals if repo_given else positionals[1:]:
        if spec.startswith("+"):
            force = True
            spec = spec[1:]
        destination = spec.split(":", 1)[1] if ":" in spec else spec
        if destination == "" or "*" in destination:
            everything = True
        destinations.append(destination)
    return force, everything, tags and not follow_tags, destinations


def _lands_on_main(detail: str) -> str:
    return (
        f"git push — this push lands on `main` ({detail}). `main` moves only by squash-merging a reviewed PR "
        "(AGENTS.md): push the branch and open a draft PR."
    )


_FORCE = (
    "git push — `--force`, `-f` or a `+refspec` can drop commits another session pushed. "
    "Write `git push --force-with-lease origin <branch>` instead, and only on a branch this session created "
    "(AGENTS.md)."
)


_UNKNOWN_CHECKOUT = (
    "git push — this command cannot be tokenized (an unbalanced quote) and moves with `cd` or `-C`, so the branch "
    "this push sends is unknown. Name the branch (`git push origin <branch>`) or balance the quote."
)


def push_verdict(args: list[str], where: str | None) -> str | None:
    """`where` is the directory the push runs in, or None when it cannot be read."""
    force, everything, tags_only, destinations = _push_shape(args)
    if everything:
        return _lands_on_main("--all, --mirror, --branches, a `*` refspec or a bare `:` pushes every branch")
    for destination in destinations:
        if destination in PROTECTED:
            return _lands_on_main(f"destination `{destination}`")
    current = [d for d in destinations if d in CURRENT_BRANCH]
    pushes_checked_out_branch = bool(current) or (not destinations and not tags_only)
    if pushes_checked_out_branch:
        if where is None:
            return _UNKNOWN_CHECKOUT
        if current_branch(where) == "main":
            how = f"`{current[0]}` names it" if current else "no refspec was given"
            return _lands_on_main(f"`main` is checked out in {where} and {how}")
    if force:
        return _FORCE
    return None


def git_verdict(statement: list[str], cwd: str) -> str | None:
    """Every token naming git counts wherever it sits, so a wrapper in front of it
    (`time`, `env`, `sudo`) or a second git on the same line does not hide it."""
    for i, token in enumerate(statement):
        if token.rsplit("/", 1)[-1] != "git":
            continue
        j, directory = i + 1, None
        while j < len(statement) and statement[j].startswith("-"):
            option = statement[j]
            if option in GIT_VALUE_OPTIONS:
                if option == "-C" and j + 1 < len(statement):
                    directory = statement[j + 1]
                j += 2
            else:
                if option.startswith("-C") and len(option) > 2:
                    directory = option[2:]
                j += 1
        if j >= len(statement):
            continue
        subcommand, args = statement[j], statement[j + 1 :]
        where = _resolve(cwd, directory) if directory else cwd
        reason = None
        if subcommand == "stash":
            reason = stash_verdict(args)
        elif subcommand == "push":
            reason = push_verdict(args, where)
        if reason:
            return reason
    return None


def nested_verdict(statement: list[str], cwd: str) -> str | None:
    """A script handed to a shell's `-c` (alone or in a cluster such as `-lc`) or to
    `eval` is a command line of its own."""
    for i, token in enumerate(statement):
        name = token.rsplit("/", 1)[-1]
        if name in SHELLS:
            for j in range(i + 1, len(statement) - 1):
                flag = statement[j]
                if not flag.startswith("-"):
                    break
                if not flag.startswith("--") and "c" in flag[1:]:
                    return verdict(statement[j + 1], cwd)
        elif name == "eval":
            return verdict(" ".join(statement[i + 1 :]), cwd)
    return None


def raw_verdict(command: str, cwd: str) -> str | None:
    # The quote that made the text unlexable leaves its quoting unknown, so every
    # backslash-newline is read as a continuation.
    where = None if RAW_MOVES.search(command) else cwd
    for line in _RAW_REDIRECTION.sub(" ", command.replace("\\\n", "")).splitlines():
        stash = RAW_STASH.search(line)
        if stash:
            return stash_verdict([stash.group(1)])
        for push in RAW_PUSH.finditer(line):
            reason = push_verdict([word.strip("'\"") for word in push.group(1).split()], where)
            if reason:
                return reason
    return None


def verdict(command: str, cwd: str) -> str | None:
    """The reason to block `command`, or None. `cwd` is where it runs; a `cd` in an
    earlier statement moves it for the statements after."""
    command = logical_text(command)
    try:
        tokens = shell_tokens(command)
    except ValueError:
        return raw_verdict(command, cwd)
    for statement in statements(tokens):
        reason = nested_verdict(statement, cwd) or git_verdict(statement, cwd)
        if reason:
            return reason
        if statement[0] == "cd" and len(statement) > 1 and not statement[1].startswith("-"):
            cwd = _resolve(cwd, statement[1])
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        command = payload["tool_input"]["command"]
        if not isinstance(command, str):
            raise TypeError("command is not a string")
        cwd = payload.get("cwd")
    except (ValueError, KeyError, TypeError, AttributeError):
        sys.stderr.write("BLOCKED: guard-git-shared could not read the tool input, so it cannot tell what this runs.\n")
        return 2
    reason = verdict(command, cwd if isinstance(cwd, str) and cwd else os.getcwd())
    if reason is None:
        return 0
    sys.stderr.write(f"BLOCKED: {reason}\n")
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        sys.stderr.write(f"BLOCKED: guard-git-shared failed before it could judge this command ({exc!r}).\n")
        sys.exit(2)
