# Operations

English | [日本語](operations.ja.md)

Loading data, the make targets, and configuring a deployment. The
[README](../README.md#try-it-locally) gets a local copy running.
[Architecture](architecture.md) says where each table sits in the data path, and the
[standalone deployment guide](deploy-standalone.en.md) runs it on one host.

## Load data

History and live data load like this:

```bash
make catch-up-from-r2 APPLY=1 ANALYZE=1               # history: closed days from the R2 archive
make catch-up-from-r2 SEED_DAYS=3 APPLY=1 ANALYZE=1   # the same, for an empty database: its last 3 days
poetry run python gtfs_pipeline.py refresh-static     # live: each agency's timetable first,
poetry run python gtfs_pipeline.py ingest_live        # then a sample of its feed into updates_live
```

### History

History comes from the collector's daily archives in R2 (the four
`OBJECT_STORE_*` variables in `.env`; `make doctor` reports them). The catch-up
ingests each agency's archived days after its newest row in `updates`, loading R2's
newer timetables between them so each day joins the timetable in force on it, then
builds the aggregates.

- Without `APPLY=1` it prints the plan (days, timetable loads, download size) and
  changes nothing; `scripts/catch_up_from_r2.py`'s docstring has its rules.
- The bootstrap database is empty, so the first run needs `SEED_DAYS`.
- `AGENCY="1 9"` narrows it to some agencies.
- An agency the plan marks `REFUSED` stops the whole apply, so leave it out with
  `AGENCY=` or follow its refusal first.

`make check-aggs` then confirms the aggregates reach the newest day.

### Live and promoted days

Live data goes to `updates_live`: the collector's pushes in production,
`ingest_live` locally (load each agency's timetable first with
`gtfs_pipeline.py refresh-static`). It serves today's screens. Once a day closes,
promotion (the cron poke, an admin ingest run, or the standalone poller) copies it
into `updates`, and the next analyze aggregates it.

That copy holds only the polls the collector pushed, so an archive ingest that
reads the day's complete archive later replaces it (`pipeline/archive_replace.py`
defines complete). `make check-aggs` lists the days still held from the live copy.
The catch-up starts after the newest row, so it does not reach back to a promoted
day: ingest a folder holding both of that day's tarballs with
`make ingest FOLDER=<dir> AGENCY_ID=<id>`, then `make analyze-all`. For a
`static_join` agency whose timetable changed since that day, load the timetable in
force on it first, or its rows join the newer one.

### Add an agency

Add an agency from its GTFS-RT TripUpdates feed and GTFS static zip:

```bash
poetry run python gtfs_pipeline.py add_agency \
  --feed-url "https://example.test/trip_updates.pb" --static-url "https://example.test/gtfs.zip"
```

It names the agency and sets its timezone from the zip's `agency.txt`; pass
`--name` when `agency.txt` lists several agencies or names none. It polls the feed
every `POLL_INTERVAL_SEC` for `--probe-seconds` (default 120) and adds the agency
only when at least 80% of the feed's StopTimeUpdates join `stop_times.txt` on
`(trip_id, stop_sequence)`, the join `static_join` ingest makes. It then loads the
timetable it measured and, when the busiest poll holds enough StopTimeUpdates,
records the feed's RT field-coverage verdict; otherwise the poller's hourly
re-probe records it.

- A refusal prints the reason with the probe report, exits nonzero and adds
  nothing. `--dry-run` prints the same report and never writes.
- A feed that sends nothing during the probe is refused until it is in service,
  or added anyway with `--accept-empty`.
- If the agency is added but its timetable fails to load, the agency stays, the
  command exits 1, and ingest refuses the agency until
  `refresh-static --agency-id <id>` loads it.
- Without `--static-url`, `add_agency --name … --feed-url …` inserts the row with
  no strategies, so its feed is read as `aomori_regex`.

