"""Tests for conservative local branch/worktree cleanup."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "cleanup_git_state.py"
SPEC = importlib.util.spec_from_file_location("cleanup_git_state", SCRIPT)
assert SPEC and SPEC.loader
cleanup = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = cleanup
SPEC.loader.exec_module(cleanup)


def git(repo: Path, *args: str) -> str:
    """Run Git in a temporary fixture repository."""

    return subprocess.run(
        ("git", "-C", str(repo), *args),
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """Create a repository whose local main exactly matches origin/main."""

    remote = tmp_path / "remote.git"
    repo = tmp_path / "repo"
    git(tmp_path, "init", "--bare", str(remote))
    git(tmp_path, "init", "-b", "main", str(repo))
    git(repo, "config", "user.name", "Cleanup Test")
    git(repo, "config", "user.email", "cleanup@example.com")
    (repo / "tracked.txt").write_text("main\n", encoding="utf-8")
    git(repo, "add", "tracked.txt")
    git(repo, "commit", "-m", "initial")
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-u", "origin", "main")
    # `init --bare` points HEAD at the environment's `init.defaultBranch`
    # (unset in some CI images, defaulting to "master"), independent of
    # which branch actually gets pushed here. Left unpinned, a later
    # `git clone` of this bare repo checks out that stale HEAD target
    # instead of "main" — if no such ref exists, the clone lands on an
    # unborn branch under that name, so a subsequent `git push origin
    # main` in the clone fails with "src refspec main does not match
    # any" (the clone's current branch was never actually named "main").
    git(remote, "symbolic-ref", "HEAD", "refs/heads/main")
    return repo


def age_worktrees(*paths: Path) -> None:
    """Make each worktree look two days old: a fresh one is kept on purpose."""
    two_days_ago = time.time() - 2 * 24 * 3600
    for path in paths:
        os.utime(path / ".git", (two_days_ago, two_days_ago))


def facts(**overrides: object):
    """Build minimal facts for decision-table tests."""

    values: dict[str, object] = {
        "branch": "feature",
        "head": "a" * 40,
        "protected": False,
        "current": False,
        "ancestor_of_base": False,
        "tree_matches_base": False,
        "pull_requests": (),
        "worktree": None,
        "dirty": False,
        "head_prs": (),
        "ancestor_of_merged": (),
    }
    values.update(overrides)
    return cleanup.BranchFacts(**values)


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"protected": True}, "protected"),
        ({"current": True}, "invoking worktree"),
        ({"primary": True}, "primary worktree"),
        ({"pull_requests": (cleanup.PullRequest(10, "OPEN", "a" * 40),)}, "open PR #10"),
        (
            {"worktree": cleanup.Worktree(Path("/tmp/locked"), "feature", locked=True)},
            "worktree is locked",
        ),
        (
            {"worktree": cleanup.Worktree(Path("/tmp/dirty"), "feature"), "dirty": True},
            "uncommitted or untracked",
        ),
    ],
)
def test_protected_or_active_state_is_retained(overrides: dict[str, object], reason: str):
    """No recoverability evidence may override active local state."""

    decision = cleanup.decide_branch(facts(ancestor_of_base=True, **overrides))

    assert decision.action == "keep"
    assert reason in decision.reason


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"ancestor_of_base": True}, "ancestor"),
        ({"tree_matches_base": True}, "tree is identical"),
        (
            {"pull_requests": (cleanup.PullRequest(20, "MERGED", "a" * 40),)},
            "merged PR #20",
        ),
    ],
)
def test_only_recoverable_branch_tips_are_deletable(overrides: dict[str, object], reason: str):
    """Ancestry, equal content, or an exact merged PR head proves recoverability."""

    decision = cleanup.decide_branch(facts(**overrides))

    assert decision.action == "delete"
    assert reason in decision.reason


@pytest.mark.parametrize(
    ("pull_requests", "reason"),
    [
        ((cleanup.PullRequest(30, "MERGED", "b" * 40),), "local tip differs"),
        ((cleanup.PullRequest(31, "CLOSED", "a" * 40),), "unmerged closed PR #31"),
        ((), "unique local work"),
    ],
)
def test_unrecoverable_commits_are_retained(pull_requests: tuple[object, ...], reason: str):
    """A merged branch name alone cannot justify deleting a changed local tip."""

    decision = cleanup.decide_branch(facts(pull_requests=pull_requests))

    assert decision.action == "keep"
    assert reason in decision.reason


def test_a_tip_matching_a_merged_pr_opened_from_another_branch_is_deletable():
    """A renamed local branch is still recoverable from the merged PR's permanent head ref."""

    decision = cleanup.decide_branch(
        facts(branch="w571-rebase", head_prs=(cleanup.PullRequest(571, "MERGED", "a" * 40),))
    )

    assert decision.action == "delete"
    assert "merged PR #571" in decision.reason


