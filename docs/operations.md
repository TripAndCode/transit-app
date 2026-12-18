# Operations

English | [日本語](operations.ja.md)

Loading data, the commands, and configuring a deployment. The
[README](../README.md#run-it-locally) gets a local copy running.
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

History comes from the collector's daily archives in R2 (the `OBJECT_STORE_*`
variables; `make doctor` reports them). For each agency, the catch-up ingests the
archived days after its newest row in `updates`. It loads R2's newer timetables
between those days, so each day joins the timetable in force on it, and then
builds the aggregates.

- Without `APPLY=1` it prints the plan (days, timetable loads, download size) and
  changes nothing. `scripts/catch_up_from_r2.py`'s docstring has its rules.
- An empty database, such as the bootstrap one, needs `SEED_DAYS` on its first run.
- `AGENCY="1 9"` narrows it to some agencies.
- An agency the plan marks `REFUSED` stops the whole apply. Leave it out with
  `AGENCY=`, or deal with its refusal first.

`make check-aggs` then confirms the aggregates reach the newest day.

### Live and promoted days

Live data goes to `updates_live`: the collector's pushes in production, and
`ingest_live` locally, once `refresh-static` has loaded each agency's timetable. It
serves today's screens. Once a day closes, promotion copies it into `updates`, and
the next analyze aggregates it. Promotion runs from the cron poke, an admin ingest
run, or the standalone poller.

The promoted copy holds only the polls the collector pushed. An archive ingest that
later reads the day's complete archive replaces it (`pipeline/archive_replace.py`
defines complete), and `make check-aggs` lists the days still held from the live
copy. The catch-up starts after the newest row, so it never reaches back to a
promoted day. To replace one:

1. For a `static_join` agency whose timetable has changed since that day, load the
   timetable in force on it first, or its rows join the newer one.
2. Ingest a folder holding both of that day's tarballs with
   `make ingest FOLDER=<dir> AGENCY_ID=<id>`.
3. Run `make analyze-all`.

### Add an agency

`add_agency` adds an agency from its GTFS-RT TripUpdates feed and its GTFS static
zip:

```bash
poetry run python gtfs_pipeline.py add_agency \
  --feed-url "https://example.test/trip_updates.pb" --static-url "https://example.test/gtfs.zip"
```

- It takes the agency's name and timezone from the zip's `agency.txt`. Pass
  `--name` when `agency.txt` lists several agencies or none.
- It polls the feed every `POLL_INTERVAL_SEC` for `--probe-seconds` (default 120).
  It adds the agency only when at least 80% of the feed's StopTimeUpdates join
  `stop_times.txt` on `(trip_id, stop_sequence)`, the join `static_join` ingest
  makes.
- It then loads the timetable it measured. When the busiest poll holds enough
  StopTimeUpdates, it also records the feed's RT field-coverage verdict;
  otherwise the poller's hourly re-probe records it.
- A refusal prints the reason with the probe report, exits nonzero and adds
  nothing. `--dry-run` prints the same report and never writes.
- A feed that sends nothing during the probe is refused until it is in service.
  `--accept-empty` adds it anyway.
- If the agency is added but its timetable fails to load, the agency stays and the
  command exits 1. Ingest refuses the agency until
  `refresh-static --agency-id <id>` loads the timetable.
- Without `--static-url`, `add_agency --name … --feed-url …` inserts the row with
  no strategies, so its feed is read as `aomori_regex`.

The standalone guide's [Add an agency](deploy-standalone.en.md#3-add-an-agency)
says what each verdict means and what to do about it.

### Repair stored rows

These tools rewrite rows `updates` already holds, across the whole table. Normal
operation never needs them. Run one only when stored rows are known to be wrong,
then run `make analyze-all FULL=1 && make check-aggs`.

- `scripts/repair_archive_rows.py` brings archive-ingested rows to what archive
  ingest assigns them today: the `captured_at` read from each file's own feed
  header and, for `static_join` agencies, the timetable fields of rows ingested
  before a timetable was loaded. Load each `static_join` agency's current
  timetable first.
  - It targets whatever `CLICKHOUSE_*` and `DATABASE_URL` name, and prints both.
  - Without `--apply` it only reads. It reports per agency the rows that would
    move, the blank rows the timetables would fill, and the disk the rebuild
    needs.
  - `--apply` copies `updates` into `updates_repair` one partition at a time,
    verifies the copy, and swaps it in with `EXCHANGE TABLES`. The original rows
    stay in `updates_repair` until you drop it.
  - `--resume`, with the same options, finishes a run that stopped partway.
  - `--extra-static 8=path/to/gtfs_static_20260816.zip` adds an older timetable
    for retired trips. The script's docstring has the details.
