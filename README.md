# Transit Delay App

English | [日本語](README.ja.md)

Transit Delay App turns the GTFS and GTFS-Realtime feeds that Japanese operators
publish into delay figures, maps, and a bilingual React dashboard.

It is for people interested in transit or data (researchers, students,
journalists, transit enthusiasts) who want to compare how reliably buses run
across feeds and regions, and to dig into where and when the delays happen. It
works from public feeds alone, with no operator's systems or cooperation. It is a
personal project and a portfolio piece, built to be genuinely usable.
[Audience and job](docs/features/audience.md) says who it serves, what each screen
answers and which features are frozen. The [methodology](docs/methodology.en.md)
([日本語](docs/methodology.md)) says how every figure is computed, what is never
computed, and how an error in a figure is reported and corrected.

![Planned departures per hour at every stop in Hiroshima, from the operators' published timetables](docs/images/readme/supply.webp)

| Pulse: the period at a glance | Routes: every route's punctuality |
| --- | --- |
| ![Pulse screen](docs/images/readme/pulse.webp) | ![Routes screen](docs/images/readme/routes.webp) |

Screenshots use the Hiroshima GTFS and GTFS-Realtime feeds published by
広島県バス協会 (CC0) and 地理院タイル (© 国土地理院). Operator and route
names are blurred.

## At a glance

**What it answers.** How reliably do the buses run, feed by feed and region by
region, and where and when are they late? Every figure carries its definition,
period, data source and the amount of data behind it. Results leave as
definition-stamped CSV, chart images, or a snapshot link that keeps the figures
reproducible for anyone who cites them.

**What it does.**

- Punctuality, delay and cancellations per route, stop, hour and day type,
  from realtime feeds collected around the clock.
- Planned supply from timetables: departures per hour at every stop, service
  gaps, and what each timetable revision changed.
- Agency-against-agency boards that rank only what coverage, sample size and
  comparable service can defend, and say why the rest are not ranked.
- Places and corridors: one stop, or a run of stops, read across every
  operator that serves it.
- Bunching from headways, and connection reliability at transfer hubs.
- Feed-quality monitoring, and a check of each feed's predicted times
  against the stop passages its vehicles' positions record.
- A live delay map, and a "play the day" replay of how delay moved across a
  whole service day.
- A notebook of ready-made analyses run from cards, kept as investigations
  with their exports and per-stop evidence. Free-text questions go to fixed
  rules first; an optional LLM, behind kill switches and an admin's approval,
  takes the rest and follow-up questions on a card's result.
- Japanese and English throughout, and an admin control room for agencies,
  users, feature flags and pipeline runs.

Route report cards, the council report with its Excel and PowerPoint files,
pilot evaluations, ridership import and delay forecasting are
[frozen](docs/features/audience.md#frozen-features): kept in the code, no new work.

**How it is built.**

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

- A small always-on collector, an Oracle Cloud VM, polls every feed, sends the
  polls to the app and files each day's archive in Cloudflare R2.
- Raw realtime observations, hundreds of millions of rows, live in
  ClickHouse. The daily `analyze` step turns them into per-day aggregates, so
  default reports read those rather than scanning the raw history.
- Each observation is judged against the timetable in force on its service
  day, kept in a schedule archive, so loading a new timetable does not
  re-judge past days against it.
- Postgres holds the aggregates, the static GTFS (PostGIS) and application
  data. FastAPI serves the API and the built SPA from one origin.

[Architecture](docs/architecture.md) follows the data path in detail.

**Stack.** Python, FastAPI, asyncpg, ClickHouse, Postgres with PostGIS and
pgvector, Cloudflare R2 · React 19 with the React Compiler, TanStack Query,
React Router, MapLibre GL, i18next · Docker, GitHub Actions.

**Engineering practices.** Hundreds of backend and frontend test files. CI runs
the backend suite in parallel shards against real Postgres and ClickHouse, and
gates frontend coverage, i18n key parity, entry-chunk size and React Compiler
coverage. Feature kill switches, an audit log of every admin action, a record of
every pipeline run, and secret scanning on every pull request and the full history.

## Try it locally

You need Python 3.11+ (CI and the production image run the same minor version;
see `Dockerfile`), [Poetry](https://python-poetry.org/) 2.5+ (`requires-poetry` in
`pyproject.toml`; `poetry self update` upgrades an older install) and Docker
Desktop. An LLM provider API key is optional (Gemini by default; see
`CHAT_PROVIDERS`): without one the notebook's cards still work, and the LLM
steps stay off.

```bash
cp .env.example .env
# Optionally set GEMINI_API_KEY in .env for LLM-backed Ask. Other settings have local defaults.
make bootstrap
make doctor
make serve
```

Open <http://localhost:8000>. `make bootstrap` installs dependencies, starts
the databases, applies migrations, seeds agencies, and bakes the frontend into
`api/static/`. It is safe to run again.

## Load data

The bootstrap database is empty. History comes from the collector's archives in
R2 and needs that bucket's four `OBJECT_STORE_*` variables in `.env`. Live data
comes straight from each agency's public feed:

```bash
make catch-up-from-r2 SEED_DAYS=3 APPLY=1 ANALYZE=1   # history: the archive's last 3 days
poetry run python gtfs_pipeline.py refresh-static     # live: each agency's timetable first,
poetry run python gtfs_pipeline.py ingest_live        # then a sample of its feed into updates_live
```

[Operations ▸ Load data](docs/operations.md#load-data) covers later catch-ups,
what each command does and refuses, adding an agency, and repairing stored rows.

## Deploy

Production runs from the `standalone` Compose profile on one host, the same path
anyone else deploys with. That path needs no Oracle collector, R2, VPS or LLM key:
one machine with Docker runs the whole app for your own feeds. Every start applies
the migrations and the ClickHouse schema, so a deploy needs no manual schema step:

```bash
GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app poller
```

[Standalone deployment](docs/deploy-standalone.en.md)
([日本語](docs/deploy-standalone.md)) is the one page for it: clone and `.env`,
adding an agency with `add_agency` and reading its verdicts, signing in as
administrator, backups, upgrades and their cadence, starting from an R2 archive,
and what is not automated. [`feeds/`](feeds/README.en.md) is the catalogue of
known feeds. [Railway](docs/deploy-railway.md) is the fallback when a public URL
is needed and no host is available.

## Develop

```bash
make check                  # fmt-check, lint, typecheck, then test on a throwaway database pair
scripts/run_integration_tests.sh tests/query/test_tool_queries.py -v
scripts/run_full_ci.sh      # CI's backend job, on its own Postgres/ClickHouse pair
```

For frontend work with hot reload, run `make frontend-dev` (Vite on `:5173`,
proxying API requests) beside `make serve`. To sign in through Vite, set
`FRONTEND_BASE_URL=http://localhost:5173` in `.env`: OAuth callbacks still reach
`:8000` (`PUBLIC_BASE_URL`), and the post-login redirect then returns to `:5173`.

[`AGENTS.md`](AGENTS.md) holds the full check list, frontend included, and the
rules every contributor and coding agent follows: which databases a test may
touch, how a change reaches `main`, and what CI must pass before a merge.

## Documentation

Every doc below is written in both English and Japanese, and the line at the top of
each page switches between the two. Agent instructions such as `AGENTS.md` are in
English only.

| To find out | Read |
| --- | --- |
| Who it is for, what each screen answers, which features are frozen | [Audience and job](docs/features/audience.md) |
| How every figure is computed, and what is never computed | [Methodology](docs/methodology.en.md) ([日本語](docs/methodology.md)) |
| How data flows, how timetables are matched, how the notebook and API work | [Architecture](docs/architecture.md) |
| Loading data, the make targets, configuration and kill switches | [Operations](docs/operations.md) |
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