def test_a_tip_that_heads_an_open_pr_under_another_name_is_retained():
    """Commits outside the base that an open PR is built on stay, whatever the branch is called."""

    decision = cleanup.decide_branch(facts(head_prs=(cleanup.PullRequest(640, "OPEN", "a" * 40),)))

    assert decision.action == "keep"
    assert "open PR #640" in decision.reason


def test_a_fresh_worktree_with_no_commits_and_no_pr_is_retained():
    """A worktree cut from main a moment ago has no commits of its own yet, so its
    tip is already in the base; another session may be starting work there."""

    decision = cleanup.decide_branch(
        facts(ancestor_of_base=True, worktree=cleanup.Worktree(Path("/w"), "feature"), worktree_age_hours=0.5)
    )

    assert decision.action == "keep"
    assert "under 24h" in decision.reason


def test_a_fresh_worktree_at_a_tip_another_branchs_pr_merged_is_retained():
    """main -> production sync PRs end with their head at main's tip, so a branch
    cut from main right after one shares that tip without being that PR's work."""

    decision = cleanup.decide_branch(
        facts(
            ancestor_of_base=True,
            worktree=cleanup.Worktree(Path("/w"), "feature"),
            worktree_age_hours=0.5,
            head_prs=(cleanup.PullRequest(593, "MERGED", "a" * 40),),
        )
    )

    assert decision.action == "keep"
    assert "no PR of this branch" in decision.reason


def test_a_fresh_worktree_reusing_an_old_branch_name_is_retained():
    """A merged PR under the same name proves nothing about a new tip."""

    decision = cleanup.decide_branch(
        facts(
            ancestor_of_base=True,
            worktree=cleanup.Worktree(Path("/w"), "feature"),
            worktree_age_hours=0.5,
            pull_requests=(cleanup.PullRequest(1200, "MERGED", "b" * 40),),
        )
    )

    assert decision.action == "keep"


def test_the_primary_checkout_has_no_creation_age(tmp_path: Path):
    """The primary checkout's .git is a directory that ordinary git commands touch."""

    (tmp_path / ".git").mkdir()
    assert cleanup.worktree_age_hours(cleanup.Worktree(tmp_path, "main")) is None


def test_a_day_old_worktree_with_no_commits_and_no_pr_is_deletable():
    decision = cleanup.decide_branch(
        facts(ancestor_of_base=True, worktree=cleanup.Worktree(Path("/w"), "feature"), worktree_age_hours=30)
    )

    assert decision.action == "delete"


def test_a_fresh_worktree_of_a_merged_pr_is_deletable():
    """A merged PR is the evidence that the work is done, however new the checkout."""

    decision = cleanup.decide_branch(
        facts(
            tree_matches_base=True,
            worktree=cleanup.Worktree(Path("/w"), "feature"),
            worktree_age_hours=0.5,
            pull_requests=(cleanup.PullRequest(1336, "MERGED", "a" * 40),),
        )
    )

    assert decision.action == "delete"


def test_a_base_tip_is_deletable_even_when_an_open_pr_is_headed_there():
    """A release PR headed at main does not pin every local branch that points at main."""

    decision = cleanup.decide_branch(
        facts(ancestor_of_base=True, head_prs=(cleanup.PullRequest(593, "OPEN", "a" * 40),))
    )

    assert decision.action == "delete"
    assert "ancestor of the base" in decision.reason


def test_a_base_tip_worktree_is_retained_while_an_open_pr_is_headed_there():
    """A reviewer of that PR may be standing in the worktree, whatever its branch is called."""

    decision = cleanup.decide_branch(
        facts(
            ancestor_of_base=True,
            worktree=cleanup.Worktree(Path("/tmp/release-prep"), "release-prep"),
            head_prs=(cleanup.PullRequest(593, "OPEN", "a" * 40),),
        )
    )

    assert decision.action == "keep"
    assert "open PR #593" in decision.reason


def test_a_pre_merge_snapshot_of_a_merged_pr_is_deletable():
    """Every commit of a tip that the merged PR head descends from is in that PR."""

    decision = cleanup.decide_branch(
        facts(pull_requests=(cleanup.PullRequest(616, "MERGED", "b" * 40),), ancestor_of_merged=(616,))
    )

    assert decision.action == "delete"
    assert "ancestor of merged PR #616" in decision.reason


def detached(**overrides: object):
    """Build minimal facts for a detached-HEAD worktree."""

    values: dict[str, object] = {
        "worktree": cleanup.Worktree(Path("/tmp/detached"), None, head="c" * 40),
        "primary": False,
        "current": False,
        "dirty": False,
        "review": False,
        "ancestor_of_base": False,
        "tree_matches_base": False,
        "head_prs": (),
        "ancestor_of_merged": (),
    }
    values.update(overrides)
    return cleanup.DetachedFacts(**values)


