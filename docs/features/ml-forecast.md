# ML workbench (VPS)

English | [日本語](ml-forecast.ja.md)

**Frozen.** Delay forecasting stays in the code, but nothing new is built for it. [Audience and job](audience.md#frozen-features) says why.

The VPS runs a replica of the collected history and the delay-forecast jobs on it. Read
this before you operate the replica or touch how a published forecast reaches the app.

## The replica

- It is rebuilt from R2. It is neither the dev stores nor production, and it takes writes.
  Losing it costs only a re-sync. R2 holds the only complete history.
- `deploy/vps/compose.yml` runs it as the `transit-ml` project: services `ml-pg` and
  `ml-ch` on loopback ports 15432 and 18123. The names differ from `db` and `clickhouse`
  on purpose, so the dev-database guard does not mistake them for the dev stores.
- The first sync replays every archive in R2 and takes hours. Each nightly run then adds
  only final archives. The sync runs `ingest` and `load_static` only, never `analyze_all`.

## Jobs and setup

- Each job is a systemd unit in `deploy/vps/systemd/` (sync, weekly backtest and training,
  daily predict, daily validator sample). Timers are `Persistent=true`, so missed runs
  catch up on boot. Entry points are in `ml/cli.py`.
- Copy `deploy/vps/env.example` to `/etc/transit-ml/env` (root, mode 600). It needs two
  separate R2 tokens: read-only for `transit-archives`, and read-write for `transit-ml`.
  Then run `bash deploy/vps/bootstrap.sh` as root from `/root/transit-app`. It is safe to
  re-run.

## Operating it

The sync's done-set, `/var/lib/transit-ml/sync-state.json`, lists the archives fully in
the replica. A file that can never ingest keeps failing the sync, because it runs with
`--strict`. Read its log line, then add the archive's key to the done-set by hand to move
that agency past it. A static archive that cannot load needs one manual
`ml.cli sync ... --skip-static <key>` while the timer's sync is not running.

**Stop it:** `systemctl stop 'transit-ml-*.timer'`.

**Rebuild it from scratch:** stop the timers, then:

```
docker compose -f deploy/vps/compose.yml --env-file /etc/transit-ml/env down
docker volume rm transit-ml_ml_pg transit-ml_ml_ch
```

Delete the done-set and run the bootstrap again. The volumes go by name because the
dev-database hook blocks `down --volumes`.

To free disk, drop old months of `updates` in `ml-ch`
(`ALTER TABLE updates DROP PARTITION 202603`). Bringing a month back means a rebuild.

## How the forecast reaches the app

The ingest sweep (`POST /internal/cron/ingest`) reads forecasts, evaluations and
validator summaries from the `transit-ml` bucket into Postgres. The code is
`pipeline/ml_forecast_ingest.py`, `ml_evaluation_ingest.py` and `rt_validation_ingest.py`.

- The API reads only the rows with the newest `generated_at`, across every agency. A
  partial publish, such as `ml.cli predict --agency <id>`, hides every other agency's
  forecast once ingested, until the next full sweep.
- The `ml_forecast` flag (`pipeline/flags.py`, off by default) decides whether
  `/forecast/heatmap` and `/forecast/overview` show these rows. With it off, the table
  still fills.
- `make ingest-ml` pulls the same documents into the database `.env` names. It writes, so
  it is an operator step under the dev-database rule in `AGENTS.md`.
