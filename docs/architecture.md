# Architecture

English | [日本語](architecture.ja.md)

How a realtime observation travels from an operator's feed to a figure on a screen,
and which store holds it on the way. The [README](../README.md#how-it-is-built) has the
short version. The [methodology](methodology.en.md) defines every figure, and
[operations](operations.md) covers loading data and configuring a deployment.

## Data path

```text
GTFS-RT feeds
    |
    v
Oracle collector -- daily archives --> Cloudflare R2 (history)
    |
    | pushed polls
    v
ClickHouse updates_live (today) --cron: promote closed JST days--> updates (history)
    |                                                                  |
    |                                                    analyze --> Postgres agg_*
    v                                                                  |
FastAPI + React SPA  <-------------------------------------------------+
```

- The API normally reads precomputed `agg_*` tables; narrow time-band queries
  may read ClickHouse directly.
- Postgres holds the aggregates, the static GTFS (PostGIS) and application
  data. FastAPI serves the API and the built SPA from one origin.

Useful entry points:

- `gtfs_pipeline.py`: command-line pipeline entry point.
- `pipeline/ingest.py`: GTFS-Realtime parsing.
- `pipeline/static_loader.py`: static GTFS loading.
- `pipeline/analyze.py`: aggregate rebuilding.
- `api/main.py`: FastAPI application.
- `frontend/src/`: React application.

## Live and history

- Oracle is the production collector. It pushes polls to the API, which keeps
  them in `updates_live`, and it uploads daily archives to R2.
- A daily cron poke promotes each closed JST day into `updates` (history) and
  rebuilds aggregates; in a standalone deployment the poller does this. An
  archive ingest that reads a day's complete archive later replaces that
  promoted copy, which holds only the pushed polls.
- Without collector streaming, `ingest_live` takes one live sample per poke.
- An agency's GTFS-RT Service Alerts (its optional `alerts_url`) go to Postgres
  `service_alerts`: every 5 minutes from the standalone poller, once per cron
  poke, or by hand with `gtfs_pipeline.py ingest_alerts`
  ([annotations.md](features/annotations.md#service-alerts)).

[Operations ▸ Load data](operations.md#load-data) says which command fills each
table, and what to do about a day that is still held from the live copy.

## Aggregates and timetables in force

`analyze` computes the tables in `pipeline/ch_aggregates.py`'s `COPIED_TABLES` in
ClickHouse, stores them there and copies them into Postgres; the whole-history
ones are finalized from ClickHouse-only tables of delay counts and of the
stop-route pairs each date observed.

Each row is read as joined to the timetable in force on its service date
(`pipeline/timetable_in_force.py`): the newest loaded timetable whose feed dates,
or else calendar, cover that day.

- A row ingested against another timetable, or against none, takes the in-force
  timetable's scheduled time and day type from the archive below, and its route
  only where the feed named none.
- A day no recorded timetable covers keeps the timetable its rows were ingested
  against: its version name's archived one, or the loaded one when the name maps
  to none.
- Those that join the static schedule join the same timetable's stops.

`analyze` builds the rest in Postgres; of those, dwell and running time take each
stop visit's scheduled times from the same archive, through the ClickHouse scan
that pairs its arrival with its departure. A ClickHouse that predates one of those
tables needs its schema applied (`make ch-bootstrap`; a deploy's schema step
applies it) before the next `analyze`.

## Timetable archive

Every timetable an agency loads is kept in ClickHouse under its content hash: its
stop times in `static_stop_times_archive` and its schedule as ingest stamps it in
`static_schedule_archive`. `static_version_map` records which content each version
name carried, and `static_version_spans` the days each name covers. `load_static`
records the incoming timetable's span and archives the outgoing timetable before
it replaces it, and `analyze` archives the loaded one when its content or span is
missing.

- `scripts/backfill_timetable_archive.py` fills the archive for names loaded
  before it kept them, from the kept zips; with `--headways` it records again,
  from the same zips, the headways of archived timetables not kept at the
  current `agg_route_headway` version, whether kept at an older one or never
  kept.
- `static_calendar_archive` keeps each timetable's calendar under its version
  name and content (a calendar-only refetch under the same name keeps the first
  calendar), and `--calendars` keeps it, from the same zips, for timetables
  archived before it was.
- A ClickHouse that predates these tables needs its schema applied
  (`make ch-bootstrap`; a deploy's schema step applies it) before the next
  `load_static` or `analyze`.

Postgres mirrors the map in `static_version_contents`, each name at its latest
content, written right after each map row, so the definition stamp names each
timetable's content without reading ClickHouse. `scripts/fill_version_contents.py`
copies the mappings written before the mirror existed; a Postgres without the
mirror needs `make migrate` before the next `load_static` or `analyze`.

## Refiled history

Where the version in force on a date has other content than the one its rows were
ingested against, `analyze` writes that date's rows filed under it to
`updates_filed` (`pipeline/refiled.py`), and its own reads and the live scans take
them from there instead of joining the archive, for as long as
`updates_filed_dates` shows the date's filing unchanged. A refiled date outside
analyze's rebuild scope has no valid write until
`scripts/write_refiled_history.py --apply` writes it, so it is run again after the
filing rules (`pipeline.refiled.RULES`) change.

## Planned trips

Each day's planned trips are saved into `planned_trips_daily` while the timetable
that plans the day is loaded: every `analyze` run saves each day before today the
loaded timetable covers that has no saved count yet, and `load_static` first saves
the outgoing timetable's days before the incoming one starts, today and later days
included. The day in progress follows the latest timetable loaded that day until
it is over. The service-delivered rate reads a saved day before the loaded
timetable, so reloading a timetable does not drop past days from it. Nothing reconstructs the
days before the first save.

A day saved before its stop events were saved beside its trips keeps them unknown
until `scripts/fill_planned_stop_events.py` computes them from the archived
timetable in force that day, only where that timetable's calendar is archived and
its planned trips equal the day's saved count.

## Notebook and the LLM

The notebook runs ready-made analyses from cards. A card names its
tool and arguments, so it goes straight to the deterministic SQL tools
(`pipeline.query.tools.dispatch`) and no model is involved: a signed-in reader's
card through `POST /api/{agency_id}/conversations/{cid}/messages`, which saves it
in the investigation, and a signed-out reader's through
`POST /api/{agency_id}/ask/card`, which stores nothing.

Free text goes to `POST /api/{agency_id}/ask`. Fixed rules answer first; only what
they cannot answer reaches an LLM, which works through the same deterministic
tools. A follow-up on a saved card
(`POST /api/{agency_id}/conversations/{cid}/followup`) asks an LLM about that
card's result alone and never runs a tool again. Both LLM steps run only when:

- the kill switches allow it (`ask_llm_enabled`, and `ask_followup_enabled` for the
  follow-up);
- a provider key is set (`/api/config` reports a key and `ask_llm_enabled`
  together as `llm_enabled`);
- the caller is signed in to an account an admin approved for it.

[The notebook guide](features/ask-tab.md) has the request paths and the file-level
detail.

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

Most data endpoints accept `from`, `to`, `dow`, `time_band`, `service`, and
`routes` filters. API documentation is available from FastAPI at `/docs` while the
server is running and `OPENAPI_DOCS_ENABLED` is on
([feature kill switches](operations.md#feature-kill-switches)).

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