@pytest.mark.parametrize(
    ("overrides", "action", "reason"),
    [
        ({"ancestor_of_base": True}, "delete", "ancestor of the base"),
        ({"tree_matches_base": True}, "delete", "tree is identical"),
        ({"head_prs": (cleanup.PullRequest(627, "MERGED", "c" * 40),)}, "delete", "merged PR #627"),
        ({"ancestor_of_merged": (633, 634)}, "delete", "ancestor of merged PR #633, #634"),
        ({}, "keep", "no recoverability evidence"),
        ({"ancestor_of_base": True, "primary": True}, "keep", "primary worktree"),
        ({"ancestor_of_base": True, "current": True}, "keep", "invoking worktree"),
        ({"ancestor_of_base": True, "dirty": True}, "keep", "uncommitted or untracked"),
        (
            {"review": True, "head_prs": (cleanup.PullRequest(633, "MERGED", "c" * 40),)},
            "keep",
            "review worktree",
        ),
        (
            {"ancestor_of_base": True, "worktree": cleanup.Worktree(Path("/tmp/d"), None, locked=True, head="c" * 40)},
            "keep",
            "locked",
        ),
        (
            {"ancestor_of_base": True, "head_prs": (cleanup.PullRequest(641, "OPEN", "c" * 40),)},
            "keep",
            "open PR #641",
        ),
    ],
)
def test_detached_worktrees_follow_the_same_recoverability_rules(
    overrides: dict[str, object], action: str, reason: str
):
    """A worktree without a branch is removable only on the evidence a branch would need."""

    decision = cleanup.decide_detached(detached(**overrides))

    assert decision.action == action
    assert decision.branch is None
    assert reason in decision.reason


def test_parse_worktrees_preserves_paths_and_safety_flags(tmp_path: Path):
    """Porcelain parsing keeps paths with spaces, HEADs, and lock/prune metadata."""

    path = tmp_path / "tree with spaces"
    output = (
        f"worktree {path}\nHEAD {'a' * 40}\nbranch refs/heads/feature\nlocked agent running\n\n"
        f"worktree {tmp_path / 'gone'}\nHEAD {'b' * 40}\ndetached\n"
        "prunable gitdir file points to non-existent location\n"
    )

    worktrees = cleanup.parse_worktrees(output)

    assert worktrees[0] == cleanup.Worktree(path.resolve(), "feature", locked=True, head="a" * 40)
    assert worktrees[1].branch is None
    assert worktrees[1].head == "b" * 40
    assert worktrees[1].prunable is True


