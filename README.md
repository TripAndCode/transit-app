# Transit Delay App

English | [日本語](README.ja.md)

Transit Delay App measures how punctually Japan's buses run, using the GTFS and
GTFS-Realtime feeds that operators publish. A collector polls the feeds around the clock.
A pipeline turns hundreds of millions of observations into daily aggregates. A dashboard
in Japanese and English then shows where and when buses run late, with the definition
and sample size behind every number.

One developer designed, built and runs the whole stack: the collector, the data
pipeline, the API, the frontend and the deployment. It is a personal project, built to
be genuinely usable by anyone curious about transit or data.

![Planned departures per hour at every stop in Hiroshima, from the operators' published timetables](docs/images/readme/supply.webp)

| Pulse: the period at a glance | Routes: every route's punctuality |
| --- | --- |
| ![Pulse screen](docs/images/readme/pulse.webp) | ![Routes screen](docs/images/readme/routes.webp) |

The screenshots use the Hiroshima GTFS and GTFS-Realtime feeds published by
広島県バス協会 (CC0) and 地理院タイル (© 国土地理院). Operator and route names are
blurred.

## What it does

- Punctuality, delay and cancellations by route, stop, hour and day type.
- Planned service from the timetables: departures per hour at every stop, gaps in
  service, and what each timetable revision changed.
- Agency comparisons, with a ranking only where the comparison is fair.
- Places and corridors: one stop, or a run of stops, across every operator that serves it.
- Bunching, and how reliable connections are at transfer hubs.
- Feed-quality checks, including each feed's predicted times against what its vehicles'
  positions record.
- A live delay map, and a replay of how delay moved through a service day.
- A notebook of ready-made analyses, with optional LLM answers to free-text questions.

Results export as CSV with their definitions, as chart images, or as a snapshot link
that lets anyone who cites a figure reproduce it. [Audience and job](docs/features/audience.md)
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

An always-on collector on an Oracle Cloud VM polls every feed. It forwards each poll to
the app and files a daily archive in Cloudflare R2. Raw observations land in ClickHouse.
A daily `analyze` step turns them into aggregates in Postgres. FastAPI serves those, and
the built React app, from one origin. [Architecture](docs/architecture.md) follows the
data path in detail.

**Stack:** Python, FastAPI, asyncpg, ClickHouse, Postgres with PostGIS and pgvector,
Cloudflare R2 · React 19 with the React Compiler, TanStack Query, React Router,
MapLibre GL, i18next · Docker, GitHub Actions.

## Engineering highlights

- **Two stores, each for what it does well.** Hundreds of millions of raw rows live in
  ClickHouse. Postgres holds the daily aggregates, the timetables in PostGIS and the
  app's own data. Reports read the aggregates, and only narrow filters scan raw rows.
- **An incremental pipeline.** A ledger of per-day row counts decides which days
  `analyze` rebuilds, and a table whose definition changes rebuilds in full on the next
  run. A read-only check compares each agency's newest day of aggregates with its source.
- **Numbers that state their basis.** Each observation is judged against the timetable
  in force on its service day. Each stop event keeps only its latest poll, and
  implausible delays, such as a frozen feed's, are excluded. Every figure ships with its
  definition, period and sample size. The [methodology](docs/methodology.en.md) documents each rule,
  including what is never computed.
- **The LLM goes last.** Notebook cards run fixed SQL tools. Free-text questions go to
  deterministic rules first. Only what those can't answer reaches a model, behind kill
  switches and an admin's approval.
- **Operable by one person.** Feature flags with a database override, an audit log of
  every admin action, a record of every pipeline run, and an admin control room to see
  them all. Production runs on a single host with one Compose profile.
- **Tested against real databases.** CI runs the backend suite in parallel shards
  against real Postgres and ClickHouse. One test drives a synthetic feed end to end and
  checks hand-computed results. CI also gates frontend coverage, translation-key parity,
  entry-chunk size and React Compiler coverage, and scans the whole history for secrets.
- **Built with coding agents, under enforced rules.** [`AGENTS.md`](AGENTS.md) holds the
  rules. In Claude Code sessions, hooks refuse writes to the dev databases and pushes to
  `main`. The workflow requires an independent review pass and green CI before any pull
  request merges.

## Try it locally

You need Python 3.11+, [Poetry](https://python-poetry.org/) 2.5+ (`poetry self update`
upgrades an older one) and Docker Desktop. An LLM API key is optional. Gemini is the
default; see `CHAT_PROVIDERS`. Without a key, everything but the LLM steps works.

```bash
cp .env.example .env
# In .env, uncomment DATABASE_URL, which points at the local Postgres.
# Optionally set GEMINI_API_KEY there for LLM-backed Ask.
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
