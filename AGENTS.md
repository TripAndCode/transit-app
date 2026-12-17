# AGENTS.md

Operating rules for any coding agent in this repository: Claude Code, Codex, Cursor,
Gemini CLI, Copilot or anything else. It holds only rules that are unsafe or expensive
to rediscover. Setup lives in `README.md`, architecture in `docs/architecture.md`,
operations and configuration in `docs/operations.md`, and feature walkthroughs in
`docs/features/`; read them only when the task needs them.

Every rule applies whether or not a tool enforces it for you. Claude Code loads this
file through `CLAUDE.md`; local Codex reads it directly. Claude's hooks live in
`.claude/settings.json`, and a hook that runs only inside one subagent lives in that
agent's frontmatter (`.claude/agents/*.md`); local Codex loads `.codex/hooks.json`
when the project is trusted. Agents in sessions without active hooks must apply the
same rules by hand.

Longer reference notes live in `.claude/skills/*/SKILL.md`; `.agents/skills/` links
the four below to the same files for Codex discovery. They are plain Markdown any
agent can read:
- `transit-app-gotchas`: test databases, i18n parity, worktrees, CI trailer mechanics;
- `gtfs-rt-semantics`: what an observation is, service day and clocks, dedup, clamp,
  timetable versions, the on-time definition;
- `postgres-perf`: query and aggregate performance traps;
- `maplibre-map`: Map tab conventions.

`.agents/skills/review-branch/SKILL.md` is the one Codex-specific entry, not a link.
It carries only the Codex steps and defers to `.claude/commands/review-branch.md` for
tier routing, the high-risk overlay and the fix cap.

## Hard rules

- **Dev databases are read-only but for two sanctioned paths.** Dev Postgres and dev
  ClickHouse (`docker compose exec clickhouse`) hold real data. SELECT/EXPLAIN is
  allowed. The only writes an agent makes there:
  - `scripts/dev_upgrade.py`, after a merge: migrations up, the ClickHouse schema,
    analyze-all, then check-aggs. Its `--check` comes first; its docstring lists the
    preconditions it enforces.
  - A one-time operator script that a merged PR's body names for dev. Run it from the
    primary checkout at `origin/main`, so it runs merged code, and read its dry run
    before `--apply`.

  A pending up migration that loses data waits for the owner to name it with
  `--allow-destructive-up`. Nothing else is allowed: other writes, DDL, resets, down
  migrations, prunes, ingests, or a destructive Make target.
  - Dev Postgres is whichever port the live container publishes. `compose.yml`
    declares `:5433`, but the instance holding the data can be published elsewhere,
    so read `DATABASE_URL` rather than assuming.
  - `.claude/hooks/guard_dev_db.py`'s `DEV_PORTS` is the enforced list for Claude
    Code and Codex and must name every such port.
- **Tests and any writes go to throwaway databases only:** Postgres
  `:5544/transit_test` and ClickHouse `:8124`, or the isolated pair that
  `scripts/run_full_ci.sh` starts for each run.
- **The VPS ML replica is neither a dev store nor production.** `deploy/vps/compose.yml`
  rebuilds it from R2 and it takes writes; `docs/features/ml-forecast.md` covers it.
- **Never push to `main`, and never rewrite history another session may hold.**
  Several agents can share this clone. Don't force-push a branch you didn't create,
  and don't touch another session's worktree. Never `git stash pop`/`drop`/`clear`:
  the stash stack is shared by every worktree. To set work aside, make a WIP commit.
  - `.claude/hooks/guard_git_shared.py` refuses the three outright for Claude Code
    and Codex: a push that lands on `main`, a force-push spelled `--force`, `-f` or
    `+refspec` (only `--force-with-lease` on its own passes), and
    `stash pop`/`drop`/`clear`.
- **Never commit secrets.** `.env`, keys and tokens stay untracked. `make hooks`
  installs the gitleaks pre-commit hook; CI's `secrets-scan.yml` is the backstop.

## Product direction

- `docs/features/audience.md` names the user (people interested in transit or data
  who compare feeds nationwide and dig into delay patterns), the one job the app does
  for them, what each screen answers, who is deliberately not served, and which
  features are frozen. Read it before proposing, building or reviewing anything a
  user sees. A user-facing change names the audience job it serves on the PR
  template's **Serves:** line; a change that does not serve it, or that extends a
  frozen feature, is a question for the user before it is a branch.
- A figure shown or exported carries its basis: definition, period and how much data
  it rests on, through `DefinitionMeta` and the scope sentence, never a bare value.
  What an observation is and the invariants every figure rests on are in
  `gtfs-rt-semantics`.

## Architecture pointers

- Data path: `gtfs_pipeline.py` → `pipeline/analyze.py` → `agg_*` tables → FastAPI
  routers → React SPA.
