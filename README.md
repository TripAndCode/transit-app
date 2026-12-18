# Transit Delay App

English | [日本語](README.ja.md)

[![CI](https://github.com/TripAndCode/transit-app/actions/workflows/ci.yml/badge.svg)](https://github.com/TripAndCode/transit-app/actions/workflows/ci.yml)

How punctual are Japan's buses? Operators publish their timetables and their vehicles'
live predictions as open data, in the GTFS and GTFS-Realtime formats. This app polls
those feeds around the clock. It judges every stop against the timetable in force that
day, then shows in Japanese and English where and when buses run late. Every figure
states its definition, period and sample size.

One person designed, built and runs all of it: the collector, the pipeline, the API,
the frontend and the deployment.

![Planned departures per hour at every stop in Hiroshima](docs/images/readme/supply.webp)

| Pulse: the period at a glance | Routes: every route's punctuality |
| --- | --- |
| ![Pulse screen](docs/images/readme/pulse.webp) | ![Routes screen](docs/images/readme/routes.webp) |

Data: Hiroshima's feeds from the Hiroshima Bus Association (広島県バス協会, CC0). Map:
GSI tiles (地理院タイル, © Geospatial Information Authority of Japan). Operator and
route names are blurred.

## What it answers

- Which routes, stops and hours run late, and is that getting better or worse?
- How do operators compare? A ranking appears only when their data can be compared.
- What does the timetable promise: departures per hour, gaps in service, and what each
  revision changed?
- How far can each feed's data be trusted?

There is also a live delay map, bunching and transfer checks, and a notebook of
ready-made analyses. Results export as CSV with their definitions, or as a link that
reproduces the figure.

## How it works

```mermaid
flowchart LR
  feeds["GTFS / GTFS-RT feeds"] --> poller["poller"]
  poller --> live[("ClickHouse<br/>today's polls")]
  live -- "day closes" --> updates[("ClickHouse<br/>raw history")]
  r2[("R2 archive<br/>(optional)")] -- "ingest" --> updates
  updates --> analyze["daily analyze"]
  analyze --> agg[("Postgres + PostGIS<br/>daily aggregates")]
  agg --> api["FastAPI"]
  api --> spa["React SPA"]
```

The app runs on one host with Docker Compose and polls the feeds itself. Raw
observations go to ClickHouse. When a day closes, `analyze` matches each one to its
timetable and writes daily aggregates to Postgres, which FastAPI serves with the React
app. An optional always-on collector on Oracle Cloud archives every feed to Cloudflare
R2. [Architecture](docs/architecture.md) follows the data path.

**Stack:** Python, FastAPI, asyncpg, ClickHouse, Postgres with PostGIS, Cloudflare R2 ·
React 19 with the React Compiler, TanStack Query, MapLibre GL, i18next · Docker,
GitHub Actions.

## Design decisions

- **Two stores.** Hundreds of millions of raw rows sit in ClickHouse. Postgres holds
  the daily aggregates, the timetables and the app's own data. Screens read the
  aggregates; only narrow filters scan raw rows.
- **Incremental analyze.** A ledger of row counts per day picks the days to rebuild. A
  table whose definition changes rebuilds in full.
- **Honest figures.** Each day is judged by its own timetable, each stop event counts
  once, and implausible delays are excluded. The [methodology](docs/methodology.en.md)
  defines every figure.
- **The LLM picks a tool, never a number.** Notebook cards run fixed SQL. Free text
  goes to rules first; a model only chooses among the same tools, behind kill
  switches.

[Architecture ▸ Design decisions](docs/architecture.md#design-decisions) gives the
reason and the cost of each.

## How it is checked

CI runs the backend tests against real Postgres and ClickHouse, including a synthetic
feed checked end to end against hand-computed results. It also gates frontend
coverage, translation parity and bundle size, and scans the history for secrets.

The project is built with coding agents under the rules in [`AGENTS.md`](AGENTS.md).
Hooks refuse writes to the dev databases and pushes to `main`, and every pull request
needs an independent review and green CI.

## Run it locally

You need Python 3.11+, [Poetry](https://python-poetry.org/) 2.5+, Node.js 22+ and
Docker. An LLM API key is optional; without one, only the LLM step is off.

```bash
cp .env.example .env   # then uncomment DATABASE_URL in .env
make bootstrap         # dependencies, databases, migrations, agencies, the built frontend
make serve             # open http://localhost:8000
```

The app starts with no data. In another terminal, these two commands load each
agency's timetable and one poll of its live feed, which today's screens show:

```bash
poetry run python gtfs_pipeline.py refresh-static
poetry run python gtfs_pipeline.py ingest_live
```

History and the reports need more data. [Operations](docs/operations.md) covers
loading it, and the development checks.

To run it for your own feeds, one machine with Docker is enough: see
[Standalone deployment](docs/deploy-standalone.en.md). [`feeds/`](feeds/README.en.md)
lists feeds known to work.

## Documentation

| To find out | Read |
| --- | --- |
| Who it is for, what each screen answers, which features are frozen | [Audience](docs/features/audience.md) |
| How each figure is computed, and what is never computed | [Methodology](docs/methodology.en.md) |
| Which code implements each of those rules | [How delay analysis works](docs/delay-analysis.md) |
| How data flows and why it is built this way | [Architecture](docs/architecture.md) |
| Loading data, commands, configuration | [Operations](docs/operations.md) |
| Running it on your own host | [Standalone deployment](docs/deploy-standalone.en.md) |
| Each feature in depth | [Feature guides](docs/features/) |
| Where the code lives | [Architecture](docs/architecture.md#where-the-code-lives) |