The standalone guide's [Add an agency](deploy-standalone.en.md#3-add-an-agency)
says what each verdict means and what to do about it.

## Disaster tools

These rewrite rows `updates` already holds, across the whole table. Normal
operation never needs them. Run one only when stored rows are known to be wrong,
and follow it with `make analyze-all FULL=1 && make check-aggs`.

- `scripts/repair_archive_rows.py` brings archive-ingested rows to what archive
  ingest assigns them today: the `captured_at` read from each file's own feed
  header, and, for `static_join` agencies, the timetable fields of rows ingested
  before a timetable was loaded, so load each `static_join` agency's current
  timetable first.
  - It targets whatever `CLICKHOUSE_*` and `DATABASE_URL` name, and prints both.
  - Without `--apply` it only reads, and reports per agency the rows that would
    move, the blank rows the timetables would fill, and the disk the rebuild
    needs.
  - `--apply` copies `updates` into `updates_repair` one partition at a time,
    verifies the copy, and swaps it in with `EXCHANGE TABLES`; the original rows
    stay in `updates_repair` until you drop it.
  - Rerun with `--resume`, and the same options, to finish a run that stopped
    partway.
  - `--extra-static 8=path/to/gtfs_static_20260816.zip` adds an older timetable
    for retired trips. The script's docstring has the details.
- `gtfs_pipeline.py restamp_archive` restamps archive-ingested rows with the time
  archive ingest assigns today. It prints the plan and writes nothing unless
  `--apply`.

`make fetch-ingest` replays the archives the Oracle collector still holds, the
days it has not uploaded to R2 yet. It needs SSH access to the collector VM.

## Commands

