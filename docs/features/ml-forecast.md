# ML workbench (VPS)

English | [日本語](ml-forecast.ja.md)

**Frozen.** Delay forecasting stays in the code, but nothing new is built for it. [Audience and job](audience.md#frozen-features) says why.

This page covers the VPS replica and the delay-forecast jobs that run on it. Read it before you
operate the replica, change a job under `deploy/vps/`, or touch how a published forecast reaches
the app.

## The replica

The VPS holds a replica of the collected history, rebuilt from R2.

- It is neither the dev stores nor production. Writes there are expected, and losing it costs only a re-sync.
- R2 holds the only complete history, back to the horizons in the
  [retention table](../ops-monitoring-deploy.md#data-retention). The replica is the one queryable copy of all of it.
- `deploy/vps/compose.yml` runs it as the `transit-ml` project, with services `ml-pg` and `ml-ch` on loopback
  ports 15432 and 18123. The names differ from `db` and `clickhouse` on purpose, so the dev-database guard
  does not mistake them for the dev stores.
- The first sync replays every archive in R2, which takes hours. After that, each nightly run adds only the
  archives that have become final.
- The sync runs `ingest` and `load_static` only. Nothing here reads `agg_*`, so it never runs `analyze_all`.

## What runs

Each job is a systemd unit in `deploy/vps/systemd/`. Every timer is `Persistent=true`, so a run missed
during downtime catches up on boot.

| Timer (Asia/Tokyo) | Job | Output |
|---|---|---|
| daily 09:40 | `scripts/rt_validate_sample.py` | per agency, the GTFS-RT validator's findings for the previous day, in the `transit-ml` bucket ([GTFS-RT validator sample](#gtfs-rt-validator-sample)) |
| daily 10:30 | `ml.cli sync` | final R2 archives replayed into the replica in timeline order |
| Sundays 04:00 | `backtest` → `train-eval` → `report` → `train` → `publish-eval` | the backtest, the HTML report, a new model if it clears the bar, and the week's evaluation summary in R2 |
| after the Sunday chain | `ml.cli live-score --publish` | the [live scorecard](#live-scorecard), started by the chain's `OnSuccess=` and `OnFailure=` |
| daily 11:00 | `ml.cli predict` | the next week's forecast, uploaded to R2 as the latest publish |

- **Chain order.** `train` runs after `report`, so a failed model publish never suppresses the report.
  `publish-eval` runs last, so a failed summary upload never stops an adopted model. `train` exits 0
  on a rejected week, so the summary still goes out.
- **Monitoring.** `deploy/vps/run-with-ping.sh` reports each job to healthchecks.io through its own
  `HC_PING_URL_<NAME>`. A job whose URL is unset runs unreported.

## Setup

1. Copy `deploy/vps/env.example` to `/etc/transit-ml/env` (root, mode 600) and fill it in. It needs two separate R2 tokens:
   - a read-only token scoped to `transit-archives` (`OBJECT_STORE_*`), which `sync` reads;
   - a read-write token scoped to `transit-ml` (`ML_STORE_*`), which `train`, `predict`, `publish-eval`,
     `live-score` and the validator sample publish with.

   Each publishing job swaps in the write pair only inside its own short-lived process, after its last
   read from `transit-archives`. `sync` never holds it.
2. Run `bash deploy/vps/bootstrap.sh` as root from `/root/transit-app`. It is safe to re-run. It starts the
   stack, installs the `main` and `ml` Poetry groups into `.venv`, applies the schema, seeds the agencies,
   pulls the validator image and enables the timers.

## Operating it

View the weekly report through an SSH tunnel, then open http://localhost:8000:

```
ssh -L 8000:127.0.0.1:8000 root@<vps> 'cd /var/lib/transit-ml/reports/latest && python3 -m http.server 8000 --bind 127.0.0.1'
```

The sync's done-set, `/var/lib/transit-ml/sync-state.json`, lists the archives fully in the replica.
Most traps come from it.

- **A failed sync** leaves that agency's later days for the next run.
- **A realtime archive** stays out of the done-set until the JST day after its UTC day has ended, so
  only final archives count as done.
- **A skipped file.** Sync runs ingest with `--strict`, so a skipped file fails the action and the next run
  retries it. A file that can never ingest, such as a corrupt member, keeps failing. Read its log line,
  then add the archive's key to the done-set by hand to move that agency past it.
- **Realtime before the first timetable.** `ingest` refuses an agency with no timetable loaded and exits 78.
  A `static_join` agency whose realtime days in R2 start before its first static archive therefore stops
  at its first realtime action on every run, and its timetable never loads. Add those early realtime keys
  to the done-set by hand. Those days stay out of the replica, since no timetable covers them.
- **A static archive that cannot load**, such as an error page saved as a zip, stops that agency's
  timeline on every run. Once you have read the failure, skip that timetable with one manual sync. Run it as root
  from `/root/transit-app`, with the unit's environment and the same `--state` and `--work` paths as
  `transit-ml-sync.service`, while the timer's own sync is not active, since each run rewrites the whole done-set:

  ```
  set -a; . /etc/transit-ml/env; set +a; /root/transit-app/.venv/bin/python -m ml.cli sync --state /var/lib/transit-ml/sync-state.json --work /var/lib/transit-ml/work --skip-static <key>
  ```

  The archive is marked done without being fetched, and the agency's later days replay under the
  previous timetable. Nothing is skipped without the flag, so the choice is always an operator's.
- **Replay from scratch.** Stop the timers, take the stack down, remove its volumes by name, delete the
  done-set, and run the bootstrap again. The shared dev-database hook blocks `down --volumes` for every
  compose project, which is why the volumes go by name:

  ```
  docker compose -f deploy/vps/compose.yml --env-file /etc/transit-ml/env down
  docker volume rm transit-ml_ml_pg transit-ml_ml_ch
  ```

## How the data grows

- The replica keeps every day it syncs, and nothing expires it. ClickHouse compresses `updates` to a few
  bytes per row.
- Postgres grows with each timetable version the collector archived.
- Nothing else builds up. Downloads are deleted after each sync action, ClickHouse's own logs expire or
  are turned off in `deploy/vps/clickhouse/config.d/`, and each report replaces the last.

## Trimming it

R2 keeps years of history, so old history can leave the replica whenever the disk needs room.
`updates` is partitioned by the UTC month of `captured_at`, so dropping a month is a metadata
operation, not a rewrite. Run it through `clickhouse-client` in the `ml-ch` service:

```
ALTER TABLE updates DROP PARTITION 202603
```

The done-set still lists those archives, so the nightly sync leaves them out. Bringing a month back
means a replay from scratch, because a replay has to load each timetable version before the days it governs.

## GTFS-RT validator sample

Once a day, `transit-ml-validate` runs MobilityData's GTFS Realtime validator on one hour of each agency's
archived TripUpdates from the previous JST day. The docstring of `scripts/rt_validate_sample.py` is the
full contract. In short:

- **Input.** The 09:00–10:00 JST polls from that day's realtime archive, with the newest timetable dated on
  or before it, cut to the core GTFS files.
- **Validator.** The official image, pinned by digest (`IMAGE`). It runs with no network, under the script's
  memory, CPU and time caps. Each summary names the image digest and the jar's sha256, since the project
  publishes no versioned release.
- **Output.** One summary per agency and day at `validation/<id>/<YYYYMMDD>.json` in `transit-ml`, with a
  `status` of `ok`, `no_archive`, `no_timetable` or `validator_failed`, and each rule's occurrences.
- **Failure.** One agency's failure is only its summary's status. The job fails only when no agency's
  summary was `ok` and published. A run budget (`RUN_BUDGET_SEC`) keeps an on-time run clear of the 10:30 sync.

To check a past day on a developer machine without Docker, pass the image's jar to a local Java with
`--jar`, plus `--date` and `--no-upload`. `--dry-run` prints the plan from R2's listing alone.

## Baselines and models

- **B0** is a seasonal-naive baseline: the mean of the same route, weekday and hour over the 28 days
  before the forecast day (`ml/baselines.py`). It is not the app's expected delay, so skill against B0
  does not measure improvement over what the app shows.
- **Models.** LightGBM quantile models of each trip run's delay, trained on every agency's runs
  (`ml/models.py`, `ml/training.py`). The point forecast is the median model's by default (`DEFAULT_POINT`).
  A published model's `meta.json` records the point it was adopted with, and `predict` uses it.
- **Short history.** An agency with fewer than `MIN_MODEL_DAYS` of history before a cutoff stays on B0,
  and the report names it.
- **Adoption** (`ml/adoption.py`). A model replaces B0 only when it beats B0 overall by at least
  `MIN_SKILL`, no agency is worse than B0, and its interval holds a share of runs within `COVERAGE_RANGE`.
  `train` fits the published model with exactly the parameters the judged backtest recorded. A week that
  fails keeps serving the model already published, or none.

The features, intervals and evaluation windows are documented in those modules' docstrings.

### Comparing variants

`ml.compare.FITS` names the fits a backtest can compare. Each variant is one full `train-eval` with
its memory peak. Run them one process at a time, outside the timers' windows, from one snapshot of the
replica so that every variant scores the same origins:

```
cd /root/transit-app && set -a && . /etc/transit-ml/env && set +a
nice .venv/bin/python -m ml.cli snapshot-runs --out <dir>/runs.parquet
nice .venv/bin/python -m ml.cli variant-eval --runs <dir>/runs.parquet --fit base --point mean --point q50 --out-dir <dir>/variants
nice .venv/bin/python -m ml.cli variant-eval --runs <dir>/runs.parquet --fit clip --point mean --point q50 --out-dir <dir>/variants
nice .venv/bin/python -m ml.cli variant-eval --runs <dir>/runs.parquet --fit huber --point mean --out-dir <dir>/variants
nice .venv/bin/python -m ml.cli compare --dir <dir>/variants
```

`compare` refuses variants scored on different origins. It writes `comparison.json` and `comparison.md`
beside them, measured against the `--baseline` variant, which defaults to what is published.

## Publishing the forecast

- **The model.** An adopted model goes to R2 under `models/<version>/`, where the version is the
  training cutoff date, with a `models/latest.json` pointer. Only then does it replace
  `/var/lib/transit-ml/model`, so every forecast names a model R2 holds.
- **The forecast.** `predict` loads `/var/lib/transit-ml/model` and forecasts the next `HORIZON_DAYS` days.
  The future has no observed runs, so it copies each target day's trips from a recent complete day of the
  same day type (`ml.features.template_future_runs`).
- **Days left out.** A target day with no such day is not forecast, and neither is an agency whose feed has
  stopped. For a `static_join` agency, a day that a new timetable governs is withheld and listed under
  `withheld` in the upload's `manifest.json` (`withhold_changed_timetable`).
- **Backtest versus live.** The backtest never templates; it scores the runs that actually happened. A day
  the template gets wrong therefore costs the live forecast skill the backtest never sees.

## How the forecast reaches the app

The app's ingest sweep (`POST /internal/cron/ingest`, `api/routers/internal.py`) reads four things from the
`transit-ml` bucket. Each step is guarded on its own, so one failing never skips the others.

| R2 key | Table | Module |
|---|---|---|
| the latest published forecast | `agg_route_forecast_ml` | `pipeline/ml_forecast_ingest.py` |
| `evaluations/<run_date>/summary.json` | `ml_evaluations` | `pipeline/ml_evaluation_ingest.py` |
| `evaluations/<run_date>/live.json` | `ml_live_evaluations` | `pipeline/ml_evaluation_ingest.py` |
| `validation/<id>/<YYYYMMDD>.json` | `rt_validation_daily` | `pipeline/rt_validation_ingest.py` |

- **Upsert, then latest only.** Forecast rows are upserted per agency, route, date and hour, and pruned once
  their date is old. A slot the newest publish dropped keeps its old row, so the API reads only the rows
  with the newest `generated_at` (`_ML_FRESH_ROWS` in `api/routers/reports.py`).
- **Publish full sweeps only.** "Newest" is across every agency. A partial publish, such as a manual
  `ml.cli predict --agency <id>`, hides every other agency's forecast once ingested, until the next full sweep.
- **The flag.** The `ml_forecast` flag (`pipeline/flags.py`, off by default) decides whether
  `/forecast/heatmap` and `/forecast/overview` show these rows over the seasonal baseline. With the flag
  off, the table still fills, but the API never reads it.
- **Untrusted documents.** The ingest skips a summary or scorecard that is not JSON, has the wrong `schema`,
  lacks a field, or holds a non-finite number, and counts the skips by reason.

Locally, nothing runs the sweep. `make ingest-ml` pulls the same four kinds of document into the database
`.env`'s `DATABASE_URL` names, with a read-only `ML_STORE_*` token. It writes, so it is an operator step
under the dev-database rule in `AGENTS.md`. Unlike the sweep, it exits non-zero on a missing variable, an
unreadable publish or a failed upsert.

### Live scorecard

`ml.cli live-score` scores every forecast published in the last 28 days against what actually ran,
once the replica holds the target days as final. For each scored cell it compares three figures:
the published point, a counterfactual from the same model given the actual runs instead of the
template, and B0.

- Live minus counterfactual is what templating costs.
- Counterfactual against B0 is the model's own skill.

It reads the replica and writes only `--out`. With `--publish` it also uploads `live.json` beside that
week's `summary.json`. The admin model evaluation page shows the newest one in its "Published forecasts,
last 4 weeks" card, through `GET /api/ml/evaluations`.

## Where the code lives

- `deploy/vps/`: the compose stack, `bootstrap.sh`, `env.example` and the systemd units.
- `ml/cli.py`: every job's entry point. `ml/sync.py` holds the done-set logic.
- `scripts/rt_validate_sample.py`: the validator sample.
- `pipeline/ml_forecast_ingest.py`: the app-side forecast ingest.
- `api/routers/reports.py`: where the forecast endpoints read it.