- Raw GTFS-RT `updates` is in ClickHouse. Postgres holds aggregates, OLTP, PostGIS,
  and pgvector. Default reports use precomputed aggregates; narrow filters may scan
  ClickHouse.
- Ask free text is rules → LLM; only the second stage calls a model. The notebook's
  cards (`/ask/card`, conversations) dispatch deterministically.
- Admin control room: `api/routers/admin*.py` behind `RequireAdmin`/`require_admin`.
  `docs/features/admin-control-room.md` lists its sections and each one's routes,
  endpoints, and tables.
- `pipeline/flags.py` is the one read path for feature kill switches. A DB
  `feature_flags` override wins over the env default. The result is cached
  process-wide for 30s and invalidated immediately on a PATCH. Never read a flag's
  env var directly.
- `pipeline/runs.py` records pipeline jobs into `pipeline_runs`; `api/admin_audit.py`
  records every admin mutation into `admin_audit`. Both feed the admin board/audit log
  and never let bookkeeping failure break the underlying job or request.

## Working in a worktree, alongside other agents

- Do each branch in its own worktree under `.worktrees/` (gitignored). The main
  checkout stays on `main` and is shared. Don't leave a branch, uncommitted work or
  build output (`make bake` → `api/static/`) there.
- A fresh worktree has no virtualenv and no `node_modules`.
  - **virtualenv:** Poetry keys a virtualenv on the directory, so `poetry run` inside
    a worktree resolves a new, empty one. Route `poetry run` to the main checkout's
    environment (`poetry env info --path` from there) unless the branch changes
    `pyproject.toml`/`poetry.lock`. `transit-app-gotchas` covers the details.
  - **`node_modules`:** link the main checkout's `frontend/node_modules`, or run
    `npm ci`. After a fresh install on macOS, check that oxc-parser's native binding
    is present. Without it, `npm run deadcode` fails with a misleading module error.
- The `:5544`/`:8124` pair is shared by every session on the host. Two suites against
  it at once reset each other's tables and fail for reasons unrelated to either diff.
  For any run that might overlap with another, use `scripts/run_full_ci.sh`. It
  starts its own Postgres + ClickHouse on free ports and removes them afterwards.
- When a failure seems unrelated to your diff, reproduce it in your own worktree on
  isolated ports. Never reproduce it in the shared checkout.

## Verification commands

- Backend: `make serve`, `make test`, `make check`, `poetry run ruff check`,
  `poetry run ruff format --check`, `poetry run mypy`. `make fmt` rewrites files
  rather than reporting, so it does not verify formatting.
  - `make test`/`make check` force the throwaway `:5544`/`:8124` block via
    `scripts/run_integration_tests.sh`.
  - A bare `poetry run pytest` inherits the shell's `DATABASE_URL`/`CLICKHOUSE_*`, so
    run it only with the test environment block from `transit-app-gotchas`.
  - `scripts/run_full_ci.sh` mirrors CI's backend job (whole-repo ruff, mypy, the full
    suite with ClickHouse) on isolated ports.
- Frontend:
  - `npm run typecheck`
  - `npm run test:coverage`: the unit tests plus the `vitest.config.ts` coverage
    thresholds CI gates on; `npm run test` skips them
  - `npm run lint`, `npm run lint:i18n`, `npm run lint:i18n-strings`
  - `npm run deadcode`
  - `npm run test:check-entry-chunk`, `npm run test:check-css-tokens`,
    `npm run check:css-tokens`
  - `npm run test:check-react-compiler`, `npm run check:react-compiler`: the second
    fails on any component or hook the React Compiler skips
  - then `npm run build:bundle && npm run check:entry-chunk`

  Lint through `npm run lint`, never a bare `npx eslint`, which fails outright.
  `frontend/scripts/ts6-for-eslint.cjs` explains the compiler split and when it can
  go.
- Run the smallest relevant check while iterating, and the complete required set once
  before completion. For the backend suite, that complete run is CI's (below).
  - Verify by running the real command in the real environment. `make -n`, warm
    caches and mocks can each hide a defect.
  - Capture verbose output to a file and surface only the summary or failure tail.
- The full backend suite is CI's. CI runs it sharded on every push to an open PR,
  and a merge needs it green on the PR's head (Git and pull requests).
  - Locally, run the tests that cover the changed code, through `run_full_ci.sh`
    when they need the databases.
  - Run the whole suite locally only for a change whose reach no file list bounds:
    `tests/conftest.py`, shared fixtures, migrations or schema, or test
    infrastructure. Also run it to reproduce a CI failure.
