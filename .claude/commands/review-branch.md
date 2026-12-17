---
name: review-branch
description: Token-bounded review of the current branch vs main, followed by proportional verification.
---

Review the current branch for project $ARGUMENTS. Optimize for evidence per token:
normal changes get two complementary reviewers and one pass; extra calls require a
specific risk signal or a material fix.

## 1. Prepare once

1. Run `git status --porcelain` and inspect changed **path names only** for an
   unexpected credential-bearing file. Never print its contents.
2. Create a private scratch directory and run:
   ```bash
   python3 scripts/prepare_review.py \
     --repo <worktree-absolute-path> --base main --output-dir <scratch-directory> \
     > <scratch-directory>/manifest.json
   ```
   If step 1 found an additional sensitive path, add `--exclude '<path-or-glob>'` to
   this **first** invocation; never create an unfiltered artifact and clean it up
   afterward. Treat `manifest.json` as canonical; do not recalculate its file list,
   line counts, exclusions, or test share in prose.
3. Confirm the manifest's `head` still equals the reviewed worktree's `HEAD`. Deduce
   the objective and state it in one short paragraph. When the diff changes what a
   user sees, name in that paragraph the audience job it serves from
   `docs/features/audience.md`; the `logic` dimension measures the diff against it.

The script writes committed, untracked, unstaged, and staged changes into one
mode-0600 diff without serializing known lockfiles or credential carriers.

## 2. Route the review

Use the manifest's path-only tier as a suggestion and correct it when semantics show
otherwise:

- **Trivial:** human-facing Markdown outside `.claude/**`, `.agents/**`, `.codex/**`,
  and root `CLAUDE.md`/`AGENTS.md`, with no executable instructions. Review directly; no subagent.
- **Process-doc:** only agent instruction Markdown or skill links under `.claude/**`,
  `.agents/**`, `.codex/**`, and/or root `CLAUDE.md`/`AGENTS.md`. Dispatch
  one `branch-reviewer` for `logic+consistency+practices+comments+security`. If
  `enforcement` is true, add one standalone `enforcement` call. Code or config under
  `.claude/**` or `.codex/**` (hooks, settings) routes as Standard even when the manifest
  suggests `process-doc`.
- **Standard:** dispatch exactly two `branch-reviewer` calls:
  1. `bugs+logic+consistency`
  2. `perf+practices+comments+alternatives`
  Add one standalone `enforcement` call only when the manifest flag is true and the
  diff actually changes a quality gate.

A Markdown-only process-doc diff gives `comment_lint.py` nothing to read, so `comments`
runs there on its empty-list fallback; a `.claude/hooks/*.py` change is linted
normally. The agent file owns what that fallback is.

**Prose-rewrite overlay:** when the diff rewrites existing prose rather than adding
to it, the review compares the base text with the new and lists, under `logic`, each
rule, threshold, caveat or contract the new text no longer states.
`tests/unit/test_doc_translations.py` checks that the two languages match, never that
old and new do, so only this comparison catches a dropped rule. For a dispatched
reviewer, the objective says so.

**API-contract overlay:** when the diff changes an endpoint's request or response
shape, fold `api-contract` into the first group rather than adding a call. Both sides
live in this repository, so the reviewer needs the whole prepared diff, not a slice.

**High-risk overlay:** auth/session/admin authorization, credential or PII handling,
user-supplied URLs, schema/data migrations, destructive data paths, or security
controls, including the tests and gates that exercise them (e.g. a CSRF or
admin-guard sweep). For these diffs, the invoking coordinator reviews the security
subject matter directly from the prepared manifest and worktree: always the
`security` dimension, and `enforcement` as well whenever the gate under review is a
security control, whether or not the manifest's `enforcement` flag is set. Do not
dispatch a reviewer with either assignment for that subject matter. Provider-level
safeguards can block a reviewer dispatch on security-control subject matter under
any dimension label, so keeping it with the coordinator keeps the security gate
mandatory.

The direct security review must inspect changed code and relevant call sites for
credential exposure, authorization bypass, injection/SSRF, unsafe migrations,
untrusted file/network handling, and sensitive-data leakage; when it also covers
`enforcement`, apply the agent file's enforcement criteria (a positive control that
is caught, a legitimate negative control that passes, scope matching the stated
policy). Apply the same evidence-backed Major-finding gate and targeted verification
as a dispatched reviewer. If it cannot be completed, stop and report that the
security gate is incomplete; never treat an omitted dispatch as clean.

Every dispatch receives only: manifest path, diff path, objective, assigned
dimensions, worktree path, and this exact line:

`Deliberately excluded, do NOT re-derive: <manifest paths>. This is not truncation.`

A dispatch whose assigned dimensions include `comments` additionally receives the
manifest's `merge_base` and the absolute path to `scripts/comment_lint.py` **in the
invoking checkout**, both of which that dimension needs to build its stale-candidate
list. Pass the invoking checkout's copy rather than letting the reviewer resolve the
path inside the worktree, for the same reason `prepare_review.py` is run from there: a
reviewed branch may carry its own edited copy. No other dimension takes either value.

Do not paste diff text into prompts. Reviewers never receive one another's output.
While they run, do not switch, reset, or otherwise move the reviewed worktree; the
agent file forbids reviewers from moving it for the same reason.

## 3. Synthesize and iterate only when needed

Deduplicate findings on file, line, and dimension together. Reviewer groups read the
same files from different angles, so one line reported twice under the same dimension
is one finding, while the same line under two dimensions is two and both stay. Keep
evidence-backed Major/Minor issues, including the agent file's unconfirmed findings
reported at `confidence: low` — that is signal to confirm, not noise to drop.
If a Major is fixed, regenerate the manifest and rerun only the reviewer group that
owned that finding. Cap at two fix iterations. Do not repeat clean groups merely for
“fresh eyes.”

For a high-risk diff, after all Major findings are resolved, run one final integrated
review over the cumulative diff — one reviewer, no dimension slice, looking for
interactions between the fixes rather than for fresh defects. A third full read is
justified only when that final review itself caused a material code change.

If a known PR number was supplied, fetch its review threads once. Suppress a finding
only when the same location is already raised and the current code demonstrably fixes
it; otherwise mark it as already raised and keep it active.

## 4. Verify once

- Check that new logic has a concrete matching test; use the manifest's `test_share`
  only as a prompt to inspect, never as a finding by itself.
- Remove dead code or misleading comments introduced by the diff.
- Run the smallest relevant checks, followed by the repository-required final check.
  Tests must use Postgres `:5544` and ClickHouse `:8124`, never the dev databases.
- Capture verbose command output in the scratch directory. Report command, exit code,
  and a short success summary; on failure, read only the useful tail and debug before
  claiming completion.
- Invoke `superpowers:verification-before-completion` if available. Invoke
  `superpowers:systematic-debugging` (if available) only after a check fails; load
  `gtfs-rt-semantics`, `postgres-perf` or `maplibre-map` only when the diff touches
  their domains.

## Boundaries

- Do not commit or push.
- In a worktree, run every Git command with `git -C <worktree-absolute-path>` and
  confirm `HEAD` before and after reviewer calls.