def test_build_and_apply_plan_remove_only_clean_recoverable_state(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Apply removes a safe branch/worktree while preserving dirty and unique work."""

    clean_path = tmp_path / "clean-tree"
    dirty_path = tmp_path / "dirty-tree"
    git(repository, "branch", "stale-branch", "main")
    git(repository, "worktree", "add", "-b", "stale-worktree", str(clean_path), "main")
    git(repository, "worktree", "add", "-b", "dirty-worktree", str(dirty_path), "main")
    age_worktrees(clean_path, dirty_path)
    (dirty_path / "notes.txt").write_text("do not discard\n", encoding="utf-8")
    git(repository, "switch", "-c", "unique-work")
    (repository / "tracked.txt").write_text("unique\n", encoding="utf-8")
    git(repository, "commit", "-am", "unique")
    git(repository, "switch", "main")
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {})

    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})
    actions = {decision.branch: decision.action for decision in plan}

    assert actions == {
        "dirty-worktree": "keep",
        "main": "keep",
        "stale-branch": "delete",
        "stale-worktree": "delete",
        "unique-work": "keep",
    }

    cleanup.apply_plan(repository, plan)

    assert not clean_path.exists()
    assert dirty_path.exists()
    assert git(repository, "branch", "--list", "stale-branch") == ""
    assert git(repository, "branch", "--list", "stale-worktree") == ""
    assert git(repository, "branch", "--list", "dirty-worktree")
    assert git(repository, "branch", "--list", "unique-work")


def test_untracked_work_is_seen_whatever_the_clone_configures_for_untracked_files(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """`status.showUntrackedFiles=no` is a common large-repo setting, and Git
    refuses it alongside `--ignored`. The dirty check names its own untracked
    mode, so the plan still runs and an untracked file still keeps its
    worktree."""

    git(repository, "config", "status.showUntrackedFiles", "no")
    untracked, clean = tmp_path / "untracked-tree", tmp_path / "clean-tree"
    git(repository, "worktree", "add", "-q", "-b", "untracked-work", str(untracked), "main")
    git(repository, "worktree", "add", "-q", "-b", "clean-work", str(clean), "main")
    age_worktrees(untracked, clean)
    (untracked / "notes.txt").write_text("do not discard\n", encoding="utf-8")
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {})

    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})
    decisions = {decision.branch: decision for decision in plan}

    assert decisions["untracked-work"].action == "keep"
    assert "uncommitted or untracked" in decisions["untracked-work"].reason
    assert decisions["clean-work"].action == "delete"
    cleanup.apply_plan(repository, plan)
    assert (untracked / "notes.txt").exists()
    assert not clean.exists()


def test_a_worktree_holding_ignored_work_is_kept_but_regenerable_files_are_not(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """`git worktree remove` erases ignored files without asking. A plan under
    an ignored path exists nowhere else, so its worktree stays even at the base
    tip; caches and an installed node_modules alone hold no worktree back."""

    (repository / ".gitignore").write_text(
        "docs/superpowers/\n.env*\n__pycache__/\n.ruff_cache/\nfrontend/node_modules\n", encoding="utf-8"
    )
    git(repository, "add", ".gitignore")
    git(repository, "commit", "-m", "ignore")
    git(repository, "push", "origin", "main")
    planned, env_only, cached = tmp_path / "planned", tmp_path / "env-only", tmp_path / "cached"
    for branch, path in (("planned", planned), ("env-only", env_only), ("cached", cached)):
        git(repository, "worktree", "add", "-q", "-b", branch, str(path), "main")
    age_worktrees(planned, env_only, cached)
    (planned / "docs" / "superpowers").mkdir(parents=True)
    (planned / "docs" / "superpowers" / "plan.md").write_text("plan\n", encoding="utf-8")
    (env_only / ".env").write_text("KEY=1\n", encoding="utf-8")
    for cache in ("__pycache__", ".ruff_cache", "pkg/__pycache__"):
        (cached / cache).mkdir(parents=True)
        (cached / cache / "x.pyc").write_bytes(b"")
    (cached / "frontend").mkdir()
    (cached / "frontend" / "node_modules").symlink_to(tmp_path)
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {})

    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})
    actions = {decision.branch: decision.action for decision in plan}

    assert (actions["planned"], actions["env-only"], actions["cached"]) == ("keep", "keep", "delete")
    cleanup.apply_plan(repository, plan)
    assert (planned / "docs" / "superpowers" / "plan.md").exists()
    assert not cached.exists()


def test_an_ignored_directory_is_judged_by_the_files_under_it(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Git reports a wholly ignored directory as one entry. A tool's leftover
    `.gitignore` marker alone holds no worktree back; a plan ledger beside it does."""

    (repository / ".gitignore").write_text(".superpowers/\n", encoding="utf-8")
    git(repository, "add", ".gitignore")
    git(repository, "commit", "-m", "ignore")
    git(repository, "push", "origin", "main")
    marker_only, ledger = tmp_path / "marker-only", tmp_path / "ledger"
    for branch, path in (("marker-only", marker_only), ("ledger", ledger)):
        git(repository, "worktree", "add", "-q", "-b", branch, str(path), "main")
        (path / ".superpowers" / "sdd").mkdir(parents=True)
        (path / ".superpowers" / "sdd" / ".gitignore").write_text("*\n", encoding="utf-8")
    (ledger / ".superpowers" / "sdd" / "plan").mkdir()
    (ledger / ".superpowers" / "sdd" / "plan" / "progress.md").write_text("Task 1\n", encoding="utf-8")
    age_worktrees(marker_only, ledger)
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {})

    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})
    actions = {decision.branch: decision.action for decision in plan}

    assert (actions["marker-only"], actions["ledger"]) == ("delete", "keep")
    cleanup.apply_plan(repository, plan)
    assert not marker_only.exists()
    assert (ledger / ".superpowers" / "sdd" / "plan" / "progress.md").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a directory whatever its mode")
def test_an_ignored_directory_that_cannot_be_read_holds_its_worktree_back(repository: Path, tmp_path: Path):
    (repository / ".gitignore").write_text(".superpowers/\n", encoding="utf-8")
    git(repository, "add", ".gitignore")
    git(repository, "commit", "-m", "ignore")
    worktree = tmp_path / "locked"
    git(repository, "worktree", "add", "-q", "-b", "locked", str(worktree), "main")
    locked = worktree / ".superpowers" / "sdd" / "plan"
    locked.mkdir(parents=True)
    (locked / "progress.md").write_text("Task 1\n", encoding="utf-8")
    locked.chmod(0)
    try:
        assert cleanup.worktree_is_dirty(repository, cleanup.Worktree(worktree, "locked"))
    finally:
        locked.chmod(0o755)