- `gtfs_pipeline.py restamp_archive` restamps archive-ingested rows with the time
  archive ingest assigns today. It prints the plan and writes nothing without
  `--apply`.

`make fetch-ingest` replays the archives the Oracle collector still holds, the
days it has not uploaded to R2 yet. It needs SSH access to the collector VM.

### Timetable archive upkeep

ClickHouse keeps every timetable an agency loads, so each day can be judged by its
own ([Architecture](architecture.md#each-day-judged-by-its-own-timetable)). These
steps keep that archive complete. Each script reports what it would write and
writes only with `--apply`; its docstring has the rules.

- A ClickHouse that predates an archive table, or the dwell and running-time
  tables, needs its schema applied before the next `load_static` or `analyze`:
  `make ch-bootstrap`, or a deploy's schema step.
- A Postgres without `static_version_contents` needs `make migrate` before the next
  `load_static` or `analyze`.
- `scripts/backfill_timetable_archive.py` fills the archive from the kept static
  zips, for version names loaded before the archive kept them. It loads each zip
  into the throwaway, migrated Postgres that `--scratch-database-url` names.
  - `--headways` records again the headways of archived timetables not kept at the
    current `agg_route_headway` version.
  - `--calendars` keeps the calendars of timetables archived before calendars
    were.
- `scripts/fill_version_contents.py` copies into `static_version_contents` the
  mappings written before that mirror existed.
- `scripts/write_refiled_history.py` writes the refiled dates outside analyze's
  rebuild scope (`pipeline/refiled.py`). Run it again whenever the filing rules
  (`pipeline.refiled.RULES`) change.
- `scripts/fill_planned_stop_events.py` computes the planned stop events of days
  saved before stop events were saved beside their trips. It fills a day only when
  the timetable in force that day has its calendar archived and plans the day's
  saved trip count.

## Commands

Make reads `.env` itself, and its values outrank the shell environment. To aim a
target at another database, pass the variable after the target:
`make analyze-all DATABASE_URL=…`.

### Set up and run

| Command | Purpose |
| --- | --- |
| `make bootstrap` | First run, safe to repeat: install dependencies, create `.env` from `.env.example` when missing, stop if `DATABASE_URL` is still empty, run `make db` and `make seed-agencies`, build and bake the SPA, install the gitleaks hook. It loads no data |
| `make doctor` | Check environment, ports, databases, and baked SPA |
| `make serve` | Run the API with reload on `PORT` (default 8000), serving the baked SPA. `LOCAL_RT_POLL=1` also runs `ingest_live` for every agency every 30 seconds (`LOCAL_RT_POLL_INTERVAL_SEC`) |
| `make bake` | Copy the Vite build into `api/static`, so the API serves the SPA from one origin as the production image does |
| `make db` | Build and start Postgres/PostGIS and ClickHouse, wait until both answer, then apply the Postgres migrations and the ClickHouse schema |
| `make db-down` | Stop databases and keep their volumes |
| `make ch-bootstrap` | Apply the ClickHouse schema |
| `make migrate` | Apply pending Postgres migrations |
| `make migrate-down CONFIRM=1` | Roll back the newest migration (`TARGET=<version>`: back to, not including, that version). Without `CONFIRM=1` it prints the target database and exits 1 |
| `make check-migrations` | Report unapplied migrations; exit nonzero when the schema is behind |
| `make seed-agencies` | Upsert agencies from `agencies.csv` (`CSV=<file>` for another); idempotent |

### Develop

```bash
make check                  # fmt-check, lint, typecheck, then test on a throwaway database pair
scripts/run_integration_tests.sh tests/query/test_tool_queries.py -v
scripts/run_full_ci.sh      # CI's backend job, on its own Postgres/ClickHouse pair
```

For frontend work with hot reload, run `make frontend-dev` (Vite on `:5173`, proxying
API requests) beside `make serve`. To sign in through Vite, set
`FRONTEND_BASE_URL=http://localhost:5173` in `.env`. OAuth callbacks still reach
`:8000`, and the redirect after sign-in returns to `:5173`. [`AGENTS.md`](../AGENTS.md)
lists every check CI runs and which databases a test may touch.

### Load and analyze

| Command | Purpose |
| --- | --- |
| `make load_static STATIC_PATH=./raw_archives_static` | Load static GTFS |
| `make ingest FOLDER=./raw_archives` | Load realtime archives (a `static_join` agency's timetable first) |
| `make analyze` | Rebuild one agency's changed dates (`FULL=1`: every date) |
| `make analyze-all` | Rebuild the changed dates' aggregates for all agencies (`FULL=1`: every date) |
| `make catch-up-from-r2` | Plan catching every agency up from R2, timetable loads interleaved by day (`APPLY=1` runs it, `ANALYZE=1` analyzes after, `ALLOW_GAPS=1` passes a day R2 lacks and loads a timetable after days with no rows, `SEED_DAYS=3` starts an agency with no rows 3 JST days back, `AGENCY="8 53"` narrows it) |
| `make check-aggs` | Detect stale aggregate tables; list days still held from the live copy |
| `make fetch` | Copy from the Oracle collector the archives it has not uploaded to R2 yet, and each agency's current static zip. It cannot rebuild a local copy of history; sync from R2 for that |
| `make fetch-ingest` | Fetch Oracle archives and run the full local pipeline (`SINCE=YYYYMMDD` fetches only that day's RT archives and later; per-agency layout only) |
| `make sync-r2` | Mirror local `raw_archives` and `raw_archives_static` to R2 after `make fetch`; a fallback for an upload the collector did not make |
| `make ingest-ml` | Pull the latest ML forecasts, evaluations and GTFS-RT validator summaries from the ML store bucket (`ML_STORE_*`) into Postgres; idempotent |
| `make ingest-weather` | Ingest daily weather observations (kill-switched by `WEATHER_INGEST_ENABLED`) |
| `make reprobe-rt-coverage` | Re-probe each agency whose RT field-coverage verdict is missing, refuted or about to lapse; probes only in service hours, so schedule it daily in the late morning |

### Reports and retention

| Command | Purpose |
| --- | --- |
| `make digest` | Generate the daily delay digest (Markdown, ja/en) for yesterday JST (`DAY=YYYY-MM-DD`, `LOCALE=en`); `TO="slack email"` sends it instead |
| `make deliver-council-report` | Email each agency's council summary for the previous month, once (`MONTH=YYYY-MM` for another); a frozen feature |
| `make prune-query-log` | Delete `ask_query_log` rows older than 90 days (the API also runs this daily) |
| `make prune-pipeline-runs` | Delete `pipeline_runs` rows older than 90 days |
| `make prune-admin-audit` | Delete `admin_audit` rows older than 400 days (production `updates`' horizon; the API also runs this daily) |
| `make prune-personal-data` | Delete usage counts and login history older than 25 months, and expired sessions (the API also runs this daily) |
| `make check-hash-token-cleanup` | Report whether the raw `sessions.sid` column may be dropped yet; read-only |

### Repository and tools

| Command | Purpose |
| --- | --- |
| `make hooks` | Install/verify the mandatory gitleaks pre-commit hook |
| `make verify-secrets` | On-demand gitleaks scan of the full git history |
| `make verify-secrets-all-branches` | Gitleaks scan across every branch and tag, not just HEAD |
| `make geosql-up` | Start the optional local GeoSQL/Dekart spatial-SQL tool |
| `make geosql-down` | Stop GeoSQL/Dekart |
| `make oracle-tests` | Run the Oracle collector's shell test suite |
| `make git-cleanup` | Preview stale local Git cleanup |
| `make git-cleanup-apply` | Apply safe local Git cleanup |
| `make ask-eval` | Check the Ask gold set's stored signatures still match canonicalization (no database; pytest runs it too) |
| `make capture-user-manual` | Capture the user manual's screenshots as a signed-out reader; build and bake a production bundle first |

### Pipeline subcommands

Run these as `poetry run python gtfs_pipeline.py <command>`; `--help` lists each
one's options. Some also have make targets, which don't pass every flag.

| Command | Purpose |
| --- | --- |
| `schema-up` | `migrate up`, then apply the ClickHouse schema |
| `migrate up`, `migrate down` | Apply or roll back Postgres migrations. `--allow-destructive-up <version>` (or `MIGRATE_ALLOW_DESTRUCTIVE_UP=V1,V2`) lets a pending up migration that loses data below the database's retention floor run; `--force-destructive` does the same for a down migration (`db/migrations/README.md`) |
| `refresh-static` | Fetch and load each agency's timetable when its source has a newer one (`--agency-id <id>`; `--force` reloads anyway) |
| `ingest_live` | Fetch each agency's live feed once into `updates_live` (`--agency-id <id>`) |
| `poll` | The standalone poller: poll every enabled agency's feed, archive it and ingest it (`--interval`, else `POLL_INTERVAL_SEC`, else 60 seconds; `--archive-dir`, else `POLLER_ARCHIVE_DIR`, else `./archive`) |
| `ingest_alerts` | Read each agency's GTFS-RT Service Alerts feed (its `alerts_url`) once |
| `rebuild_places` | Rebuild the cross-operator places from every agency's stops |
| `add_agency` | See [Add an agency](#add-an-agency) |
| `restamp_archive` | See [Repair stored rows](#repair-stored-rows) |
| `prune-updates` | Drop ClickHouse `updates` months past the horizon whose aggregates are complete. It drops nothing unless `updates_prune_enabled` is on; `--dry-run` lists what it would drop |

To remove local database data completely, use `docker compose down -v`. This is
destructive and is not part of the normal reset flow.

## Configuration

`.env.example` carries a comment on each variable it lists. Copy it to `.env` and
set only what your environment needs; the table below also names the variables it
leaves out. Make reads the file as Make syntax and docker compose as dotenv, so
keep it to plain `NAME=value` lines: no quotes, no `$`, and comments on their own
lines.

| Variables | What they set |
| --- | --- |
| `DATABASE_URL`, `CLICKHOUSE_*` | Database connections. `DATABASE_URL` has no default, so every database command needs it; `.env.example` shows the local value, commented out |
| `POSTGRES_PASSWORD` | The password of the local compose Postgres and of the deployed one; replace the default before exposing anything |
| `CHAT_PROVIDERS`, `GEMINI_*`, `OPENAI_*` | Ask's provider ladder, tried in order, falling back on a rate limit, connection error or timeout; each provider's key, model and base URL |
| `ASK_CHAT_ALLOWED_PROVIDERS` | A hard allowlist for Ask's model stage; unset, any provider in the ladder may answer |
| `ASK_FOLLOWUP_PROVIDERS` | The providers the follow-up may use (default `gemini,openai`); add one only after it passes `scripts/followup_eval.py` |
| `CORS_ORIGINS` | Allowed origins, needed only for a split deploy or the Vite dev server |
| `FORWARDED_HOPS` | How many proxies in front of the API append to `X-Forwarded-For`; `0` ignores the header |
| `CRON_SECRET` | The secret for the cron endpoint (below) |
| `COLLECTOR_INGEST_SECRET`, `COLLECTOR_INGEST_MAX_TIME` | The shared secret for the collector's pushes to the API, and the collector's push timeout in seconds |
| `OBJECT_STORE_*` | The R2 archive bucket and its credentials, for every command that reads or writes the archive, such as `make catch-up-from-r2` and `make sync-r2`. A read-only key is enough to fill a database |
| `ML_STORE_*` | The ML store bucket, read by the cron sweep and `make ingest-ml`. Unset, the app runs without forecasts and validator summaries, and the scorecard reads every month as not validated. Give it a read-only key |
| `COLLECTOR_DATA_DIR`, `AGENCY_IDS`, `ORACLE_*` | The collector VM and its per-agency data directory ([Install or update](ops-monitoring-deploy.md#install-or-update)), and the agencies `make fetch` and `make fetch-ingest` loop over there, as space-separated ids. With `AGENCY_IDS` unset they loop over every `agencies.csv` row with a feed URL |
| `AGENCY_ID` | One agency for `make ingest` and `make analyze`. Pass it on the command line: a value in `.env` scopes every run of those targets to that agency |
| `POLL_INTERVAL_SEC`, `POLLER_ARCHIVE_DIR`, `POLLER_PING_URL` | The standalone poller's interval and archive folder, and its heartbeat check |
| `BACKUP_*` | The standalone nightly backup: folder, copies kept, heartbeat check, and an optional upload with its own write key |
| `DELIVERY_*` | The Slack webhook, the mail server and the recipient lists for scheduled delivery |
| `HC_PING_URL_*`, `ALERT_PING_URL`, `CRON_ALERT_PING_URL` | Heartbeat checks for the VPS ML jobs and the Oracle collector, set on those hosts rather than in this `.env` |
| `SESSION_SIGNING_KEY`, `SESSION_COOKIE_NAME`, `SESSION_TTL_DAYS` | Sessions; the signing key's rules are below |
| `PUBLIC_BASE_URL`, `FRONTEND_BASE_URL`, `STANDALONE_PORT` | The public origin, which the OAuth redirect URIs hang off; the post-login redirect origin, only when signing in through the Vite dev server; the standalone stack's host port, set together with the port in `PUBLIC_BASE_URL` |
| `GOOGLE_CLIENT_*`, `GITHUB_CLIENT_*`, `ADMIN_EMAILS`, `DEFAULT_ADMIN_*` | Admin sign-in (below) |
| `OPS_STATUS_REPO` | The checkout the admin board's `github` collector reads (below) |
| `FEEDBACK_URL` | The sidebar's feedback link: an `https://` form or a `mailto:` address. Anything else hides the link |
| `VITE_API_BASE_URL`, `VITE_MAP_STYLE_URL` | Build-time frontend settings: an API on another origin, and a MapLibre style URL that replaces the built-in basemaps (GSI maps and OSM) |
| `LOG_LEVEL`, `PERF_SLOW_MS` | The log level (default `INFO`), and the duration above which a timed operation logs a slow-op warning (default 500 ms) |
| The kill switches' env vars | Their defaults; see [Feature kill switches](#feature-kill-switches) |

- With no key for any provider listed in `CHAT_PROVIDERS`, the API still starts
  and serves the deterministic notebook. LLM-backed features stay off, and
  `/api/config` reports `llm_enabled: false`.
- `CRON_SECRET` protects `POST /internal/cron/ingest`, which runs `ingest_live`,
  promotion and analyze for each agency. `updates_live` drops a day 3 days after
  capture, so where no standalone poller runs, an external scheduler must call it
  at least once a day after JST midnight, with the secret in `X-Cron-Secret`.
- `SESSION_SIGNING_KEY` is required by every sign-in method (OAuth or the local
  admin below). Startup refuses to boot with sign-in on while it is unset or the
  public dev default; generate one with `openssl rand -hex 32`. An anonymous-only
  deployment needs none.
- OAuth admin sign-in takes `GOOGLE_CLIENT_*` and `GITHUB_CLIENT_*`. Set all four
  client variables or none; startup refuses a partial set. Sign-in is for
  administrators only: `ADMIN_EMAILS` is the one way to make a new admin through
  SSO, and any other account is refused.
- `DEFAULT_ADMIN_USERNAME` and `DEFAULT_ADMIN_PASSWORD` seed a break-glass local
  admin, re-seeded on every boot, only when both are set. It needs
  `SESSION_SIGNING_KEY` too, with or without OAuth. Rotating it means editing
  `.env` and restarting, as with an OAuth client secret.
  - Never set `DEFAULT_ADMIN_USERNAME` to a live SSO user's email. Seeding refuses
    to promote an email that already belongs to a real OAuth-linked account, so a
    collision only logs an error and leaves that account untouched.
- `OPS_STATUS_REPO` is needed only when the checkout differs from the collector's
  built-in default path. Unset on a host where that path doesn't exist, the board's
  `github` tile reads `unknown` rather than a real status.
- A ping URL is a bearer secret: anyone holding it can post a false all-clear.
  Never commit a real one.

### Feature kill switches

Each key can be overridden from the admin control room's flags page;
`pipeline/flags.py` owns the resolution and caching rules. "Default" is the value
when neither an override nor the env var is set.

| Key | Env var | Default | Gates |
| --- | --- | --- | --- |
| `ask_router_enabled` | `ASK_ROUTER_ENABLED` | on | Ask's rules stage, which answers a matched question without a model |
| `ask_llm_enabled` | `ASK_LLM_ENABLED` | on | Ask's model stage and the follow-up; `/api/config`'s `llm_enabled` |
| `ask_followup_enabled` | `ASK_FOLLOWUP_ENABLED` | off | The follow-up, which answers from a prior result's data only (also needs `ask_llm_enabled` and an allowed provider) |
| `ask_history_enabled` | `ASK_HISTORY_ENABLED` | on | Ask's use of earlier turns of the conversation |
| `ask_intent_cache_enabled` | `ASK_INTENT_CACHE_ENABLED` | off | The intent cache (`ask_intent_cache`), where paraphrases share one row |
| `ask_query_log_enabled` | `ASK_QUERY_LOG_ENABLED` | on | Writing Ask questions to `ask_query_log` |
| `weather_ingest_enabled` | `WEATHER_INGEST_ENABLED` | off | The weather ingest and the rain panel on the Why screen |
| `openapi_docs_enabled` | `OPENAPI_DOCS_ENABLED` | off | `/docs`, `/redoc` and `/openapi.json` |
| `perf_debug_enabled` | `PERF_DEBUG_ENABLED` | off | `/api/debug/perf`, unauthenticated while on, so dev only |
| `ml_forecast` | `ML_FORECAST_ENABLED` | off | ML forecasts in the forecast heatmap and overview |
| `updates_prune_enabled` | `UPDATES_PRUNE_ENABLED` | off | `prune-updates` dropping raw ClickHouse `updates` past the horizon |
| `scheduled_delivery_enabled` | `SCHEDULED_DELIVERY_ENABLED` | off | Sending the daily digest and the monthly council report |

- With `weather_ingest_enabled` off, the rain panel is not mounted and
  `/weather_delay` is not requested.
- `.env.example` turns `openapi_docs_enabled` on for local dev. A deployment that
  sets nothing publishes no schema.
- `ml_forecast` lets `GET /api/{agency_id}/forecast/heatmap` and
  `/forecast/overview` fill a cell from the fresh forecasts in
  `agg_route_forecast_ml`, marked `source: "ml"`. Off, every cell is the
  historical baseline.
- The retention table in `docs/ops-monitoring-deploy.md` says what `prune-updates`
  drops and how to turn it on.
- With `scheduled_delivery_enabled` off, `gtfs_pipeline.py digest --to slack|email`
  and `deliver-council-report` send and record nothing. Delivery goes to the
  deployment's own Slack channel and address lists, since readers have no account
  to subscribe with; `docs/deploy-standalone.en.md` ("Deliver the digest and the
  monthly report") sets it up.

### Sign-in and anonymous mode

Every reader page works signed out, whether or not SSO is configured. So does
`POST /api/{agency_id}/delays/refresh`, under a per-caller rate limit (per address,
or per account when signed in) and a per-agency cooldown. Admin routes need an
admin session; the account routes (`/api/me/*`, saved conversations) need a
signed-in caller.

With every OAuth variable unset, SSO sign-in is off, and only the break-glass
account can sign in, when it and `SESSION_SIGNING_KEY` are set. With neither, the
app runs in anonymous-only mode. Do not commit `.env`, API keys, OAuth secrets,
database passwords, or private keys.

### Secret scanning

`make bootstrap` installs a mandatory gitleaks pre-commit hook
(`.pre-commit-config.yaml`) that scans each commit's staged content before the
commit is created; bootstrap fails if the hook can't be installed.

- Run `make hooks` again after a clean checkout, on a new machine, or in a VPS
  clone. Worktrees of one clone share one `.git/hooks` directory, so one run
  covers all of them.
- `make doctor` reports whether the hook is installed.
- `make verify-secrets` runs the same scanner over the full git history on demand.
  CI's `secrets-scan.yml` runs it again on every pull request and push to `main`,
  as a backstop for commits made without the hook.

## GeoSQL / Dekart

`make geosql-up` starts a local [Dekart](https://dekart.xyz/) instance for
exploratory spatial SQL. It is local-only and never wired into `check`, `test` or
`serve`. `tools/geosql/bootstrap.sh` prints the connection string to add, derived
from `DATABASE_URL` with a read-only session. It points at the dev Postgres/PostGIS
database, so the same read-only rule as any other dev-database access applies (see
`AGENTS.md`). `make geosql-down` stops it.
