# .claude/

Claude Code's project setup for this repository: slash commands, subagents, skills and hooks.
This page is a map. No command loads it, so the rule is always the file it points to.

| Folder | Holds |
|---|---|
| `commands/` | Workflows you start yourself, as `/name`. |
| `agents/` | Subagents those workflows dispatch. |
| `skills/` | Background knowledge a session loads when the task needs it. |
| `hooks/` | Guards that run before Bash commands and refuse unsafe ones. |

## Commands

Pick a command by whose code it touches. Only your own branch can be fixed in place. No command
commits or pushes without an explicit go-ahead.

### Your own branch or PR

| Command | What it does |
|---|---|
| `/work-issues` | Coordinates authorized issue work: one worker per worktree, completion notifications, private handoffs. |
| `/review-branch` | Reviews the branch against `main` from one prepared diff. Normal changes get two reviewers in one pass. It fixes its own Major findings, at most two rounds, and never commits or pushes. |
| `/pr-github` | Posts chosen review findings as inline PR comments. It also owns the PR-description style. |
| `/address-my-pr-comments` | Triages unresolved threads on your PR against the current code. It drafts fixes and replies, and posts each only after you approve it. |
| `/cleanup-merged` | After a merge: syncs `main`, then removes only local branches and worktrees proven stale. It never deletes a GitHub branch. |

Typical flow: `/review-branch` → `/pr-github` → reviewer replies → `/address-my-pr-comments` →
merge → `/cleanup-merged`.

### A PR you did not author

| Command | What it does |
|---|---|
| `/review-pr` | Checks the PR out into `.worktrees/review-<branch>` and reviews it with `/review-branch`'s routing. It reports in the terminal and posts nothing unless asked. |
| `/follow-up-pr-review` | Revisits the threads you opened, and scans the commits pushed since your last look. Replies are posted only after you approve each one. |

Typical flow: `/review-pr <n>` → author replies or pushes → `/follow-up-pr-review <n>`.
The follow-up takes its baseline from the `/review-pr` worktree's head. If that worktree is gone,
it skips the delta scan.

No command resolves a review thread. That stays a manual step in the GitHub UI.

### Scripts behind the commands

The commands call versioned scripts, so every checkout applies the same rules.

| Script | Role |
|---|---|
| `scripts/prepare_review.py` | Builds the private diff and the JSON manifest that route a review. Commands read its output instead of recounting files or lines. |
| `scripts/comment_lint.py` | Feeds the `comments` review dimension: unchanged comments beside changed code, and new banners, line-number references and the like. Python, TypeScript and JavaScript only. |
| `scripts/cleanup_git_state.py` | The deletion authority for `/cleanup-merged`. Dry run by default; it rechecks state before applying. |
| `scripts/daily_git_hygiene.py` | Prunes poetry virtualenvs that no worktree owns. `make git-cleanup` runs it after the cleanup script. |
| `scripts/run_agent_check.py` | An optional runner for background checks. It captures output privately and keeps the exit status. |

## Agents

| Agent | Role | Tools |
|---|---|---|
| `issue-worker` | Implements one assigned issue in its own worktree and returns verification evidence. | Read, Grep, Glob, Bash, Edit, Write |
| `branch-reviewer` | Reviews a prepared diff along the dimensions it is given. Its file is the source of truth for every dimension. | Read, Grep, Glob, Bash |

## Hooks

`AGENTS.md` holds the rules. The hooks are a partial net under them, not a guarantee. Each hook's
module docstring describes what it blocks and its known gaps.

| Hook | Refuses |
|---|---|
| `guard-dev-db.sh` → `guard_dev_db.py` | Writes and volume teardowns against the dev databases. Its block message shows how to aim a command at the throwaway pair. |
| `guard-git-shared.sh` → `guard_git_shared.py` | A push that lands on `main`, a force-push other than `--force-with-lease`, and `git stash pop`/`drop`/`clear`. |
| `guard-push-quality.sh` | A push whose static or frontend checks fail. The step timeouts live in the script, and `tests/unit/test_guard_push_quality_hook.py` checks that they fit its settings entry. |
| `guard-reviewer-host.sh` → `guard_reviewer_host.py` | While a `branch-reviewer` runs: container lifecycle commands, the database suite and environment installs. It is registered in that agent's frontmatter. |

A push that times out without a test failure points at the host, not the code. Fix that before
weakening the gate.

`.codex/hooks.json` applies to a whole Codex session, so a Codex reviewer follows the agent file's
prose alone.

## Settings

- `settings.json` turns on automatic compaction at a 200,000-token window. It also disables the
  duplicate `superpowers@superpowers-marketplace` plugin.
- Host-only permissions go in the ignored `settings.local.json`. Never commit that file.

## New clones

Run `make hooks` once in a new persistent clone, or `make bootstrap`, which includes it. It installs
the mandatory gitleaks pre-commit hook and fails loudly if it can't. Worktrees share the clone's
`.git/hooks`, so one run covers them all. `make doctor` reports whether the hook is installed.

The virtualenv pruning assumes one clone of this project per host. A second, independent clone's
venvs would look orphaned to it.