@pytest.mark.parametrize("name, dirty", [("plan", True), ("node_modules", False)])
def test_a_linked_directory_under_an_ignored_one_counts_as_work_unless_regenerable(
    repository: Path, tmp_path: Path, name: str, dirty: bool
):
    (repository / ".gitignore").write_text(".superpowers/\n", encoding="utf-8")
    git(repository, "add", ".gitignore")
    git(repository, "commit", "-m", "ignore")
    worktree = tmp_path / "linked"
    git(repository, "worktree", "add", "-q", "-b", "linked", str(worktree), "main")
    sdd = worktree / ".superpowers" / "sdd"
    sdd.mkdir(parents=True)
    (sdd / ".gitignore").write_text("*\n", encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "progress.md").write_text("Task 1\n", encoding="utf-8")
    (sdd / name).symlink_to(elsewhere, target_is_directory=True)

    assert cleanup.worktree_is_dirty(repository, cleanup.Worktree(worktree, "linked")) is dirty


@pytest.mark.parametrize(
    "path, expected",
    [
        ("pipeline/__pycache__/", True),
        (".ruff_cache/0.16.9/", True),
        ("frontend/node_modules", True),
        ("frontend/tsconfig.tsbuildinfo", True),
        ("api/static/", True),
        ("frontend/coverage/", True),
        ("frontend/.vite/", True),
        ("transit_delay_app.egg-info/", True),
        (".superpowers/sdd/.gitignore", True),
        (".superpowers/", False),
        ("docs/superpowers/", False),
        (".env", False),
        (".claude/settings.local.json", False),
        ("docs/static/", False),
    ],
)
def test_only_caches_installs_and_build_output_count_as_regenerable(path: str, expected: bool):
    assert cleanup.is_regenerable(path) is expected


def commit_on(repo: Path, message: str) -> str:
    """Commit a change to tracked.txt and return the new commit's OID."""

    (repo / "tracked.txt").write_text(f"{message}\n", encoding="utf-8")
    git(repo, "commit", "-qam", message)
    return git(repo, "rev-parse", "HEAD")


def test_detached_worktrees_are_planned_and_only_recoverable_ones_removed(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Detached worktrees at main or a merged PR head go; unique or dirty ones stay."""

    at_main = tmp_path / "at-main"
    at_pr = tmp_path / "at-pr"
    unique = tmp_path / "unique"
    dirty = tmp_path / "dirty"
    git(repository, "switch", "-qc", "pr-branch")
    pr_head = commit_on(repository, "merged pr work")
    git(repository, "switch", "-qc", "scratch", "main")
    unique_head = commit_on(repository, "never pushed")
    git(repository, "switch", "-q", "main")
    git(repository, "branch", "-qD", "pr-branch", "scratch")
    git(repository, "worktree", "add", "-q", "--detach", str(at_main), "main")
    git(repository, "worktree", "add", "-q", "--detach", str(at_pr), pr_head)
    git(repository, "worktree", "add", "-q", "--detach", str(unique), unique_head)
    git(repository, "worktree", "add", "-q", "--detach", str(dirty), "main")
    (dirty / "notes.txt").write_text("do not discard\n", encoding="utf-8")
    merged = cleanup.PullRequest(42, "MERGED", pr_head)
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {"gone-branch": (merged,)})

    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})
    by_path = {d.worktree.path: d for d in plan if d.branch is None and d.worktree is not None}

    assert by_path[at_main.resolve()].action == "delete"
    assert by_path[at_pr.resolve()].action == "delete"
    assert "merged PR #42" in by_path[at_pr.resolve()].reason
    assert by_path[unique.resolve()].action == "keep"
    assert by_path[dirty.resolve()].action == "keep"

    cleanup.apply_plan(repository, plan)

    assert not at_main.exists()
    assert not at_pr.exists()
    assert unique.exists()
    assert dirty.exists()


def test_review_worktrees_survive_their_pr_merging(repository: Path, monkeypatch: pytest.MonkeyPatch):
    """`/review-pr` leaves its worktree for `/follow-up-pr-review`, merged or not."""

    git(repository, "switch", "-qc", "reviewed")
    pr_head = commit_on(repository, "reviewed work")
    git(repository, "switch", "-q", "main")
    git(repository, "branch", "-qD", "reviewed")
    review_path = repository / ".worktrees" / "review-fix" / "item-85"
    git(repository, "worktree", "add", "-q", "--detach", str(review_path), pr_head)
    merged = cleanup.PullRequest(85, "MERGED", pr_head)
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {"fix/item-85": (merged,)})

    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})
    review = next(d for d in plan if d.worktree is not None and d.worktree.path == review_path.resolve())

    assert review.action == "keep"
    assert "review worktree" in review.reason
    cleanup.apply_plan(repository, plan)
    assert review_path.exists()


def merge_from_another_clone(tmp_path: Path, branch: str, number: int) -> str:
    """Extend a pushed branch elsewhere, record it as PR ``number``'s head, and delete the branch.

    Leaves the PR head reachable only through ``refs/pull/<number>/head`` on the remote,
    the state a squash merge leaves behind once GitHub deletes the head branch.
    """

    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", str(tmp_path / "remote.git"), str(other))
    git(other, "config", "user.name", "Cleanup Test")
    git(other, "config", "user.email", "cleanup@example.com")
    git(other, "switch", "-q", branch)
    pr_head = commit_on(other, "second half")
    git(other, "push", "-q", "origin", f"{pr_head}:refs/pull/{number}/head")
    git(other, "push", "-q", "origin", "--delete", branch)
    return pr_head


def test_a_pre_merge_snapshot_is_proven_by_fetching_the_pr_head(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The merged PR's head is fetched from refs/pull/N/head when it is not local yet."""

    git(repository, "switch", "-qc", "feature")
    snapshot = commit_on(repository, "first half")
    git(repository, "switch", "-q", "main")
    git(repository, "push", "-q", "origin", "feature")
    pr_head = merge_from_another_clone(tmp_path, "feature", 7)
    missing = subprocess.run(("git", "-C", str(repository), "cat-file", "-e", pr_head), capture_output=True)
    assert missing.returncode != 0
    merged = cleanup.PullRequest(7, "MERGED", pr_head)
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {"feature": (merged,)})

    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})
    feature = next(d for d in plan if d.branch == "feature")

    assert feature.action == "delete"
    assert "ancestor of merged PR #7" in feature.reason
    assert feature.head == snapshot


