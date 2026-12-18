# Operations

English | [日本語](operations.ja.md)

Loading data, the commands, and configuration. The
[README](../README.md#run-it-locally) gets a local copy running and the
[standalone guide](deploy-standalone.en.md) runs one host. The collector, its
alerts and data retention are in
[Operating the collector and data retention](ops-monitoring-deploy.md).

## Load data

```bash
make catch-up-from-r2 APPLY=1 ANALYZE=1               # history: closed days from the R2 archive
make catch-up-from-r2 SEED_DAYS=3 APPLY=1 ANALYZE=1   # the same, for an empty database: its last 3 days
poetry run python gtfs_pipeline.py refresh-static     # live: each agency's timetable first,
poetry run python gtfs_pipeline.py ingest_live        # then a sample of its feed into updates_live
```

### History

History comes from the collector's daily archives in R2 (`OBJECT_STORE_*`). For
each agency, the catch-up ingests the archived days after its newest row in
`updates`, loads R2's newer timetables between them, then builds the aggregates.

- Without `APPLY=1` it prints the plan and changes nothing.
- An empty database needs `SEED_DAYS` on its first run.
- `AGENCY="1 9"` narrows it. An agency the plan marks `REFUSED` stops the whole
  apply: leave it out, or deal with its refusal first.

`make check-aggs` then confirms the aggregates reach the newest day.

### Live and promoted days

Live data goes to `updates_live` (the collector's pushes in production,
`ingest_live` locally) and serves today's screens. Once a day closes, promotion
copies it into `updates` and the next analyze aggregates it.

A promoted copy holds only the polls the collector pushed. An archive ingest
of the day's complete archive replaces it; `make check-aggs` lists the days
still held from the live copy, and the catch-up never reaches back to one. To
replace it:

1. For a `static_join` agency whose timetable changed since that day, load the
   timetable in force on it first.
2. Ingest a folder holding both of that day's tarballs:
   `make ingest FOLDER=<dir> AGENCY_ID=<id>`.
3. Run `make analyze-all`.

### Add an agency

```bash
poetry run python gtfs_pipeline.py add_agency \
  --feed-url "https://example.test/trip_updates.pb" --static-url "https://example.test/gtfs.zip"
```

- Name and timezone come from the zip's `agency.txt`; pass `--name` if it lists
  several agencies or none.
- It polls the feed for `--probe-seconds` (default 120), adds the agency only
  when at least 80% of the StopTimeUpdates join `stop_times.txt` on
  `(trip_id, stop_sequence)`, then loads the timetable.
- A refusal prints the reason and adds nothing; `--dry-run` only reports. A feed
  that sends nothing is refused until in service (`--accept-empty` overrides).
- If the timetable fails to load, the agency stays and the command exits 1;
  ingest refuses it until `refresh-static --agency-id <id>` succeeds.
- Without `--static-url`, its feed is read as `aomori_regex`.
- To add several at once, write a CSV with the columns of `agencies.csv` and
  run `make seed-agencies CSV=<file>` (idempotent; with no `CSV` it loads
  `agencies.csv`), then `refresh-static --agency-id <id>` for each.

The standalone guide's [Add an agency](deploy-standalone.en.md#3-add-an-agency)
explains the verdicts.

### Repair stored rows

These rewrite rows `updates` already holds. Run one only when stored rows are
known to be wrong, then
`make analyze-all FULL=1 && make check-aggs`.

- `scripts/repair_archive_rows.py` brings archive-ingested rows to what archive
  ingest assigns today (`captured_at`, and timetable fields for `static_join`
  agencies; load their current timetables first). It prints the databases it
  targets. Without `--apply` it only reports. `--apply` swaps in a verified copy
  and keeps the original rows in `updates_repair` until you drop it; `--resume`
  finishes an interrupted run.
- `gtfs_pipeline.py restamp_archive` restamps them; it needs `--apply` to write.

### Timetable archive upkeep

ClickHouse keeps every timetable an agency loads, so each day is judged by its
own ([Architecture](architecture.md#each-day-judged-by-its-own-timetable)). A
database that predates an archive table needs `make ch-bootstrap` and
`make migrate` before the next `load_static` or `analyze`. The backfills in
`scripts/` (`backfill_timetable_archive.py`, `fill_version_contents.py`,
`write_refiled_history.py`, `fill_planned_stop_events.py`) write only with
`--apply`.

## Commands

Make reads `.env` itself, and it outranks the shell environment. To aim a target
at another database, pass the variable after the target:
`make analyze-all DATABASE_URL=…`.

### Set up and run

| Command | Purpose |
| --- | --- |
| `make bootstrap` | First run, safe to repeat: dependencies, `.env`, databases, agencies, the SPA, the gitleaks hook. Loads no data. `make doctor` checks the result |
| `make serve` | Run the API with reload on `PORT` (default 8000), serving the baked SPA. `LOCAL_RT_POLL=1` also runs `ingest_live` every 30 seconds |
| `make db`, `make db-down` | Start Postgres/PostGIS and ClickHouse and apply migrations and schema; stop them, keeping volumes |
| `make ch-bootstrap`, `make migrate` | Apply the ClickHouse schema; apply pending Postgres migrations |
| `make migrate-down CONFIRM=1` | Roll back the newest migration (`TARGET=<version>`: back to, not including, it) |

For frontend work, run `make frontend-dev` (Vite on `:5173`) beside
`make serve`, and set `FRONTEND_BASE_URL=http://localhost:5173` to sign in
through it. [`AGENTS.md`](../AGENTS.md) lists CI's checks.

### Load and analyze

| Command | Purpose |
| --- | --- |
| `make load_static STATIC_PATH=./raw_archives_static` | Load static GTFS |
| `make ingest FOLDER=./raw_archives` | Load realtime archives |
| `make analyze`, `make analyze-all` | Rebuild changed dates for one agency or all (`FULL=1`: every date) |
| `make catch-up-from-r2` | Plan catching every agency up from R2 ([History](#history); `ALLOW_GAPS=1` passes a day R2 lacks) |
| `make check-aggs` | Detect stale aggregates and days still held from the live copy |
| `make fetch`, `make fetch-ingest` | Copy from the collector the archives not yet in R2 (needs SSH) and each current static zip; the second then runs the full local pipeline (`SINCE=YYYYMMDD`). Neither rebuilds history; use R2 |
| `make sync-r2` | Mirror local archives to R2 when the collector's upload failed |
| `make ingest-ml`, `make ingest-weather` | Pull ML forecasts (`ML_STORE_*`); ingest daily weather |
| `make reprobe-rt-coverage` | Re-probe agencies whose RT field-coverage verdict is missing, refuted or about to lapse; run daily in the late morning, since it probes only in service hours |

### Reports and retention

`make digest` writes the daily delay digest (`TO="slack email"` sends it).
`make deliver-council-report` emails the monthly council summary; it is a frozen
feature. `make prune-query-log`, `prune-pipeline-runs`, `prune-admin-audit` and
`prune-personal-data` delete old rows; the API runs three of them daily.

### Pipeline subcommands

Run as `poetry run python gtfs_pipeline.py <command>`; `--help` lists options.

| Command | Purpose |
| --- | --- |
| `migrate up`, `migrate down` | `--allow-destructive-up <version>` (or `MIGRATE_ALLOW_DESTRUCTIVE_UP=V1,V2`) lets a pending up migration that loses data below a retention floor run; `--force-destructive` does the same for down (`db/migrations/README.md`) |
| `refresh-static` | Load each agency's timetable when its source has a newer one (`--agency-id`, `--force`) |
| `poll` | The standalone poller (`--interval`, else `POLL_INTERVAL_SEC`, else 60 s; `--archive-dir`, else `POLLER_ARCHIVE_DIR`) |
| `prune-updates` | Drop old ClickHouse `updates` months; see [retention](ops-monitoring-deploy.md#the-retention-floor-and-the-updates-prune) |

`docker compose down -v` deletes local database data; it is
destructive and not part of a normal reset.

## Configuration

`.env.example` comments every variable. Copy it to `.env` and set only what you
need. Make reads the file as Make syntax and docker compose as dotenv, so keep
plain `NAME=value` lines: no quotes, no `$`, comments on their own lines. The
rules `.env.example` can't carry:

- `DATABASE_URL` has no default. Replace the default `POSTGRES_PASSWORD` before
  exposing anything.
- `OBJECT_STORE_*` serves every command that touches the R2 archive; a read-only
  key fills a database. With `ML_STORE_*` unset, the app runs without forecasts.
- With no key for any `CHAT_PROVIDERS` provider, the API still serves the
  deterministic notebook and `/api/config` reports `llm_enabled: false`. Add to
  `ASK_FOLLOWUP_PROVIDERS` only after `scripts/followup_eval.py` passes.
- Pass `AGENCY_ID` on the command line; in `.env` it scopes every
  `make ingest` and `make analyze`.
- `CRON_SECRET` protects `POST /internal/cron/ingest` (live ingest, promotion
  and analyze). `updates_live` drops a day after 3 days, so where no standalone
  poller runs, call it at least daily after JST midnight, with the secret in
  `X-Cron-Secret`.
- `SESSION_SIGNING_KEY` is required by every sign-in method; startup refuses to
  boot with sign-in on while it is unset or the dev default. Generate one with
  `openssl rand -hex 32`. An anonymous-only deployment needs none.
- OAuth sign-in takes all four `GOOGLE_CLIENT_*` and `GITHUB_CLIENT_*` variables
  or none, and is for administrators only: `ADMIN_EMAILS` is the one way to make
  an admin through SSO.
- `DEFAULT_ADMIN_USERNAME` and `DEFAULT_ADMIN_PASSWORD` seed a break-glass local
  admin on every boot, only when both are set, and need `SESSION_SIGNING_KEY`.
  Never use a live SSO user's email: seeding then logs an error and leaves that
  account untouched.
- `OPS_STATUS_REPO` points the admin board's `github` tile at a checkout;
  unset where the default path is missing, the tile reads `unknown`.
- A ping URL (`HC_PING_URL_*`, `ALERT_PING_URL`, `CRON_ALERT_PING_URL`, set on
  the VPS and collector hosts) is a bearer secret: anyone holding it can post a
  false all-clear. Never commit one.

### Feature kill switches

The admin flags page overrides each key (`pipeline/flags.py` owns the
resolution). "Default" applies when neither an override nor the env var is set.

| Key | Env var | Default | Gates |
| --- | --- | --- | --- |
| `ask_router_enabled` | `ASK_ROUTER_ENABLED` | on | Ask's rules stage |
| `ask_llm_enabled` | `ASK_LLM_ENABLED` | on | Ask's model stage and follow-up; `llm_enabled` |
| `ask_followup_enabled` | `ASK_FOLLOWUP_ENABLED` | off | The follow-up (also needs `ask_llm_enabled`) |
| `ask_history_enabled` | `ASK_HISTORY_ENABLED` | on | Ask's use of earlier turns |
| `ask_intent_cache_enabled` | `ASK_INTENT_CACHE_ENABLED` | off | The intent cache |
| `ask_query_log_enabled` | `ASK_QUERY_LOG_ENABLED` | on | Writing questions to `ask_query_log` |
| `weather_ingest_enabled` | `WEATHER_INGEST_ENABLED` | off | The weather ingest and the rain panel |
| `openapi_docs_enabled` | `OPENAPI_DOCS_ENABLED` | off | `/docs`, `/redoc`, `/openapi.json` (on in `.env.example`) |
| `perf_debug_enabled` | `PERF_DEBUG_ENABLED` | off | `/api/debug/perf`, unauthenticated while on: dev only |
| `ml_forecast` | `ML_FORECAST_ENABLED` | off | ML forecasts in the forecast heatmap and overview; off, cells use the historical baseline |
| `updates_prune_enabled` | `UPDATES_PRUNE_ENABLED` | off | `prune-updates` dropping old `updates` |
| `scheduled_delivery_enabled` | `SCHEDULED_DELIVERY_ENABLED` | off | The daily digest and monthly council report |

With `scheduled_delivery_enabled` off, `digest --to slack|email` and
`deliver-council-report` send and record nothing. The
[standalone guide](deploy-standalone.en.md) ("Deliver the digest and the monthly
report") sets delivery up.

### Sign-in and anonymous mode

Every reader page works signed out. Admin routes need an admin session. With
every OAuth variable unset, only the break-glass account can sign in; with it
unset too, the app is anonymous-only.

### Secret scanning

`make bootstrap` installs a mandatory gitleaks pre-commit hook and fails if it
can't. Run `make hooks` again after a clean checkout, on a new machine, or in a
VPS clone; `make doctor` reports whether it is installed. `make verify-secrets`
scans the full history, and CI's `secrets-scan.yml` is the backstop.

## GeoSQL / Dekart

`make geosql-up` starts a local [Dekart](https://dekart.xyz/) for exploratory
spatial SQL; `make geosql-down` stops it. It connects to the dev database, so
the read-only rule in `AGENTS.md` applies.
