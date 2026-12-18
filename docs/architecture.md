# Architecture

English | [日本語](architecture.ja.md)

How a realtime observation travels from an operator's feed to a figure on a screen,
and which store holds it on the way. The [README](../README.md#how-it-works) has the
short version. The [methodology](methodology.en.md) defines every figure, and
[operations](operations.md) covers loading data and configuring a deployment.

In short: an always-on collector polls every feed, forwards each poll to the app and
files a daily archive in Cloudflare R2. Raw observations land in ClickHouse. A daily
`analyze` turns them into aggregates in Postgres, and FastAPI serves those and the built
React app from one origin. The [design decisions](#design-decisions) below say why each
part is built the way it is, and what it costs.

## Data path

```text
GTFS-RT feeds
    |
    v
Oracle collector ---------- daily archives ---------> Cloudflare R2
    |                                                     |
    | polls, via the API                                  | archive ingest
    v                                                     v
ClickHouse updates_live ---- promote closed days ---> ClickHouse updates
    |                                                     |
    | live and today                                      | analyze
    v                                                     v
FastAPI + React SPA <--------- aggregates ----------- Postgres agg_*
```

- Reports read the precomputed `agg_*` tables. A filter no aggregate can apply, such as
  a time band, scans `updates` in ClickHouse instead.
- One FastAPI process serves the API and the built SPA from one origin.

## Design decisions

### Raw observations in ClickHouse, figures in Postgres

ClickHouse holds the raw readings (`updates`, `updates_live`) and the timetable archive.
Postgres holds what a request reads: the aggregates, the static GTFS in PostGIS, and the
app's own data, such as accounts, sessions, saved investigations, flags and the audit log.

- **Why.** The raw table only grows, to hundreds of millions of rows, and an aggregate
  reads a few columns of it at a time. A columnar store partitioned by month and ordered
  by agency and capture time suits that. A request wants small indexed reads, spatial
  queries and transactions, which Postgres does well.
- **One store per request.** Some aggregates are computed inside ClickHouse, where the
  rows are, and copied into the Postgres table of the same name
  (`COPIED_TABLES` in `pipeline/ch_aggregates.py`). The API reads Postgres either way.
- **Cost.** There are two stores to run. ClickHouse has no migration chain: its schema
  is a set of `CREATE … IF NOT EXISTS` statements (`db/clickhouse/schema.sql`) that
  `make ch-bootstrap` or a deploy's schema step applies. A new ClickHouse table must be
  applied before the next run that needs it.

### Incremental analyze, with a full rebuild when a definition changes

`analyze` rebuilds only what changed (`pipeline/analyze.py`).

- **A ledger, not a time window.** `agg_feed_health` records how many rows each service
  date held when it was built. The next run compares those counts with ClickHouse's and
  rebuilds exactly the dates that moved. It asks what changed rather than when, because a
  backlog ingest after a collector outage writes dates weeks old, which any "last N
  days" window would miss.
- **A fingerprint per table.** `agg_table_state` keeps each table's fingerprint: its
  logic version, the plausibility clamp, the agency's ingest strategy and, for a table
  built from the loaded timetable, that timetable's content. When any of those changes,
  the table and the tables built from it rebuild in full on the next run. No one has to
  remember to rebuild after a release.
- **One transaction.** A run commits all of its tables at once. Re-running is
  idempotent, and a crash rolls back to the previous snapshot.
- **Cost.** The ledger compares counts, so a date whose rows were replaced one for one
  reads as unchanged. Only a deliberate `analyze --full` (`make analyze-all FULL=1`)
  recovers it. `make check-aggs` only reads, and compares each agency's newest day with
  its source.

### Each day judged by its own timetable

Agencies replace their timetables. A past day judged against today's timetable would
match the wrong trips, scheduled times and headways. So each reading is joined to the
timetable in force on its service day (`pipeline/timetable_in_force.py`): the newest
loaded timetable whose feed dates, or else calendar, cover that day.

- **An archive of every timetable.** Every timetable an agency loads is kept in
  ClickHouse under its content hash: stop times, schedule and calendar
  (`static_stop_times_archive`, `static_schedule_archive`, `static_calendar_archive`).
  `static_version_map` records which content each version name carried, and
  `static_version_spans` the days each name covers. Postgres mirrors the map in
  `static_version_contents`, so the definition stamp names a timetable's content without
  reading ClickHouse.
- **Archiving.** `analyze` archives the loaded timetable when its content or span is
  missing, and `load_static` records the incoming timetable's span. When a calendar-only
  refetch arrives under the same version name, `static_calendar_archive` keeps the first
  calendar.
- **Refiled rows.** Where the timetable in force on a date differs from the one its rows
  were ingested against, `analyze` writes that date's rows, filed under the right one,
  to `updates_filed` (`pipeline/refiled.py`). Its reads and the live scans take them from
  there while `updates_filed_dates` shows the filing unchanged.
- **Planned trips are saved, not recomputed.** `planned_trips_daily` saves each day's
  planned trips while the timetable that plans it is loaded (`pipeline/planned_trips.py`).
  `load_static` saves the outgoing timetable's days before the new one replaces it, so
  reloading a timetable drops no past day from the service-delivered rate. Nothing
  reconstructs the days before the first save. Each `analyze` also saves every past day
  the loaded timetable covers that has no saved count yet; the day in progress follows
  the latest timetable loaded that day.
- **Cost.** The archive keeps only what was loaded after it began. A day no recorded
  timetable covers keeps the timetable its rows were ingested against. A figure that
  needs a day's own calendar, such as headway quality, leaves out a day the archive
  lacks it for, and counts it. The backfill scripts and the schema steps each table
  needs are under [Operations ▸ Load data](operations.md#load-data).

### One reading per stop event, after the clamp

A stop event, one trip at one stop on one service day, is seen by many polls. Counting
every poll would weight a trip by how often it was polled. So each stop event keeps only
its latest plausible reading: the feed's last word on it. Before that, a reading more than
120 minutes early or late is dropped (`MAX_PLAUSIBLE_DELAY_SEC` in `pipeline/db.py`).
Such readings come from a frozen or stale feed, and left in they could become a stop
event's last word.

- **Where.** The dedup is an `argMax` over capture time in the aggregate SQL
  (`pipeline/agg_sql.py`).
- **Cost.** The latest reading is still the feed's prediction, not an observed
  departure. The methodology's
  [value basis](methodology.en.md#value-basis-and-validation-status) says so on every
  figure, and its [Processing](methodology.en.md#processing) section states each rule.

### Notebook and the LLM

The notebook runs ready-made analyses from cards. A card names its tool and arguments,
so it goes straight to the deterministic SQL tools (`pipeline.query.tools.dispatch`) and
no model is involved. A signed-in reader's card goes through
`POST /api/{agency_id}/conversations/{cid}/messages`, which saves it in the
investigation. A signed-out reader's goes through `POST /api/{agency_id}/ask/card`, which
stores nothing.

Free text goes to `POST /api/{agency_id}/ask`, in two stages:

1. **Rules first.** Fixed rules (`match_rules` in `pipeline/query/router.py`) answer
   what they recognise, with no model.
2. **Then the LLM, for what is left.** The model's job is to pick one of the same tools
   and its arguments, or to decline (`chat_with_tools` in `pipeline/query/chat.py`). The
   figures come from the tool, not the model.

A follow-up on a saved card (`POST /api/{agency_id}/conversations/{cid}/followup`) asks
an LLM about that card's result alone and never runs a tool again. Every number in its
answer must trace back to that result, or the answer is replaced
(`pipeline/query/hallucination_guard.py`).

- **Why.** A figure the app states has to be reproducible. Deterministic tools give the
  same answer every time, so the model only routes.
- **Gates.** Both LLM steps run only when:
  - the kill switches allow it (`ask_llm_enabled`, and `ask_followup_enabled` for the
    follow-up);
  - a provider key is set (`/api/config` reports a key and `ask_llm_enabled` together as
    `llm_enabled`);
  - the caller is signed in to an account an admin approved for it.

[The notebook guide](features/ask-tab.md) has the request paths and the file-level
detail.

### Flags, audit and run records

One person runs the app, so it records what it did and can switch a feature off without
a deploy.

- **Flags.** `pipeline/flags.py` is the one read path for every kill switch. A
  `feature_flags` row set from the admin control room overrides the environment default.
  Reads are cached in each process for 30 s, and a missing table or database falls back
  to the environment default. [Operations](operations.md#feature-kill-switches) lists
  the flags.
- **Audit.** `api/admin_audit.py` records every admin change in `admin_audit`, with
  before and after values. The entry commits with the change, and a failure to write it
  never turns a completed change into an error.
- **Run records.** `pipeline/runs.py` records every pipeline job in `pipeline_runs`,
  including a run skipped because another held its lock. Each row commits on its own,
  so a failed job still leaves its row, and a bookkeeping failure never breaks the job.

## Live and history

- Oracle is the production collector. It pushes polls to the API, which keeps them in
  `updates_live`, and it uploads daily archives to R2.
- A daily cron poke promotes each closed JST day into `updates` (history) and rebuilds
  the aggregates; in a standalone deployment the poller does this. An archive ingest that
  reads a day's complete archive later replaces that promoted copy, which holds only the
  pushed polls.
- Without collector streaming, `ingest_live` takes one live sample per poke.
- An agency's GTFS-RT Service Alerts (its optional `alerts_url`) go to Postgres
  `service_alerts`: every 5 minutes from the standalone poller, once per cron poke, or
  by hand with `gtfs_pipeline.py ingest_alerts`
  ([annotations.md](features/annotations.md#service-alerts)).

[Operations ▸ Load data](operations.md#load-data) says which command fills each table,
and what to do about a day that is still held from the live copy.

## API

The main endpoints are:

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | Liveness check |
| `GET /health/ready` | Readiness check: 200 when both databases answer, else 503 naming the one that does not |
| `GET /api/agencies` | List agencies |
| `GET /api/{agency_id}/delays/live` | Latest realtime delays |
| `GET /api/{agency_id}/reports/{type}` | Report data or CSV; the council report also as `format=xlsx` or `pptx`, the route table as `format=xlsx` ([guide](features/office-exports.md), frozen) |
| `GET /api/{agency_id}/delays/heatmap` | Delay heatmap data (API only; the SPA does not call it) |
| `POST /api/{agency_id}/conversations/{cid}/messages` | Notebook card for a signed-in reader, saved in the investigation; deterministic tools |
| `POST /api/{agency_id}/ask/card` | Notebook card for a signed-out reader; nothing stored |
| `POST /api/{agency_id}/ask` | Free-text question: fixed rules, then the LLM for an approved account |
| `GET /api/auth/{provider}/login` | Start Google or GitHub OAuth |
| `/api/admin/board`, `/api/admin/runs` | Admin control room: fleet health board + run timeline |
| `/api/admin/agencies*` | Admin agency list, per-agency health, and diagnostics drawer |
| `/api/admin/users*` | Admin user management, sessions |
| `/api/admin/audit` | Merged admin-action + login audit log |
| `/api/admin/ops` | Read-only ops health snapshot (migrations, aggregate freshness) |
| `/api/admin/flags` | Feature-flag registry: resolved values + DB overrides |
| `/api/admin/snapshots*`, `GET /api/snapshots/{id}`, `GET /api/snapshots/{id}/today`, `GET /api/snapshots/{id}/export` | Frozen snapshots: admins create, list and delete; anyone with the link reads one, today's figures for its query, and a council report's Excel and PowerPoint files (frozen) ([guide](features/snapshots.md)) |
| `GET /api/places`, `GET /api/places/of-stop`, `GET /api/places/{place_id}` | Places: one stop across every operator serving it, by name or from an operator's stop ([guide](features/places.md)) |
| `GET /api/corridors`, `GET /api/corridors/{id}`, `/api/admin/corridors*` | Corridors: an admin-defined run of places read across every operator running along it ([guide](features/corridors.md)) |
| `GET /api/experiments`, `GET /api/experiments/{id}`, `/api/admin/experiments*` | Pilot evaluations: an admin-defined pilot's treated and control routes read before, during and after it ([guide](features/experiments.md), frozen) |
| `/api/admin/ridership*` | Ridership data: admin-uploaded aggregate boardings per stop and time band, with each route's coverage; counts below 10 are never stored ([guide](features/ridership.md), frozen) |
| `GET /api/{agency_id}/annotations`, `/api/admin/annotations*` | Annotations on the trend charts: holidays, timetable versions, heavy rain, feed gaps and live-sampled days read from their sources, plus admins' notes ([guide](features/annotations.md)) |
| `/api/admin/ask/*` | Ask query log and funnel |
| `/api/admin/architecture/*` | Serves `docs/features/*.md` to the in-product architecture page |

Most data endpoints accept `from`, `to`, `dow`, `time_band`, `service` and `routes`
filters. FastAPI serves the API documentation at `/docs` while `OPENAPI_DOCS_ENABLED` is
on ([feature kill switches](operations.md#feature-kill-switches)).

Example:

```bash
# A signed-out call gets the rules-stage answer. An LLM-grounded answer needs
# the session cookie of a signed-in account that an admin approved for it.
curl -X POST http://localhost:8000/api/1/ask \
  -H 'Content-Type: application/json' \
  -H 'Origin: http://localhost:8000' \
  -H 'Cookie: sid=<your session cookie>' \
  -d '{"question":"系統5の遅延は？"}'
```

## Where the code lives

| Path | What it does |
| --- | --- |
| `gtfs_pipeline.py` | The command-line entry point for every pipeline job |
| `pipeline/ingest.py` | Parses GTFS-Realtime polls into rows |
| `pipeline/static_loader.py`, `pipeline/static_archive.py` | Loads a static GTFS timetable, and archives each one by content hash |
| `pipeline/analyze.py` | Plans and runs each aggregate rebuild |
| `pipeline/ch_aggregates.py` | The aggregates computed in ClickHouse and copied to Postgres |
| `pipeline/agg_sql.py` | Aggregate SQL, including the dedup and the clamp |
| `pipeline/timetable_in_force.py`, `pipeline/refiled.py` | The timetable in force per service day, and refiled rows |
| `pipeline/query/` | The notebook's rules, tools and LLM stage |
| `pipeline/flags.py`, `pipeline/runs.py`, `api/admin_audit.py` | Kill switches, run records and the admin audit trail |
| `db/clickhouse/schema.sql`, `db/migrations/` | The ClickHouse schema and the Postgres migrations |
| `api/main.py` | The FastAPI application |
| `frontend/src/` | The React application |
| `oracle_cloud/` | The optional collector: archive fetch, R2 sync, health checks |
| `deploy/` | The standalone crontab and the ML replica's stack |
| `tests/fixtures/synthetic_gtfs.py` | The synthetic feed the end-to-end test checks against hand-computed results |
