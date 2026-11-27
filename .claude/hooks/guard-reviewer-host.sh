#!/usr/bin/env bash
# PreToolUse(Bash) hook for the branch-reviewer subagent only: refuse a container
# lifecycle command, a script or Make target that runs one or the database suite,
# and an environment install. Registered in .claude/agents/branch-reviewer.md's
# frontmatter; the logic (and its tests) live in guard_reviewer_host.py next to it.
set -euo pipefail
exec python3 "$(dirname "$0")/guard_reviewer_host.py"
