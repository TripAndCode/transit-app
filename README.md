# Transit Delay App

English | [日本語](README.ja.md)

Transit Delay App measures how punctually Japan's buses run. It reads the GTFS and
GTFS-Realtime feeds that operators publish, and turns them into delay figures, maps and
a dashboard in Japanese and English.

It is for people curious about transit or data, such as researchers, students,
journalists and enthusiasts, who want to compare feeds and regions and find where and
when buses run late. It needs only the public feeds, nothing from the operators. It is a
personal project, built to be genuinely usable.

![Planned departures per hour at every stop in Hiroshima, from the operators' published timetables](docs/images/readme/supply.webp)

| Pulse: the period at a glance | Routes: every route's punctuality |
| --- | --- |
| ![Pulse screen](docs/images/readme/pulse.webp) | ![Routes screen](docs/images/readme/routes.webp) |

The screenshots use the Hiroshima GTFS and GTFS-Realtime feeds published by
広島県バス協会 (CC0) and 地理院タイル (© 国土地理院). Operator and route names are
blurred.

## What it does

- Punctuality, delay and cancellations by route, stop, hour and day type, from feeds
  collected around the clock.
- Planned service from the timetables: departures per hour at every stop, gaps in
  service, and what each timetable revision changed.
- Agency comparisons. A ranking appears only where coverage, data volume and comparable
  service make it fair, and the board says why the rest are unranked.
- Places and corridors: one stop, or a run of stops, across every operator that serves it.
- Bunching, and how reliable connections are at transfer hubs.
- Feed-quality checks, including each feed's predicted times against the stop passages
  its vehicles' positions record.
- A live delay map, and a replay of how delay moved through a whole service day.
- A notebook of ready-made analyses run from cards. Free-text questions go to fixed
  rules first. An optional LLM, behind kill switches and an admin's approval, answers
  the rest.
- An admin control room for agencies, users, feature flags and pipeline runs.

Every figure carries its definition, period, source and how much data it rests on.
Results export as CSV with that definition, as chart images, or as a snapshot link that
lets anyone who cites a figure reproduce it. The [methodology](docs/methodology.en.md)
([日本語](docs/methodology.md)) explains how each figure is computed, what is never
computed, and how errors are corrected. [Audience and job](docs/features/audience.md)
says who the app serves and what each screen answers.

Route report cards, the council report with its Excel and PowerPoint files, pilot
evaluations, ridership import and delay forecasting are
[frozen](docs/features/audience.md#frozen-features). They stay in the code, with no new
work.

## How it is built

```mermaid
flowchart LR
  feeds["GTFS / GTFS-RT feeds"] --> collector["Oracle collector"]
  collector -- "daily archives" --> r2[("Cloudflare R2")]
  collector -- "polls, via the API" --> live[("ClickHouse<br/>updates_live")]
  live -- "closed days" --> updates[("ClickHouse<br/>updates")]
  r2 -- "archive ingest" --> updates
  updates --> analyze["analyze"]
  analyze --> agg[("Postgres + PostGIS<br/>agg_* tables")]
  agg --> api["FastAPI"]
  updates -. "narrow filters" .-> api
  api --> spa["React SPA<br/>(ja / en)"]
```

- An always-on collector on an Oracle Cloud VM polls every feed. It forwards each poll
  to the app and files a daily archive in Cloudflare R2.
- The raw observations, hundreds of millions of rows, live in ClickHouse. A daily
  `analyze` step turns them into per-day aggregates, so reports read those instead of
  scanning the raw history.
- Each observation is judged against the timetable in force on its service day. Loading
  a new timetable never re-judges past days.
- Postgres holds the aggregates, the static GTFS (PostGIS) and the app's own data.
  FastAPI serves the API and the built React app from one origin.

[Architecture](docs/architecture.md) follows the data path in detail.

**Stack:** Python, FastAPI, asyncpg, ClickHouse, Postgres with PostGIS and pgvector,
Cloudflare R2 · React 19 with the React Compiler, TanStack Query, React Router,
MapLibre GL, i18next · Docker, GitHub Actions.

**Quality gates:** CI runs the backend tests in parallel against real Postgres and
ClickHouse. It also gates frontend coverage, translation-key parity, entry-chunk size
and React Compiler coverage. Every feature can be switched off, every admin action is
audited, every pipeline run is recorded, and secret scanning covers the full history.

## Try it locally

You need Python 3.11+, [Poetry](https://python-poetry.org/) 2.5+ (`poetry self update`
upgrades an older one) and Docker Desktop. An LLM API key is optional. Gemini is the
default; see `CHAT_PROVIDERS`. Without a key, everything but the LLM steps works.

```bash
cp .env.example .env
# Optionally set GEMINI_API_KEY in .env for LLM-backed Ask. Other settings have local defaults.
make bootstrap
make doctor
make serve
```

Open <http://localhost:8000>. `make bootstrap` installs dependencies, starts the
databases, applies migrations, seeds agencies and builds the frontend into
`api/static/`. Running it again is safe.

## Load data

A fresh database is empty. History comes from the collector's archives in R2, and
needs that bucket's four `OBJECT_STORE_*` variables in `.env`. Live data comes straight
from each agency's public feed:

```bash
make catch-up-from-r2 SEED_DAYS=3 APPLY=1 ANALYZE=1   # history: the archive's last 3 days
poetry run python gtfs_pipeline.py refresh-static     # live: each agency's timetable first,
poetry run python gtfs_pipeline.py ingest_live        # then a sample of its feed into updates_live
```

[Operations ▸ Load data](docs/operations.md#load-data) covers later catch-ups, what
each command does and refuses, adding an agency, and repairing stored rows.

## Deploy

Production runs on one host with the `standalone` Compose profile, the same way anyone
else would deploy it. It needs no Oracle collector, R2, VPS or LLM key: one machine
with Docker runs the whole app for your own feeds. Each start applies the migrations
and the ClickHouse schema, so there is no manual schema step.

```bash
GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app poller
```

[Standalone deployment](docs/deploy-standalone.en.md)
([日本語](docs/deploy-standalone.md)) covers the rest on one page: adding an agency,
signing in as admin, backups, upgrades, and starting from an R2 archive.
[`feeds/`](feeds/README.en.md) lists the feeds known to work.
[Railway](docs/deploy-railway.md) is a fallback when you need a public URL and have no
host.

## Develop

```bash
make check                  # fmt-check, lint, typecheck, then test on a throwaway database pair
scripts/run_integration_tests.sh tests/query/test_tool_queries.py -v
scripts/run_full_ci.sh      # CI's backend job, on its own Postgres/ClickHouse pair
```

For frontend work with hot reload, run `make frontend-dev` (Vite on `:5173`, proxying
API requests) beside `make serve`. To sign in through Vite, set
`FRONTEND_BASE_URL=http://localhost:5173` in `.env`. OAuth callbacks still reach
`:8000` (`PUBLIC_BASE_URL`), and the redirect after sign-in returns to `:5173`.

[`AGENTS.md`](AGENTS.md) has the full list of checks and the rules every contributor
and coding agent follows: which databases a test may touch, how a change reaches
`main`, and what CI must pass before a merge.

## Documentation

Every doc below exists in English and Japanese; the line at the top of each page
switches between them. Agent instructions such as `AGENTS.md` are English only.

| To find out | Read |
| --- | --- |
| Who it is for, what each screen answers, which features are frozen | [Audience and job](docs/features/audience.md) |
| How each figure is computed, and what is never computed | [Methodology](docs/methodology.en.md) ([日本語](docs/methodology.md)) |
| How data flows, how timetables are matched, how the notebook and API work | [Architecture](docs/architecture.md) |
| Loading data, make targets, configuration and kill switches | [Operations](docs/operations.md) |
| Running it on your own host | [Standalone deployment](docs/deploy-standalone.en.md) ([日本語](docs/deploy-standalone.md)) |
| Each feature in depth | [Feature guides](docs/features/) |
| Which public feeds are known to work | [Feed directory](feeds/README.en.md) |

## Repository map

```text
api/                    FastAPI app, auth, routers, middleware
pipeline/               ingest, static loading, aggregation, reports, Ask
db/                     Postgres/PostGIS and ClickHouse schemas
deploy/                 standalone delivery crontab and the VPS ML replica's compose stack
frontend/               React SPA and translations
oracle_cloud/           Oracle VM collector agent (v3): archive fetch, R2 sync, health checks, alerting
scripts/                operational tools and review helpers
tests/                  pytest suites (api, pipeline, query, db, frontend, unit) and fixtures
tools/                  optional local dev tools (GeoSQL/Dekart)
docs/                   methodology, architecture, operations, deployment
docs/features/          feature-specific behavior guides
.claude/                Claude Code workflows and shared skill instructions
.agents/                Codex skills, including links to shared skill instructions
.codex/                 local Codex hook configuration
AGENTS.md               shared coding-agent rules (CLAUDE.md imports them)
```
