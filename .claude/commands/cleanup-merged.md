---
name: cleanup-merged
description: Sync main, then safely remove proven-stale local branches, worktrees and their orphaned poetry venvs; optionally repeat in a persistent VPS clone.
---

Run the standard post-merge cleanup. Local cleanup is the default. Optional arguments:

- `--vps <user@host>` repeats the workflow over SSH.
- `--repo <absolute-path>` selects the remote repository (default `/root/transit-app`).
- `--identity <key-path>` adds the SSH identity. Never print or read the key.

## 1. Protect active work

1. Record `git status --porcelain`, the current branch, and `git worktree list
   --porcelain`. Path names may be shown; never print credential-file contents.
2. A dirty worktree is never deleted.
3. If the current branch is not `main`, query its exact head with `gh pr list --head
   <branch> --state all`. Switch the persistent checkout to `main` only when its PR is
   `MERGED`, no open PR exists, and the checkout has no changes. Otherwise leave the
   current branch checked out and continue; the cleanup script will retain it.

## 2. Sync the base without rewriting work

1. Run `git fetch --prune origin`.
2. Compare `main...origin/main`. If local `main` is ahead, stop: those commits need
   human inspection. If `main` is checked out in a worktree, require that worktree to
   be clean, then fast-forward it with `git merge --ff-only origin/main`. If it is
   not checked out, advance the ref only when it is strictly
   behind `origin/main`.
3. Do not sync `production`; it is a deliberate deployment-promotion branch.

## 3. Plan, apply, verify

Run from the target repository:

```bash
python3 scripts/cleanup_git_state.py
python3 scripts/cleanup_git_state.py --apply --protect <peer-branch> ...
python3 scripts/daily_git_hygiene.py --venvs-only
python3 scripts/daily_git_hygiene.py --venvs-only --apply
```

Each pair is a dry run followed by its apply. Before the first apply, read every
`DELETE` row. The apply repeats `--protect <branch>`, once per branch, for each row
whose branch this session did not create or cannot show it created. The exception is
an owner request in this turn to sweep every merged worktree. A merged, recoverable tip
proves the commits are safe, not that the worktree is unowned. Another session may
still be working in it, and AGENTS.md forbids touching another session's worktree.
`--protect` takes branch names only, so a detached-HEAD `DELETE` row cannot be
protected. When such a row is not this session's, skip the `cleanup_git_state.py`
apply. Remove only this session's own rows with `git worktree remove` (no `--force`)
and `git branch -D`, stopping on any error. Then run the `--venvs-only` pair, so its
recheck sees those worktrees gone, and report the detached row.

The applies may run without another interactive confirmation when cleanup was the
requested task: the first rechecks each
tip and worktree immediately before deletion, and the second removes only poetry venvs
that no remaining worktree owns, after the same recheck. Stop on any error; never substitute
`--force` worktree removal or hand-delete a directory or venv.

Verify with `git status --porcelain`, `git branch --list`, and `git worktree list
--porcelain`. Report deleted and retained state separately, including pruned venvs.

## 4. Optional VPS clone

When `--vps` was supplied, repeat Steps 1–3 through one non-interactive SSH session in
the requested remote repo. Shell-quote the repo, target, and identity as data. The
remote clone must already contain `scripts/cleanup_git_state.py`; if it does not, sync
`main` first and stop if the script is still absent.

## Boundaries

- Delete only entries marked `DELETE` by `cleanup_git_state.py` or by
  `daily_git_hygiene.py --venvs-only`. Of the first, delete only this session's own
  branches unless the owner asked for a full sweep (Step 3). The owner's scheduled
  `daily_git_hygiene.py` run is such a sweep, configured by the owner. Every `--apply`
  an agent runs is bound by this rule.
- Never delete remote/GitHub branches, push, force-push, reset, stash, or discard files.
- `main`, `production`, the invoking and primary worktrees, a branch checked out in
  more than one worktree, `/review-pr` worktrees (`.worktrees/review-*`), open PRs,
  dirty/locked worktrees, and unmerged work are retained. A local tip that differs from its merged
  PR head is retained unless that head descends from it (a pre-merge snapshot).
- A linked worktree under 24h old (its `.git` file's mtime) whose tip adds nothing to
  the base is retained too, unless a PR of that branch has that exact head: a session
  may have cut it a moment ago and not committed yet.
- Additional named keepers use `--protect <branch>`; do not weaken the built-in rules.