def test_a_detached_pre_merge_snapshot_is_proven_after_its_branch_is_gone(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """No local branch names the PR, so the detached HEAD pulls in every missing merged head."""

    git(repository, "switch", "-qc", "feature")
    snapshot = commit_on(repository, "first half")
    git(repository, "switch", "-q", "main")
    git(repository, "push", "-q", "origin", "feature")
    pr_head = merge_from_another_clone(tmp_path, "feature", 7)
    git(repository, "branch", "-qD", "feature")
    snapshot_path = tmp_path / "snapshot"
    git(repository, "worktree", "add", "-q", "--detach", str(snapshot_path), snapshot)
    merged = cleanup.PullRequest(7, "MERGED", pr_head)
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {"feature": (merged,)})

    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})
    decision = next(d for d in plan if d.worktree is not None and d.worktree.path == snapshot_path.resolve())

    assert decision.action == "delete"
    assert "ancestor of merged PR #7" in decision.reason
    assert git(repository, "for-each-ref", "refs/pull") == ""


def test_a_renamed_pre_merge_snapshot_is_proven_after_its_pr_branch_is_gone(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """No PR is named after the local branch, so it too pulls in every missing merged head."""

    git(repository, "switch", "-qc", "local-name")
    snapshot = commit_on(repository, "first half")
    git(repository, "switch", "-q", "main")
    git(repository, "push", "-q", "origin", "local-name:feature")
    pr_head = merge_from_another_clone(tmp_path, "feature", 7)
    merged = cleanup.PullRequest(7, "MERGED", pr_head)
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {"feature": (merged,)})

    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})
    decision = next(d for d in plan if d.branch == "local-name")

    assert decision.action == "delete"
    assert "ancestor of merged PR #7" in decision.reason
    assert decision.head == snapshot


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, True),
        ({"named": (cleanup.PullRequest(3, "CLOSED", "c" * 40),)}, True),
        ({"branch": "production"}, False),
        ({"in_base": True}, False),
        ({"head": "e" * 40}, False),
        ({"named": (cleanup.PullRequest(4, "OPEN", "c" * 40),)}, False),
        ({"named": (cleanup.PullRequest(5, "MERGED", "c" * 40),)}, False),
    ],
)
def test_only_branches_naming_no_candidate_pr_fetch_every_missing_head(overrides: dict[str, object], expected: bool):
    """Open, merged-by-name, protected, in-base, and exact-head branches never widen the fetch."""

    values: dict[str, object] = {
        "branch": "local-name",
        "head": "a" * 40,
        "in_base": False,
        "protected": {"main", "production"},
        "named": (),
        "merged_heads": {"e" * 40},
    }
    values.update(overrides)
    branch, head = values.pop("branch"), values.pop("head")

    assert cleanup.branch_needs_merged_evidence(branch, head, **values) is expected