- Claude Code's pre-push hook runs the static checks and the frontend checks on the
  pushed worktree, and leaves the backend suite to CI unless `PUSH_GATE_FULL_SUITE=1`;
  its header lists what it leaves out. Other agents run the same checks before
  pushing. CI sees only the tip that triggered it, so those checks stay mandatory.
- After analyze changes, rebuilding aggregates (`make analyze-all`) writes `agg_*` in
  both Postgres and ClickHouse, so an agent runs it only against the throwaway pair
  (`make analyze-all DATABASE_URL=postgresql://transit:transit@localhost:5544/transit_test
  CLICKHOUSE_PORT=8124 CLICKHOUSE_DATABASE=transit_test`). The variables go after
  the target: the Makefile's `-include .env` outranks the environment, so an env
  prefix before `make` is replaced by whatever `.env` names. The dev aggregates
  are rebuilt once the change is merged, through `scripts/dev_upgrade.py` (the
  dev-database rule above).
  `make check-aggs` only reads, and detects stale aggregates by comparing each
  agency's newest day only. Analyze rebuilds only the dates whose row counts
  changed, so a date whose rows were replaced one-for-one needs `FULL=1` on
  `make analyze` or `make analyze-all` to rebuild, and check-aggs won't flag it.

## Tests

- Before a DB test, read `transit-app-gotchas` for the complete environment block and
  the test image requirements. A stock `postgres` image lacks PostGIS, and migration
  0001 fails.
- ClickHouse-gated tests silently skip unless `RUN_CH_INTEGRATION=1` and the
  `CLICKHOUSE_*` test variables are set. A passing run with skips is not full
  integration evidence.
- Put pure logic tests under `tests/unit/`; that directory bypasses DB fixtures.
- A defect in ingest, analyze, an aggregate or a report metric gets its regression
  through the synthetic fixture (`tests/fixtures/synthetic_gtfs.py`, run end to end by
  `tests/pipeline/test_synthetic_agg_e2e.py`) with a hand-computed expected value,
  beside any unit test. Those defects are whole-operation shapes (a trip across
  midnight, a timetable change inside the window, a cancelled trip, one stop event
  seen by several polls), and a unit test of one function does not see them.

## Frontend and user-facing text

- React Compiler is enabled.
  - Do not use `useMemo`, `useCallback`, or `React.memo`. The compiler memoizes, and
    ESLint rejects all three.
  - Use `useEffectEvent` for fresh props in stable handlers.
  - Never write refs during render.
- `react-hooks/set-state-in-effect` and `react-hooks/purity` are errors. Prefer
  derived state over synchronization effects.
- All visible strings use `t()` with matching keys in both
  `frontend/src/i18n/locales/{ja,en}.json`. Intentional source-language exceptions
  require `i18n-ignore`. Add, change or remove a key with `npm run i18n:set` (from
  `frontend/`) instead of reading or editing those two files by hand.
- Keep UI calm: no alarm-red defaults, dense panels, or stressful motion.
- New pages are lazy-loaded. Keep MapLibre out of the entry chunk.
- Server-side strings live in `_LOCALES` in `pipeline/query/tools.py`; update both
  languages and exact-string tests together.

## LLM features

- Prefer deterministic SQL tools. New LLM-grounded behavior needs three things:
  - a kill switch registered in `pipeline/flags.py`;
  - a graceful disabled path;
  - an objective stopping criterion.

## Dependencies

- Poetry is 2.x everywhere. `requires-poetry` in `pyproject.toml` makes an older
  Poetry refuse to run. CI and the Dockerfile pin one exact version inside it, which
  `tests/unit/test_poetry_pins.py` keeps identical. Run `poetry self update
  <that version>` locally.
  - Relock with the Poetry version named in `poetry.lock`'s header (Dependabot
    writes it with its own), e.g.
    `pipx run --spec 'poetry==<header version>' poetry lock`, so the format doesn't
    churn. Then run `poetry check --lock`.
  - Check what moved between groups. The deploy image installs `--only main`, so a
    package leaving the `main` group must have no production import.
- A branch that changes `pyproject.toml`/`poetry.lock` or `frontend/package*.json`
  can't be verified with the main checkout's environment. Install its own in its
  worktree first.

## Git and pull requests

- Base branch is `main`; squash merge with Conventional Commit subjects.
- Every PR gets one independent review pass over its full diff against `main` before
  it opens as a draft.
  - Claude Code runs `/review-branch` (see `CLAUDE.md`).
  - Codex uses `$review-branch`; other agents build the same prepared diff with
    `python3 scripts/prepare_review.py
    --repo <worktree> --base main --output-dir <dir>` and review it against the
    dimensions in `.claude/agents/branch-reviewer.md`.
  - Record the result and how each finding was handled in the PR body.
  - `AGENTS.md`, `CLAUDE.md`, `.claude/**`, `.agents/**`, and `.codex/**` are
    executable process docs, not ordinary prose.
