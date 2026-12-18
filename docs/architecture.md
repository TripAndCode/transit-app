# Architecture

English | [日本語](architecture.ja.md)

How a reading travels from a feed to a figure on screen, and why each part is built
that way. The [README](../README.md#how-it-works) has the short version, the
[methodology](methodology.en.md) defines each figure,
[how delay analysis works](delay-analysis.md) maps each of its rules to the code, and
[operations](operations.md) covers loading data and configuration.

## Data path

```text
GTFS-RT feeds
    |                       \
    v                        v
poller                   Oracle collector (optional)
    |                        |
    v                        v
ClickHouse updates_live  Cloudflare R2
    |                        |
    | day closes: promote    | archive ingest
    v                        v
ClickHouse updates <---------+
    |
    | analyze
    v
Postgres agg_*  ----->  FastAPI + React SPA
```

- **Live.** The poller writes each poll to `updates_live`, which today's screens read.
  Where the collector runs, it pushes its polls through the API instead.
- **History.** When a service day closes in Japan time, promotion copies it into
  `updates` and `analyze` rebuilds the aggregates. A promoted day holds only the polls
  that arrived live, so ingesting that day's full archive from R2 later replaces it.
- **Reads.** Reports read the precomputed `agg_*` tables. A filter no aggregate can
  apply, such as a time band, scans `updates` instead. One FastAPI process serves the
  API and the built SPA.
- **Service alerts** from an agency's optional `alerts_url` go to Postgres
  `service_alerts` ([annotations](features/annotations.md#service-alerts)).

[Operations ▸ Load data](operations.md#load-data) says which command fills each table.

## Design decisions

### Raw observations in ClickHouse, figures in Postgres

ClickHouse holds the raw readings and the timetable archive. Postgres holds what a
request reads: the aggregates, the timetables in PostGIS, and the app's own data, such
as accounts, saved investigations, flags and the audit log.

- **Why.** The raw table only grows, to hundreds of millions of rows, and an aggregate
  reads a few of its columns at a time, which suits a columnar store. A request wants
  small indexed reads, spatial queries and transactions, which suit Postgres. Some
  aggregates are computed in ClickHouse and copied over (`pipeline/ch_aggregates.py`),
  so the API reads one store.
- **Cost.** Two stores to run. ClickHouse has no migration chain: its schema is a set
  of `CREATE … IF NOT EXISTS` statements (`db/clickhouse/schema.sql`), applied before
  the run that needs a new table.

### Incremental analyze, with a full rebuild when a definition changes

- **A ledger, not a time window.** `agg_feed_health` records how many rows each service
  date held when it was built, and the next run rebuilds the dates whose counts moved.
  A backlog ingest after an outage writes dates weeks old, which a "last N days" window
  would miss.
- **A fingerprint per table.** `agg_table_state` keeps each table's logic version, the
  clamp, the agency's ingest strategy and, where it applies, the timetable's content.
  When any of them changes, that table and the tables built from it rebuild in full, so
  no one has to remember to rebuild after a release.
- **One transaction.** A run commits all its tables at once, so a crash leaves the
  previous snapshot and a rerun is safe.
- **Cost.** A date whose rows were replaced one for one looks unchanged. Only
  `make analyze-all FULL=1` rebuilds it.

### Each day judged by its own timetable

Agencies replace their timetables, and a past day judged against today's would match
the wrong trips. So each reading joins the timetable in force on its service day
(`pipeline/timetable_in_force.py`).

- **An archive of every timetable.** Each timetable an agency loads is kept in
  ClickHouse under its content hash, with the days it covers.
- **Refiled rows.** When a date's timetable in force differs from the one its rows were
  ingested against, `analyze` refiles those rows under the right one
  (`pipeline/refiled.py`).
- **Planned trips are saved.** Each day's planned trips are saved while its timetable
  is loaded (`pipeline/planned_trips.py`), so loading a new timetable drops no past day
  from the service-delivered rate.
- **Cost.** The archive holds only timetables loaded after it began, and planned trips
  from before the first save can't be rebuilt. A day no recorded timetable covers keeps
  the one its rows were ingested against. A figure that needs a day's own calendar, such
  as headway quality, leaves out a day whose calendar isn't archived, and counts it.
  [Operations ▸ Timetable archive upkeep](operations.md#timetable-archive-upkeep) keeps
  the archive complete.

### One reading per stop event, after the clamp

A stop event, one trip at one stop on one service day, is seen by many polls, and
counting each poll would weight a trip by how often it was polled. So each stop event
keeps only its latest reading (an `argMax` over capture time in `pipeline/agg_sql.py`).
Before that, a reading more than 120 minutes early or late is dropped as a frozen or
stale feed (`MAX_PLAUSIBLE_DELAY_SEC`).

- **Cost.** The latest reading is still the feed's prediction, not an observed
  departure. Every figure says so ([value basis](methodology.en.md#value-basis-and-validation-status)),
  and the methodology's [Processing](methodology.en.md#processing) states each rule.

### The LLM picks a tool, never a number

A notebook card names a tool and its arguments, so it runs the deterministic SQL tools
with no model. Free text goes to fixed rules first (`pipeline/query/router.py`). Only
what they can't answer reaches an LLM, whose job is to pick one of the same tools or
decline (`pipeline/query/chat.py`). A follow-up on a saved card asks the LLM about that
result alone, and an answer citing a number the result lacks is replaced
(`pipeline/query/hallucination_guard.py`).

- **Why.** A figure the app states must be reproducible, and a tool gives the same
  answer every time.
- **Gates.** The LLM runs only when its kill switch allows it, a provider key is set,
  and an admin has approved the signed-in caller. [The notebook guide](features/ask-tab.md)
  has the request paths.

### Flags, audit and run records

One person runs the app, so it records what it did and can switch a feature off
without a deploy.

- **Flags.** `pipeline/flags.py` is the one read path for every kill switch. An admin
  override beats the environment default, and reads are cached for 30 s.
  [Operations](operations.md#feature-kill-switches) lists the flags.
- **Records.** Every admin change lands in `admin_audit` with its before and after
  values, and every pipeline job in `pipeline_runs`. A bookkeeping failure never breaks
  the change or the job.

### A native decoder, with Python as the reference

Archive ingest decodes every poll of a day, so decoding is its hot loop, while the
timetable it joins to is read once per trip and cached. `native/` holds a Rust
decoder for the TripUpdates the `static_join` strategy reads. The deploy image
builds it in; locally, with rustup installed,
`poetry run pip install ./native/transit_native` adds it.

- **Python stays the reference.** The Rust decoder is strict: any input the Python
  reader would read leniently or raise on returns nothing, and that poll is decoded in
  Python instead. So both always give the same rows, and a checkout without Rust still
  ingests.
- **Checked against Python.** CI compares the two on random well-formed feeds, which
  must all take the fast path, and on damaged copies of them. The ingest log names the
  decoder in use, and CI fails an image that lacks it.

## API

FastAPI documents every endpoint at `/docs` while `OPENAPI_DOCS_ENABLED` is on. The
ones to start with:

| Endpoint | Purpose |
| --- | --- |
| `GET /health/ready` | 200 when both databases answer, else 503 naming the one that does not |
| `GET /api/agencies` | The agencies |
| `GET /api/{agency_id}/delays/live` | The latest realtime delays |
| `GET /api/{agency_id}/reports/{type}` | A report's data, or its CSV |
| `POST /api/{agency_id}/ask` | A free-text question: rules, then the LLM for an approved account |

Most data endpoints take `from`, `to`, `dow`, `time_band`, `service` and `routes`
filters. The admin endpoints sit under `/api/admin/`
([admin control room](features/admin-control-room.md)), and each feature guide lists
its own.

## Where the code lives

| Path | What it does |
| --- | --- |
| `gtfs_pipeline.py` | The command-line entry point for every pipeline job |
| `pipeline/ingest.py` | Parses GTFS-Realtime polls into rows |
| `native/` | The Rust TripUpdates decoder, with a Python binding |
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