def test_a_branch_whose_tree_matches_the_base_does_not_widen_the_fetch(
    repository: Path, monkeypatch: pytest.MonkeyPatch
):
    """Tree equality already proves the branch disposable, so no merged head is fetched for it."""

    git(repository, "switch", "-qc", "local-name")
    commit_on(repository, "changed")
    git(repository, "revert", "--no-edit", "HEAD")
    git(repository, "switch", "-q", "main")
    merged = cleanup.PullRequest(9, "MERGED", "d" * 40)
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {"elsewhere": (merged,)})
    fetched: list[set[int]] = []
    monkeypatch.setattr(cleanup, "fetch_pull_heads", lambda _repo, _remote, numbers: fetched.append(set(numbers)))

    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})
    decision = next(d for d in plan if d.branch == "local-name")

    assert decision.action == "delete"
    assert "tree is identical" in decision.reason
    assert fetched == []


def test_a_changed_tip_is_retained_when_the_pr_head_cannot_be_fetched(
    repository: Path, monkeypatch: pytest.MonkeyPatch
):
    """No refs/pull/N/head on the remote means no evidence, so the branch stays."""

    git(repository, "switch", "-qc", "feature")
    commit_on(repository, "local only")
    git(repository, "switch", "-q", "main")
    merged = cleanup.PullRequest(8, "MERGED", "d" * 40)
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {"feature": (merged,)})

    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})
    feature = next(d for d in plan if d.branch == "feature")

    assert feature.action == "keep"
    assert "local tip differs" in feature.reason


def test_a_merged_branch_in_the_primary_checkout_is_kept_when_run_from_a_linked_worktree(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Git refuses to remove the main working tree, so planning it would abort the apply midway."""

    git(repository, "switch", "-c", "feat")
    linked = tmp_path / "linked"
    git(repository, "worktree", "add", str(linked), "main")
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {})

    plan = cleanup.build_plan(linked, base="main", remote="origin", protected={"main", "production"})
    decision = next(d for d in plan if d.branch == "feat")

    assert decision.action == "keep"
    assert "primary worktree" in decision.reason


def test_a_branch_checked_out_twice_is_kept_whichever_worktree_holds_the_primary(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """`worktree add --force` can check one branch out twice; removing one copy leaves
    the branch undeletable, and the apply would abort midway."""

    git(repository, "switch", "-c", "feat")
    linked = tmp_path / "linked"
    git(repository, "worktree", "add", str(linked), "main")
    forced = tmp_path / "forced"
    git(repository, "worktree", "add", "--force", str(forced), "feat")
    git(repository, "branch", "twice", "main")
    one, two = tmp_path / "one", tmp_path / "two"
    git(repository, "worktree", "add", str(one), "twice")
    git(repository, "worktree", "add", "--force", str(two), "twice")
    age_worktrees(forced, one, two)
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {})

    plan = cleanup.build_plan(linked, base="main", remote="origin", protected={"main", "production"})
    reasons = {d.branch: (d.action, d.reason) for d in plan}

    assert reasons["feat"][0] == "keep"
    assert "primary worktree" in reasons["feat"][1]
    assert reasons["twice"][0] == "keep"
    assert "more than one worktree" in reasons["twice"][1]


def test_a_branch_named_like_a_tag_is_planned_under_its_own_name(repository: Path, monkeypatch: pytest.MonkeyPatch):
    """`refname:short` writes such a branch as `heads/<name>`, which names no branch.

    Deleting it removes the branch only; the tag of the same name stays."""

    git(repository, "branch", "v1.0", "main")
    git(repository, "tag", "v1.0", "main")
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {})

    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})
    assert {d.branch: d.action for d in plan}.get("v1.0") == "delete"

    cleanup.apply_plan(repository, plan)
    assert git(repository, "branch", "--list", "v1.0") == ""
    assert git(repository, "tag", "--list", "v1.0") == "v1.0"


def test_a_worktree_created_moments_ago_is_kept_in_the_plan(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A session that has just cut a branch from main has nothing committed yet."""

    worktree_path = tmp_path / "just-started"
    git(repository, "worktree", "add", "-q", "-b", "just-started", str(worktree_path), "main")
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {})
    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})

    decision = next(d for d in plan if getattr(d, "branch", None) == "just-started")
    assert decision.action == "keep"
    assert "under 24h" in decision.reason


def test_apply_aborts_if_a_worktree_becomes_dirty(repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """The apply phase rechecks worktree state after displaying its plan."""

    worktree_path = tmp_path / "raced-tree"
    git(repository, "worktree", "add", "-b", "raced", str(worktree_path), "main")
    age_worktrees(worktree_path)
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {})
    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})
    (worktree_path / "late.txt").write_text("appeared after planning\n", encoding="utf-8")

    with pytest.raises(cleanup.CleanupError, match="became dirty"):
        cleanup.apply_plan(repository, plan)

    assert worktree_path.exists()
    assert git(repository, "branch", "--list", "raced")