- Open PRs as drafts, and mark ready only after the review pass is clean. A PR may
  then be squash-merged once all of these hold:
  - GitHub reports it mergeable/clean (no conflicts);
  - CI is green on the PR's head;
  - `main` has not advanced since the review pass ran.

  GitHub's `mergeable`/`mergeStateStatus` alone does NOT catch a `main` that moved on
  without a textual conflict. This repo has no branch-protection "must be up to date"
  rule to surface that as `BEHIND`, so check the actual SHA. A `CONFLICTING`/`DIRTY`
  state and an advanced `main` need the same fix: merge latest `main`, resolve any
  conflicts, and re-run the review pass on the result before readying or merging.
- Every PR body starts with `**Origin:** Interactive session`, as in
  `.github/PULL_REQUEST_TEMPLATE.md`.
- CI must be green on the PR's head before it merges. No commit carries
  `[skip ci]`, the squash-merge included: every push to a PR runs CI, which is what
  the gate reads, and every merge runs CI on `main`, which checks the merged result
  the PR head never saw and measures backend coverage.
  - `transit-app-gotchas` owns the trailer's mechanism. A commit that carries it
    produces no run at all, so a gate has nothing to read rather than something to
    fail.
- For stacked PRs, retarget dependants to `main` before deleting their base branch;
  GitHub otherwise closes them.
- After a PR merge, clean up persistent local/VPS clones with `make git-cleanup`
  (dry run) and then `make git-cleanup-apply`. Both use `scripts/cleanup_git_state.py`,
  whose dry run is the deletion authority, then prune the poetry venvs that no
  remaining worktree owns.
  - Only clean local worktrees (with or without a branch) may be removed, and only
    when proven recoverable from `main` or from a merged PR's permanent head ref: the
    tip is that head or an ancestor of it.
  - Remote branches, `production`, and unique post-merge commits stay.
  - A `DELETE` row on a branch another session created stays too, unless the owner
    asked for a full sweep. Instead of the Make target, run the script's `--apply`
    with one `--protect <branch>` per such branch, then the `--venvs-only` pair.
    `/cleanup-merged` step 3 owns the procedure, including detached-HEAD rows.

## Process rules

- A mistake repeated twice is a missing guardrail. Capture it in the relevant skill,
  doc or check during the second occurrence.
- Promote recurring rules up the enforcement ladder: code structure → static
  analysis/tests → hooks → skills → this file. Do not keep expanding always-loaded
  prose when a deterministic check can enforce the invariant.
- Keep one canonical home per rule. Other files should point to it instead of copying
  its rationale and edge cases.
- When adding a cross-cutting concern, find every call site by searching for the
  operation itself, not for the helper. The sites that bypass the helper are the ones
  that get missed.

## Durable content only

- Comments and docstrings are not a second copy of the code. Keep them only when they
  explain one of these:
  - non-obvious rationale;
  - a durable invariant;
  - a security or data-safety boundary;
  - a public contract;
  - a nontrivial algorithm.

  Remove comments that restate the next line, describe a function's name or
  arguments, narrate routine control flow, or preserve historical phase/PR/session
  context. Prefer clear names, small functions, and tests as the durable explanation.
  During housekeeping, delete redundant prose and rewrite stale rationale instead of
  preserving it for completeness.
- Comments and docs state current, permanent facts, never who changed what or when.
  Do not cite a PR/issue number, a past bug, or a date as the reason code looks the
  way it does; state the underlying invariant directly instead. For example: "ties
  break on route_code ascending because the GROUP BY gives no ordering guarantee
  within a tie", not "fixed in PR #196". The task/PR narrative belongs in the PR
  description and commit history, not the source tree.
- Do not hardcode a measured benchmark (a specific row count, latency, or duration)
  as if it were a fixed fact. Live datasets and hardware drift, so a "measured 46.5s
  on 574M rows" comment goes stale silently and misleads the next reader. State the
  durable design rationale instead. An order-of-magnitude scale ("hundreds of
  millions of rows") is fine when it adds real intuition; a specific decaying number
  is not.
- Do not commit a markdown file that is a log of a past dev/refactor session (dated
  entries, "found X, fixed Y", slice-by-slice narrative) as permanent repo content.
  That belongs in the PR body or commit message, not a tracked file.
- Human docs come in Japanese/English pairs. A change to one side changes the other
  in the same PR. When the two disagree, the canonical side wins: Japanese for
  `docs/methodology.md`, `docs/deploy-standalone.md`, `feeds/README.md` and
  `frontend/public/**`, English everywhere else. `tests/unit/test_doc_translations.py`
  defines which files count and keeps each pair's outline, code, links and images in
  step.
