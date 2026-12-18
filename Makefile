-include .env
# `.env` is the only mechanism that puts configuration into the environment --
# nothing in the app or the shell scripts loads it (no python-dotenv, no
# pydantic-settings), they all read bare `os.environ` / `${VAR:?}`. So the
# export must stay file-wide: narrowing it to an allowlist silently strips
# `serve`'s OAuth/LLM/session config and hard-breaks `fetch`, `fetch-ingest`
# and `sync-r2`, whose scripts require ORACLE_*/OBJECT_STORE_* with no default.
# Keeping the real DATABASE_URL out of the test path is `test`'s job, not this
# line's: it delegates to scripts/run_integration_tests.sh, which force-sets
# its own :5544/:8124 block regardless of what the caller exports.
export

# No literal fallback: an unset DATABASE_URL stops Make rather than guessing a
# target. A hardcoded localhost port can be another project's database, and
# `.env` is gitignored, so a git worktree has none until one is copied in.
DATABASE_URL ?=

# Expanded per recipe, not at parse time, so targets that need no database
# (lint, typecheck, frontend-*, bake) still run without one.
#
# `unexport` is what makes that true, and it is not optional. The file-wide
# `export` above hands every variable to each recipe's environment, and
# building that environment expands them -- including this one, whose
# expansion IS the error. Exported, a missing DATABASE_URL therefore stops
# every target that has a recipe at all, echoing its command first so the
# failure reads like the command's own. Recipes reference $(db_url)
# explicitly where they need it, so nothing depends on it being in the
# environment.
unexport db_url
db_url = $(if $(DATABASE_URL),$(DATABASE_URL),$(error DATABASE_URL is not set. Create a .env in this checkout (git worktrees do not inherit one) or pass DATABASE_URL= on the command line))
PORT        ?= 8000

.PHONY: all bootstrap doctor bake install native test oracle-tests fmt fmt-check lint typecheck check serve db db-down ch-test ch-test-down ch-bootstrap migrate migrate-down fetch fetch-ingest sync-r2 catch-up-from-r2 ingest load_static analyze analyze-all check-aggs check-migrations check-hash-token-cleanup digest deliver-council-report ingest-weather ingest-ml reprobe-rt-coverage seed-agencies prune-query-log verify-secrets verify-secrets-all-branches hooks geosql-up geosql-down git-cleanup git-cleanup-apply ask-eval frontend-install frontend-dev frontend-build capture-user-manual prune-pipeline-runs prune-admin-audit prune-personal-data

# Default target — first-run setup.
all: bootstrap

# ── First-run bootstrap ──────────────────────────────────────────────────────
# Idempotent: safe to re-run. Brings the project from a clean checkout to
# "ready to `make serve`". Skips data ingest (Path A or B) — that's a separate
# step because it needs either internet/feed_urls or Oracle SSH access.

bootstrap:
	@command -v poetry >/dev/null || { echo "ERROR: poetry not installed. https://python-poetry.org/"; exit 1; }
	@command -v docker >/dev/null || { echo "ERROR: docker not installed. https://www.docker.com/"; exit 1; }
	@command -v npm    >/dev/null || { echo "ERROR: npm not installed. brew install node"; exit 1; }
	@test -f .env || { cp .env.example .env && echo "→ created .env from .env.example"; }
	@test -n "$(DATABASE_URL)" || { echo "ERROR: DATABASE_URL is not set. Uncomment it in .env (its Databases section), or pass DATABASE_URL= to make bootstrap."; exit 1; }
	@echo "→ installing python deps"
	@poetry install
	@echo "→ installing npm deps"
	@cd frontend && npm install --silent
	@echo "→ bringing up Postgres + applying migrations"
	@$(MAKE) db
	@echo "→ seeding agencies from agencies.csv"
	@$(MAKE) seed-agencies
	@echo "→ building SPA + baking into api/static/ for single-origin serve"
	@$(MAKE) frontend-build
	@$(MAKE) bake
	@echo "→ installing the gitleaks pre-commit hook (mandatory — see scripts/setup_git_hooks.sh)"
	@$(MAKE) hooks
	@echo ""
	@echo "✓ bootstrap done. Next:"
	@echo "    make doctor       # sanity check"
	@echo "    make serve        # then open http://localhost:8000"