| Command | Purpose |
| --- | --- |
| `make db` | Build and start Postgres/PostGIS and ClickHouse, wait until both answer, then apply the Postgres migrations and the ClickHouse schema |
| `make db-down` | Stop databases and keep their volumes |
| `make migrate` | Apply pending Postgres migrations |
| `make load_static STATIC_PATH=./raw_archives_static` | Load static GTFS |
| `make ingest FOLDER=./raw_archives` | Load realtime archives (a `static_join` agency's timetable first) |
| `make analyze` | Rebuild one agency's changed dates (`FULL=1`: every date) |
| `make analyze-all` | Rebuild the changed dates' aggregates for all agencies (`FULL=1`: every date) |
| `make fetch-ingest` | Fetch Oracle archives and run the full local pipeline (`SINCE=YYYYMMDD` fetches only that day's RT archives and later; per-agency layout only) |
| `make catch-up-from-r2` | Plan catching every agency up from R2, timetable loads interleaved by day (`APPLY=1` runs it, `ANALYZE=1` analyzes after, `ALLOW_GAPS=1` passes a day R2 lacks and loads a timetable after days with no rows, `SEED_DAYS=3` starts an agency with no rows 3 JST days back, `AGENCY="8 53"` narrows it) |
| `make check-aggs` | Detect stale aggregate tables; list days still held from the live copy |
| `make digest` | Generate the daily delay digest (Markdown, ja/en); `TO="slack email"` sends it instead |
| `make deliver-council-report` | Email each agency's council summary for the previous month, once (`MONTH=YYYY-MM` for another); a frozen feature |
| `make ingest-weather` | Ingest daily weather observations (kill-switched by `WEATHER_INGEST_ENABLED`) |
| `make reprobe-rt-coverage` | Re-probe each agency whose RT field-coverage verdict is missing, refuted or about to lapse; probes only in service hours, so schedule it daily in the late morning |
| `make ask-eval` | Check the Ask gold set's stored signatures still match canonicalization (no database; pytest runs it too) |
| `make prune-query-log` | Delete `ask_query_log` rows older than 90 days (the API also runs this daily) |
| `make prune-pipeline-runs` | Delete `pipeline_runs` rows older than 90 days |
| `make prune-admin-audit` | Delete `admin_audit` rows older than 400 days (production `updates`' horizon; the API also runs this daily) |
| `make prune-personal-data` | Delete usage counts and login history older than 25 months, and expired sessions (the API also runs this daily) |
| `make doctor` | Check environment, ports, databases, and baked SPA |
| `make hooks` | Install/verify the mandatory gitleaks pre-commit hook |
| `make verify-secrets` | On-demand gitleaks scan of the full git history |
| `make verify-secrets-all-branches` | Gitleaks scan across every branch and tag, not just HEAD |
| `make geosql-up` | Start the optional local GeoSQL/Dekart spatial-SQL tool |
| `make geosql-down` | Stop GeoSQL/Dekart |
| `make oracle-tests` | Run the Oracle collector's shell test suite |
| `make git-cleanup` | Preview stale local Git cleanup |
| `make git-cleanup-apply` | Apply safe local Git cleanup |

To remove local database data completely, use `docker compose down -v`. This is
destructive and is not part of the normal reset flow.

## Configuration

Copy `.env.example` and set only what your environment needs. Important groups:

- `DATABASE_URL`, `CLICKHOUSE_*`: database connections.
- `GEMINI_API_KEY`, `OPENAI_API_KEY`, `CHAT_PROVIDERS`: Ask provider ladder. With no
  key for any provider listed in `CHAT_PROVIDERS` the API still starts, LLM-backed
  features are disabled and `/api/config` reports `llm_enabled: false`.
- `CRON_SECRET`: protects the internal live-ingest endpoint.
- `SESSION_SIGNING_KEY`: required by every sign-in method (OAuth or the local
  admin below). Startup refuses to boot with sign-in on while it is unset or the
  public dev default; generate one with `openssl rand -hex 32`. An anonymous-only
  deployment needs none.
- `GOOGLE_CLIENT_*`, `GITHUB_CLIENT_*`, `PUBLIC_BASE_URL`, `FRONTEND_BASE_URL`,
  `ADMIN_EMAILS`: optional admin sign-in through OAuth. Set all four client
  variables or none; startup refuses a partial set. Sign-in is for administrators
  only: `ADMIN_EMAILS` is the one way to make a new admin through SSO, and any
  other account is refused.
- `DEFAULT_ADMIN_USERNAME`, `DEFAULT_ADMIN_PASSWORD`: break-glass local-admin
  account, seeded (and re-seeded on every boot) only when both are set. It needs
  `SESSION_SIGNING_KEY` too, with or without OAuth. Rotating it is editing `.env`
  and restarting — the same mental model as rotating an OAuth client secret. Never
  set `DEFAULT_ADMIN_USERNAME` to a live SSO user's email: seeding refuses to
  promote an email that already belongs to a real OAuth-linked account, so a
  collision just logs an error and leaves that account untouched.
- `OPS_STATUS_REPO`: the git checkout the admin board's `github` collector reads,
  when it differs from its built-in default path. Unset on a host where that path
  doesn't exist and the board's `github` tile reads `unknown` rather than a real
  status.
- `OBJECT_STORE_*`: the R2 bucket and its credentials, for every command that
  reads or writes the archive, such as `make catch-up-from-r2` and
  `make sync-r2`.
- `COLLECTOR_DATA_DIR`, `AGENCY_IDS`: the collector's per-agency data directory
  ([Install or update](ops-monitoring-deploy.md#install-or-update)), and the
  agencies `make fetch` and `make fetch-ingest` loop over there, as space-separated
  ids. With `AGENCY_IDS` unset they loop over every `agencies.csv` row with a feed
  URL.

### Feature kill switches

Each key can be overridden from the admin control room's flags page;
`pipeline/flags.py` owns the resolution and caching rules. "Default" is the value
when neither an override nor the env var is set.

| Key | Env var | Default |
| --- | --- | --- |
| `ask_router_enabled` | `ASK_ROUTER_ENABLED` | on |
| `ask_llm_enabled` | `ASK_LLM_ENABLED` | on |
| `ask_followup_enabled` | `ASK_FOLLOWUP_ENABLED` | off |
| `ask_history_enabled` | `ASK_HISTORY_ENABLED` | on |
| `ask_intent_cache_enabled` | `ASK_INTENT_CACHE_ENABLED` | off |
| `ask_query_log_enabled` | `ASK_QUERY_LOG_ENABLED` | on |
| `weather_ingest_enabled` | `WEATHER_INGEST_ENABLED` | off |
| `openapi_docs_enabled` | `OPENAPI_DOCS_ENABLED` | off |
| `perf_debug_enabled` | `PERF_DEBUG_ENABLED` | off |
| `ml_forecast` | `ML_FORECAST_ENABLED` | off |
| `updates_prune_enabled` | `UPDATES_PRUNE_ENABLED` | off |
| `scheduled_delivery_enabled` | `SCHEDULED_DELIVERY_ENABLED` | off |

- `weather_ingest_enabled` gates the weather ingest and also the rain panel on
  the Why screen. With it off the panel is not mounted and `/weather_delay` is not
  requested.
- `openapi_docs_enabled` gates `/docs`, `/redoc`, and `/openapi.json`;
  `.env.example` turns it on for local dev.
- `ml_forecast` lets `GET /api/{agency_id}/forecast/heatmap` and
  `/forecast/overview` fill a cell from the ML model's fresh forecasts in
  `agg_route_forecast_ml`, marked `source: "ml"`; with it off, every cell is the
  historical baseline.
- `updates_prune_enabled` lets `gtfs_pipeline.py prune-updates` drop ClickHouse
  `updates` months past the horizon. The retention table in
  `docs/ops-monitoring-deploy.md` says what it drops and how to turn it on.
- `scheduled_delivery_enabled` lets `gtfs_pipeline.py digest --to slack|email`
  and `deliver-council-report` send the daily digest and the monthly council
  report. With it off they send and record nothing. Delivery goes to the
  deployment's own Slack channel and address lists, since readers have no account
  to subscribe with; `docs/deploy-standalone.en.md` ("Deliver the digest and the
  monthly report") sets it up.

### Sign-in and anonymous mode

Every reader page works signed out, whether or not SSO is configured, and so does
`POST /api/{agency_id}/delays/refresh`, under a per-caller rate limit (per address,
or per account when signed in) and a per-agency cooldown. Admin routes need an
admin session; the account routes (`/api/me/*`, saved conversations) need a
signed-in caller. Leaving all OAuth variables unset turns off SSO sign-in; only the
break-glass account can sign in, and only when it and `SESSION_SIGNING_KEY` are
set. With neither, the app runs in anonymous-only mode. Do not commit `.env`, API
keys, OAuth secrets, database passwords, or private keys.

### Secret scanning

`make bootstrap` installs a mandatory gitleaks pre-commit hook (see
`.pre-commit-config.yaml`) that scans every commit's staged content before it's
created; bootstrap fails if the hook can't be installed. Re-run `make hooks` on its
own after a clean checkout, a new machine, or a VPS clone — worktrees of the same
clone share one `.git/hooks` directory, so one run covers all of them.
`make doctor` reports whether the hook is currently installed.
`make verify-secrets` runs the same scanner against the full git history on demand,
and CI's `secrets-scan.yml` runs it again on every pull request and push to `main`
as a backstop for commits made without the hook installed.

## GeoSQL / Dekart

`make geosql-up` starts a local [Dekart](https://dekart.xyz/) instance for
exploratory spatial SQL, local-only and never wired into `check`/`test`/`serve`.
`tools/geosql/bootstrap.sh` prints the connection string to add, derived from
`DATABASE_URL` with a read-only session; it points at the dev Postgres/PostGIS
database, so the same read-only rule as any other dev-database access applies —
see `AGENTS.md`. `make geosql-down` stops it.