def test_apply_aborts_if_the_branch_gains_a_second_checkout(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A forced second checkout after planning leaves the branch undeletable, so nothing goes."""

    # The forced copy sorts after the planned one, so the planned one is the
    # first porcelain match for the branch.
    planned, forced = tmp_path / "a-planned-tree", tmp_path / "z-forced-tree"
    git(repository, "worktree", "add", "-b", "raced", str(planned), "main")
    age_worktrees(planned)
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {})
    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})
    git(repository, "worktree", "add", "--force", str(forced), "raced")

    with pytest.raises(cleanup.CleanupError, match="worktree changed"):
        cleanup.apply_plan(repository, plan)

    assert planned.exists()
    assert git(repository, "branch", "--list", "raced")


def test_a_kept_branch_names_the_checkout_its_reason_is_about(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The dry run is what an operator reads, so a primary keep shows the primary's path."""

    git(repository, "switch", "-c", "feat")
    linked = tmp_path / "linked"
    git(repository, "worktree", "add", str(linked), "main")
    git(repository, "worktree", "add", "--force", str(tmp_path / "forced"), "feat")
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {})

    plan = cleanup.build_plan(linked, base="main", remote="origin", protected={"main", "production"})
    decision = next(d for d in plan if d.branch == "feat")

    assert decision.worktree is not None
    assert decision.worktree.path == repository.resolve()


def test_apply_aborts_if_a_detached_worktree_moves(repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A detached worktree whose HEAD changed after planning is not removed."""

    worktree_path = tmp_path / "moved-tree"
    git(repository, "worktree", "add", "-q", "--detach", str(worktree_path), "main")
    monkeypatch.setattr(cleanup, "load_pull_requests", lambda _repo: {})
    plan = cleanup.build_plan(repository, base="main", remote="origin", protected={"main", "production"})
    commit_on(worktree_path, "moved after planning")

    with pytest.raises(cleanup.CleanupError, match="changed after planning"):
        cleanup.apply_plan(repository, plan)

    assert worktree_path.exists()


def test_stale_base_is_rejected(repository: Path):
    """Cleanup cannot classify branches against a base older than origin/main."""

    other = repository.parent / "other"
    git(repository.parent, "clone", str(repository.parent / "remote.git"), str(other))
    git(other, "config", "user.name", "Cleanup Test")
    git(other, "config", "user.email", "cleanup@example.com")
    (other / "remote.txt").write_text("new\n", encoding="utf-8")
    git(other, "add", "remote.txt")
    git(other, "commit", "-m", "advance remote")
    git(other, "push", "origin", "main")
    git(repository, "fetch", "origin")

    with pytest.raises(cleanup.CleanupError, match="does not match origin/main"):
        cleanup.validate_base(repository, "main", "origin")


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (Path("/repo/.worktrees/review-main"), True),
        (Path("/repo/.worktrees/review-fix/item-85"), True),
        (Path("/anywhere/.worktrees/review-main"), True),  # structural, not anchored to a particular checkout
        (Path("/repo/.worktrees/other"), False),
        (Path("/repo/.claude/worktrees/agent-a85e93fb4ec1fbec1"), False),
        (Path("/repo/review-main"), False),
        (Path("/repo/.worktrees-old/review-main"), False),  # exact segment match, not a substring
        (Path("/repo/x.worktrees/review-main"), False),
        (Path("/repo/.worktrees"), False),  # `.worktrees` with nothing after it to match `review-*`
        (Path("/repo/.worktrees/review-main/.claude/worktrees/agent-abc"), False),  # nested worktree, not this shape
        # An extra segment with no worktree marker in it is indistinguishable from more of
        # a slash-containing head ref (same shape as the `review-fix/item-85` case
        # above) -- matching it is what makes the slash-containing case work at all.
        (Path("/repo/.worktrees/review-main/subdir"), True),
    ],
)
def test_is_review_worktree_matches_only_the_review_pr_convention(path: Path, expected: bool):
    """A `.worktrees` segment immediately followed by a `review-`-prefixed one, anywhere in
    the path (not just the last two components, since a reviewed branch's own head ref can
    contain slashes) and with nothing shaped like a further nested worktree after it --
    `/review-pr`'s own naming -- matches, regardless of which checkout it sits under."""

    assert cleanup.is_review_worktree(path) is expected


def test_review_worktree_naming_matches_review_pr_md():
    """Upgrades the naming coupling `REVIEW_WORKTREE_PARENT_DIR`'s own comment calls
    "greppable" into an enforced check: if `/review-pr` ever renames its worktree
    convention without updating these constants, this fails loudly instead of cleanup
    silently ceasing to recognise the review worktrees `/follow-up-pr-review` still needs."""

    review_pr_doc = (ROOT / ".claude" / "commands" / "review-pr.md").read_text(encoding="utf-8")

    assert f"{cleanup.REVIEW_WORKTREE_PARENT_DIR}/{cleanup.REVIEW_WORKTREE_PREFIX}" in review_pr_doc