# Copy the Vite build into api/static so FastAPI serves SPA + API on one origin.
# Same layout the Dockerfile uses in prod. Manifest-stripping is shared with
# the Dockerfile via scripts/strip_vite_manifest.sh — see that file for why.
bake:
	@rm -rf api/static
	@cp -R frontend/dist api/static
	@sh scripts/strip_vite_manifest.sh api/static
	@echo "→ baked frontend/dist → api/static/"

# ── Sanity check ─────────────────────────────────────────────────────────────
# Reports the state of env, DB container, port 8000, and sign-in env without
# starting anything. Exit code 0 always — informational.
# The sign-in lines read the values Make exported from `.env`, the same ones
# `make serve` hands the app, so duplicates, CRLF endings and inline comments
# resolve as they do there. The ClickHouse and R2 lines count `.env`
# assignments with `grep -c`, which prints no count at all for a file it
# cannot open, so an empty count (no readable `.env`) is read as zero.

doctor:
	@echo "── env ──"
	@test -f .env && echo "  .env present" || echo "  .env MISSING (run \`cp .env.example .env\`)"
	@grep -qE '^(GEMINI_API_KEY|OPENAI_API_KEY)=..+' .env 2>/dev/null && echo "  LLM provider key set" || echo "  no GEMINI_API_KEY/OPENAI_API_KEY (LLM-backed Ask features off; the API still starts)"
	@n=0; for v in "$$GOOGLE_CLIENT_ID" "$$GOOGLE_CLIENT_SECRET" "$$GITHUB_CLIENT_ID" "$$GITHUB_CLIENT_SECRET"; do \
			if [ -n "$$v" ]; then n=$$((n + 1)); fi; done; \
		k=$$(printf '%s' "$$SESSION_SIGNING_KEY" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$$//'); \
		if [ "$$n" = "4" ]; then echo "  SSO env: all 4 OAuth client vars set (login enabled)"; \
		elif [ "$$n" = "0" ]; then echo "  SSO env: none set (no OAuth sign-in)"; \
		else echo "  SSO env: PARTIAL ($$n/4) — startup will fail"; fi; \
		if [ -n "$$k" ] && [ "$$k" != "dev-only-not-secret" ]; then echo "  SESSION_SIGNING_KEY: set"; \
		elif [ "$$n" = "4" ] || { [ -n "$$DEFAULT_ADMIN_USERNAME" ] && [ -n "$$DEFAULT_ADMIN_PASSWORD" ]; }; then \
			echo "  SESSION_SIGNING_KEY: MISSING or the dev default — sign-in is on, startup will fail (\`openssl rand -hex 32\`)"; \
		else echo "  SESSION_SIGNING_KEY: unset (fine with no sign-in method)"; fi
	@n=$$(grep -cE '^(CLICKHOUSE_USER|CLICKHOUSE_PASSWORD|CLICKHOUSE_DATABASE)=..+' .env 2>/dev/null || true); n=$${n:-0}; \
		if [ "$$n" = "3" ]; then echo "  CLICKHOUSE env: all 3 set"; \
		else echo "  CLICKHOUSE env: PARTIAL ($$n/3) — \`make ch-bootstrap\` will fail"; fi
	@n=$$(grep -cE '^OBJECT_STORE_(ENDPOINT|BUCKET|ACCESS_KEY_ID|SECRET_ACCESS_KEY)=..+' .env 2>/dev/null || true); n=$${n:-0}; \
		if [ "$$n" = "4" ]; then echo "  R2 env: all 4 set (\`make catch-up-from-r2 SEED_DAYS=3\` plans filling an empty DB)"; \
		elif [ "$$n" = "0" ]; then echo "  R2 env: none set (no real data; ask the owner for a read-only key)"; \
		else echo "  R2 env: PARTIAL ($$n/4) — \`make catch-up-from-r2\` will fail"; fi
	@echo "── db ──"
	@running=$$(docker compose ps --services --filter status=running 2>/dev/null); \
		echo "$$running" | grep -qx db && echo "  db: running" || echo "  db NOT running — \`make db\`"; \
		echo "$$running" | grep -qx clickhouse && echo "  clickhouse: running" || echo "  clickhouse NOT running — \`make db\`"
	@echo "── standalone (docs/deploy-standalone.en.md) ──"
	@running=$$(docker compose --profile standalone ps --services --filter status=running 2>/dev/null); \
		if echo "$$running" | grep -qx app && echo "$$running" | grep -qx poller; then echo "  app and poller: running"; \
		else echo "  app/poller not running — only a standalone deployment needs them; see docs/deploy-standalone.en.md"; fi; \
		states=$$(docker compose --profile standalone ps -a --format '{{.Service}} {{.State}} {{.ExitCode}}' 2>/dev/null); \
		echo "$$states" | grep -qE '^migrate [a-z]+ [1-9]' \
			&& echo "  schema step (migrate) FAILED — \`docker compose --profile standalone logs migrate\`"; \
		for s in app poller; do \
			echo "$$states" | grep -qE "^$$s (restarting|exited) " \
				&& echo "  $$s is restarting or has exited — \`docker compose --profile standalone logs $$s\`"; \
		done; true
	@echo "── port 8000 ──"
	@pid=$$(lsof -ti :8000 2>/dev/null | tr '\n' ' ' || true); \
		if [ -n "$$pid" ]; then echo "  in use by PID(s) $${pid}— kill before \`make serve\`"; \
		else echo "  free"; fi
	@echo "── api/static ──"
	@test -d api/static && echo "  baked SPA present (single-origin works)" \
		|| echo "  not baked — \`make bake\` or run Vite via \`make frontend-dev\`"
	@echo "── git hooks ──"
	@if bash scripts/setup_git_hooks.sh --check >/dev/null 2>&1; then \
			echo "  gitleaks pre-commit hook installed"; \
		else \
			echo "  gitleaks pre-commit hook MISSING or invalid — \`make hooks\` (commits are NOT scanned locally)"; \
		fi

install:
	poetry install

# The Rust decoder static_join uses when it is installed (docs/architecture.md).
# Needs rustup; native/rust-toolchain.toml pins the compiler.
native:
	poetry run pip install ./native/transit_native

# ── Quality ──────────────────────────────────────────────────────────────────

fmt:
	poetry run ruff format .

fmt-check:
	poetry run ruff format --check .

lint:
	poetry run ruff check .

typecheck:
	poetry run mypy

check: fmt-check lint typecheck test

# Post-merge local maintenance. Planning is the default; apply rechecks every
# candidate immediately before removing local refs/worktrees, then prunes the
# poetry venvs no remaining worktree owns.
git-cleanup:
	python3 scripts/cleanup_git_state.py
	python3 scripts/daily_git_hygiene.py --venvs-only

git-cleanup-apply:
	python3 scripts/cleanup_git_state.py --apply
	python3 scripts/daily_git_hygiene.py --venvs-only --apply

# ── Tests ─────────────────────────────────────────────────────────────────────
# Runs against the throwaway :5544/:8124 stack via scripts/run_integration_tests.sh,
# never this Makefile's own DATABASE_URL (which points at the real, read-only dev
# database) -- see that script for why it force-sets its own block instead of
# trusting the caller's environment.

test:
	scripts/run_integration_tests.sh

# Runs every oracle_cloud/v3/tests/test_*.sh suite (each self-contained via
# fake curl/aws shims — no real network or Oracle VM access needed) and
# summarizes pass/fail. Exits non-zero if any suite fails, so it can gate CI.
oracle-tests:
	@bash scripts/run_oracle_tests.sh

# ── Server ───────────────────────────────────────────────────────────────────

# Keeps dev's `updates_live` fresh without an Oracle collector or a manual
# refresh click: re-runs `ingest_live` (all configured agencies) on a fixed
# interval, backgrounded alongside uvicorn and killed with it. Opt IN per-run with
# `LOCAL_RT_POLL=1 make serve` — default off, since `ingest_live` with no
# `--agency-id` fetches every configured agency's real feed_url every
# interval, and this is a plain dev convenience, not something that should
# put continuous, uncoordinated load on real third-party agency servers by
# default. It also holds the same ingest/analyze advisory lock a manual
# `gtfs_pipeline.py ingest`/`analyze_all` needs, so expect an occasional
# transient lock-contention exit from either side if both run at once.
serve:
	@trap 'kill 0' EXIT; \
	if [ "$${LOCAL_RT_POLL:-0}" = "1" ]; then \
		LOCAL_RT_POLL_INTERVAL_SEC=$${LOCAL_RT_POLL_INTERVAL_SEC:-30} bash scripts/dev/local_rt_poller.sh >>/tmp/transit-local-rt-poller.log 2>&1 & \
	fi; \
	DATABASE_URL=$(db_url) poetry run uvicorn api.main:app --reload \
		--reload-dir api --reload-dir pipeline --reload-dir db --reload-dir ml --reload-dir scripts \
		--port $(PORT) --no-access-log

# ── Database ─────────────────────────────────────────────────────────────────

db:
	docker compose up -d --build
	docker compose exec db sh -c 'until pg_isready -h localhost -U transit -d transit; do sleep 1; done'
	docker compose exec clickhouse sh -c 'until wget --spider -q http://localhost:8123/ping; do sleep 1; done'
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py schema-up

db-down:
	docker compose down

# ── GeoSQL / Dekart (optional, local-only) ──────────────────────────────────
# Self-hosted map-rendering spatial-SQL tool. Never wired into check/test/serve.
# See docs/operations.md "GeoSQL / Dekart" for the read-only usage rule.

geosql-up:
	docker compose -f tools/geosql/compose.yml up -d
	@echo "→ Dekart UI: http://localhost:8080 — run tools/geosql/bootstrap.sh once, then add the connection."

geosql-down:
	docker compose -f tools/geosql/compose.yml down

ch-test:
	@docker rm -f transit-test-ch 2>/dev/null || true
	docker run -d --rm --name transit-test-ch \
	  -e CLICKHOUSE_USER=transit -e CLICKHOUSE_PASSWORD=transit -e CLICKHOUSE_DB=transit_test \
	  -p 127.0.0.1:8124:8123 clickhouse/clickhouse-server:26.8

ch-test-down:
	docker rm -f transit-test-ch 2>/dev/null || true

ch-bootstrap:
	poetry run python -c "from pipeline.clickhouse import get_client; \
	from db.clickhouse.bootstrap import apply_schema; apply_schema(get_client())"

migrate:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py migrate up

# Destructive: rolls back applied schema migrations. Requires CONFIRM=1 so a
# stray `make migrate-down` (no confirmation, possibly against the wrong
# DATABASE_URL) can't silently roll back a real database; the unconfirmed
# path prints which database it would have targeted instead.
migrate-down:
	@if [ "$(CONFIRM)" != "1" ]; then \
		echo "Refusing to roll back migrations without CONFIRM=1."; \
		DATABASE_URL=$(db_url) poetry run python -c 'from gtfs_pipeline import describe_target; import os; print("Target:", describe_target(os.environ["DATABASE_URL"]))'; \
		exit 1; \
	fi
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py migrate down $(if $(TARGET),--target $(TARGET),)

# ── Data fetch (pull from Oracle Cloud collection server) ────────────────────
# Requires: ORACLE_HOST, ORACLE_USER, ORACLE_SSH_KEY or ORACLE_SSH_KEY_PATH
#
# History lives in Cloudflare R2, not on the VM: the VM's own cron uploads
# each archive (oracle_cloud/v3/bin/sync-r2.sh), then spool-cleanup.sh deletes
# it from the VM once R2 holds it. So `fetch` copies only the few archives not
# yet uploaded, plus each agency's current static zip, and cannot rebuild a
# local copy of history. For that, sync
# from the bucket's rt/<id>/ and static/<id>/ prefixes instead. The aws CLI
# reads only AWS_* credentials, so map .env's OBJECT_STORE_* onto them first:
#   AWS_ACCESS_KEY_ID="$OBJECT_STORE_ACCESS_KEY_ID" \
#   AWS_SECRET_ACCESS_KEY="$OBJECT_STORE_SECRET_ACCESS_KEY" \
#   aws s3 sync "s3://$OBJECT_STORE_BUCKET/rt/<id>" raw_archives/<id> \
#     --endpoint-url "$OBJECT_STORE_ENDPOINT"
# `sync-r2` is a manual fallback for an upload the VM did not make.

fetch:
	bash scripts/fetch_archives.sh

fetch-ingest:
	bash scripts/fetch_and_ingest.sh

# Mirror local raw_archives/raw_archives_static to Cloudflare R2 (see .env's
# OBJECT_STORE_* vars). Run after `make fetch`.
sync-r2:
	bash scripts/sync_archives_to_r2.sh

# Catch every agency up from R2 (OBJECT_STORE_* in .env): its archived days
# after its newest row in `updates`, with R2's newer timetables loaded between
# them so each JST day joins the timetable in force on it. The rules and
# refusals are in scripts/catch_up_from_r2.py's docstring, and
# docs/deploy-railway.md covers it beside the rest of R2.
# Prints the plan only, reading the databases and listing R2. APPLY=1 runs it
# (after a typed confirmation), ANALYZE=1 analyzes afterwards, and ALLOW_GAPS=1
# passes a day R2 has no archive for and loads a timetable after days with no rows.
# SEED_DAYS=3 starts each agency with no rows 3 days back, which is how a fresh
# database gets real data: `make catch-up-from-r2 SEED_DAYS=3 APPLY=1 ANALYZE=1`.
# Narrow it with AGENCY="8 53", not AGENCY_ID: a local .env that sets AGENCY_ID
# would otherwise narrow every run, and a partial catch-up reads like a whole one.
catch-up-from-r2:
	DATABASE_URL=$(db_url) poetry run python scripts/catch_up_from_r2.py $(foreach a,$(AGENCY),--agency-id $(a)) $(if $(APPLY),--apply,) $(if $(ANALYZE),--analyze,) $(if $(ALLOW_GAPS),--allow-gaps,) $(if $(SEED_DAYS),--seed-days $(SEED_DAYS),)

# ── Pipeline ─────────────────────────────────────────────────────────────────
# Usage: make ingest FOLDER=./raw_archives
# Usage: make load_static STATIC_PATH=./raw_archives_static
# Usage: make ingest FOLDER=./raw_archives AGENCY_ID=1

ingest:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py ingest $(FOLDER) $(if $(AGENCY_ID),--agency-id $(AGENCY_ID),)

# Not named PATH: the Makefile's bare `export` directive would export a
# command-line PATH=... override into every recipe's environment, clobbering
# the real $PATH and breaking `poetry`/every other command in this recipe.
load_static:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py load_static $(STATIC_PATH) $(if $(AGENCY_ID),--agency-id $(AGENCY_ID),)

analyze:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py analyze $(if $(AGENCY_ID),--agency-id $(AGENCY_ID),) $(if $(FULL),--full,)

analyze-all:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py analyze_all $(if $(FULL),--full,)

check-aggs:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py check_aggs

check-migrations:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py check_migrations

check-hash-token-cleanup:
	DATABASE_URL=$(db_url) poetry run python scripts/check_hash_token_cleanup.py

# TO="slack email" sends the digest to those channels instead of printing it;
# add stdout to TO to do both. FINAL=1 marks the day's last run.
digest:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py digest $(if $(DAY),--day $(DAY),) $(if $(LOCALE),--locale $(LOCALE),) $(if $(FINAL),--final,) $(foreach t,$(TO),--to $(t))

deliver-council-report:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py deliver-council-report $(if $(MONTH),--month $(MONTH),) $(if $(LOCALE),--locale $(LOCALE),)

# Observed daily weather for each agency's representative station. Idempotent:
# re-runnable, upserts on (station_id, obs_date), and only fetches the
# station-days it doesn't already have a current copy of. No-op unless
# WEATHER_INGEST_ENABLED is set (see .env.example); meant to be scheduled
# daily, since the source publishes its point observations for a short rolling
# window only.
ingest-weather:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py ingest_weather $(if $(DAYS),--days $(DAYS),)

# Pulls the ML workbench's latest published forecast, every weekly evaluation
# summary and live scorecard, and the daily GTFS-RT validator summaries (R2
# `transit-ml`, read with ML_STORE_* from .env) into agg_route_forecast_ml,
# ml_evaluations, ml_live_evaluations and rt_validation_daily.
# Idempotent: upserts on each table's key. Writes $(db_url), so it is an operator step against the dev database.
ingest-ml:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py ingest_ml

# Renews each agency's RT field-coverage verdict that is missing, refuted or
# about to lapse, by probing its live feed (pipeline/rt_coverage_reprobe.py).
# Probes only inside each agency's service hours and does nothing otherwise,
# so schedule it daily in the late morning. Writes $(db_url).
reprobe-rt-coverage:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py reprobe_rt_coverage

# Idempotent: re-runnable, upserts on feed_url uniqueness.
seed-agencies:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py seed_agencies $(if $(CSV),$(CSV),agencies.csv)

prune-query-log:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py prune_query_log --days 90

prune-pipeline-runs:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py prune-pipeline-runs --days 90

prune-admin-audit:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py prune-admin-audit --days 400

prune-personal-data:
	DATABASE_URL=$(db_url) poetry run python gtfs_pipeline.py prune-personal-data --months 25

frontend-install:
	cd frontend && npm install

frontend-dev:
	cd frontend && npm run dev

frontend-build:
	cd frontend && npm install && npm run build

# Recaptures the in-app user manual's screenshots (frontend/public/user-manual/):
# build+bake a production bundle first (the dev server's dev-only sidebar
# section would otherwise leak into every scene), then run this. It captures
# as a signed-out reader, so it needs no sign-in.
capture-user-manual:
	poetry run python scripts/capture_user_manual_screenshots.py

# ── Secret scanning ──────────────────────────────────────────────────────────
# Defense-in-depth. The pre-commit hook scans staged content on every
# commit (see .pre-commit-config.yaml). This target re-scans the full git
# history reachable from HEAD on demand — broader than the commit-time
# hook, so a secret introduced on a feature branch gets caught. Pass
# `--no-git` to gitleaks if you want a working-tree-only scan instead.
# Calls gitleaks directly because pre-commit's gitleaks hook is hard-wired
# to `protect --staged`.

verify-secrets:
	@command -v gitleaks >/dev/null || { echo "ERROR: gitleaks not installed. brew install gitleaks"; exit 1; }
	gitleaks detect --redact --no-banner --source .

# Reproduces .github/workflows/secrets-scan-full-history.yml locally: fetches
# every branch and tag, then scans history reachable from any of them, not
# just HEAD's. `verify-secrets` above only ever sees HEAD's own ancestry, so
# it can't catch a secret that only exists on some other branch.
verify-secrets-all-branches:
	@command -v gitleaks >/dev/null || { echo "ERROR: gitleaks not installed. brew install gitleaks"; exit 1; }
	git fetch --no-tags origin '+refs/heads/*:refs/remotes/origin/*'
	git fetch --tags origin
	gitleaks detect --redact --no-banner --source . --log-opts="--all"

# Mandatory local first line of defense: installs the pinned gitleaks binary
# (if missing) and the pre-commit hook that runs it on every commit, then
# verifies the installed hook is real (executable, pre-commit-managed, not
# shadowed by a core.hooksPath override). Fails the target — and therefore
# `make bootstrap`, which depends on it — if any step can't complete; a
# workstation or VPS clone with no local hook has no secret-scanning gate
# until the next push reaches CI. `git worktree`s share one .git/hooks
# directory, so one run against a clone covers every worktree cut from it.
hooks:
	@bash scripts/setup_git_hooks.sh

# ── Ask eval (local; pytest runs the same check) ─────────────────────────────
# Checks that every gold entry's stored signature survives canonicalization:
# no database, router or LLM is involved. Regenerate the gold set after card
# changes: poetry run python scripts/_gen_phase35_gold.py > tests/ask_eval/gold_questions.jsonl

ask-eval:
	poetry run python scripts/ask_eval.py
