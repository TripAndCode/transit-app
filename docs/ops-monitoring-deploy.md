# Operating the collector and data retention

English | [日本語](ops-monitoring-deploy.ja.md)

The runbook for the Oracle collector, which polls every feed and archives it to
Cloudflare R2, and for how long each store keeps data. Each script's header
comment has its details. Setup, commands and configuration are in
[Operations](operations.md).

## The Oracle collector

The collector runs on an Oracle Cloud VM under `/home/opc/collector`, from
`oracle_cloud/v3/`. It polls each agency's GTFS-RT TripUpdates, fetches its
static GTFS zip, files both by day and mirrors them to R2. Everything else is
rebuilt from R2.

### What runs

`etc/agencies.tsv` lists the agencies, one tab-separated row each:
`id, name, interval_sec, feed_url, static_url, ping_url`.

- `rt-poller@<id>` (systemd) polls one row's `feed_url` every `interval_sec`,
  writes `data/<id>/rt/<UTCDAY>/TripUpdate_HHMMSS.pb`, and pings `ping_url`
  after a success, at most every five minutes.
- `vp-poller@<id>` archives VehiclePositions ([below](#vehiclepositions-archive)).
- cron runs the rest from `crontab.snippet`, in Asia/Tokyo time:

| When (JST) | Job | What it does |
|---|---|---|
| Daily 09:00 | `static-fetch.sh` | Fetches each `static_url`; keeps the zip only if it changed |
| Daily 09:05 | `rotate-day.sh` | Tars each closed UTC day of `rt/` and `vp/` |
| Daily 09:10 | `sync-r2.sh` | Mirrors `data/<id>/{rt,vp,static}` to R2 |
| Daily 09:15 | `verify-r2.sh` | Lists R2; checks freshness and byte sizes |
| Daily 09:20 | `spool-cleanup.sh` | Deletes each local archive R2 has confirmed |
| Sunday 09:30 | `prune.sh` | Prunes the local spool by age |
| Sunday 09:35 | `prune-r2.sh` | Prunes R2 by age |
| Sunday 09:40 | `reconcile-r2.sh` | Reports R2 objects no roster row explains |
| Every 30 min | `health-check.sh` | Checks every output for freshness and pages |

`cron-wrap.sh` wraps every job except `health-check.sh` ([Alerting](#alerting)).

### Install or update

Before a first install, create these checks at healthchecks.io: one per roster
row for its `ping_url` (period 10 min, grace 5 min), and a "collector health"
check for `ALERT_PING_URL` (period 1 h, grace 30 min).

Copy the files outside 09:00-09:45 JST, when daily jobs run from `bin/`:

```bash
KEY=~/.ssh/<key>; VM=opc@<oci-public-ip>
ssh -i $KEY $VM 'mkdir -p /home/opc/collector/{etc,bin,data}'
scp -i $KEY oracle_cloud/v3/bin/* $VM:/home/opc/collector/bin/
scp -i $KEY oracle_cloud/v3/rt-poller@.service oracle_cloud/v3/logrotate-collector.conf oracle_cloud/v3/crontab.snippet $VM:/home/opc/
ssh -i $KEY $VM 'chmod +x /home/opc/collector/bin/*.sh'
```

On a first install only, copy the roster, then replace its `FILL-ME` ping URLs.
On an update it would overwrite the live roster:

```bash
scp -i $KEY oracle_cloud/v3/etc/agencies.tsv.example $VM:/home/opc/collector/etc/agencies.tsv
```

On the VM, install the unit and the log rotation:

```bash
sudo cp /home/opc/rt-poller@.service /etc/systemd/system/
sudo cp /home/opc/logrotate-collector.conf /etc/logrotate.d/collector
sudo systemctl daemon-reload
```

Put the settings in `/etc/environment`, because cron does not read `~/.bashrc`:
the four `OBJECT_STORE_*` values, `SPOOL_DISK_BUDGET_BYTES` (required by
`spool-cleanup.sh`), `ALERT_PING_URL`, optionally `CRON_ALERT_PING_URL`, and the
`COLLECTOR_INGEST_*` values if the pollers push to the app. Units read the file;
a cron job you add must source it itself.

The crontab goes live at once and installing replaces all of it, so set the
values first and back it up:

```bash
crontab -l > /tmp/crontab.backup.$(date +%s)
crontab /home/opc/crontab.snippet
sudo systemctl enable --now rt-poller@1 rt-poller@8 rt-poller@9 rt-poller@10
```

After copying a new `bin/`, restart the pollers (`sudo systemctl restart
'rt-poller@*'`). The next morning, check `/home/opc/collector/cron.log`.

On the workstation, `COLLECTOR_DATA_DIR` in `.env` lets `make fetch` copy the
archives still on the VM. `spool-cleanup.sh` deletes each archive once R2
confirms it, so the two counts differ.

### Aomori static

Agency 1 (Aomori) has no static zip URL: its `static_url` is empty and the VM
never fetches it. A new timetable comes only from
`poetry run python gtfs_pipeline.py refresh-static --agency-id 1` or the admin
Agencies page's reload; `make fetch-ingest` does not refresh it.

### Daily R2 sync, verify, cleanup and prune

`sync-r2.sh` writes `.sync-r2.last-ok` on success, the parity gate for every
deletion: `prune.sh`, `prune-r2.sh` and `reconcile-r2.sh --execute` exit 65
unless it is fresher than `SYNC_R2_MAX_STALE_DAYS` (default 3).

- `verify-r2.sh` waits for a running sync (past `VERIFY_R2_SYNC_WAIT_SECONDS`,
  default one hour, is a problem), then compares R2's listing with local disk.
- `spool-cleanup.sh` deletes an archive once R2 lists the same byte size; a
  partial upload stays for retry. It fails if what remains exceeds
  `SPOOL_DISK_BUDGET_BYTES`, and never deletes more.
- `spool-cleanup.sh` and `prune.sh` wait for a running sync's lock; past
  `SPOOL_CLEANUP_SYNC_WAIT_SECONDS` or `PRUNE_SYNC_WAIT_SECONDS` (one hour each)
  they delete nothing and fail.
- `prune-r2.sh` enforces the R2 horizons in [Data retention](#data-retention),
  only under ids in the roster. `reconcile-r2.sh` flags R2 objects under an id
  not in `agencies.tsv` or breaking the naming rule (`rt/<id>/<YYYYMMDD>.tar.gz`,
  `vp/<id>/<YYYYMMDD>.tar.gz`, `static/<id>/gtfs_static_<YYYYMMDD>.zip`). It only
  reports; delete by rerunning by hand with `--execute`.

### Pushing to the app

Each poller can push a successful protobuf to the API every
`COLLECTOR_INGEST_INTERVAL_SEC` (default 300). Set the same secret on both sides
and point the collector at the API's collector base path, without `/updates`:

```bash
# API environment
COLLECTOR_INGEST_SECRET=<generate-a-long-random-secret>

# Oracle /etc/environment
COLLECTOR_INGEST_URL=https://<api-host>/internal/collector
COLLECTOR_INGEST_SECRET=<same-secret>
```

Then restart the pollers. A 2xx means the poll reached `updates_live`, not
`updates`; the daily promotion (`POST /internal/cron/ingest`) copies each closed
JST day into `updates`. A failed push is logged and polling goes on.

### Alerting

`health-check.sh` and `cron-wrap.sh` cover what the per-agency checks cannot:
static fetching, the R2 mirror, empty output and an agency never started. Both
report to the "collector health" check (`ALERT_PING_URL=https://hc-ping.com/<uuid>`
in `/etc/environment`).

- `cron-wrap.sh` pings `<url>/fail` with the exit status and output tail when a
  job fails. With `CRON_ALERT_PING_URL` set it reports there instead; nothing
  sends that check an all-clear, so give it a period long enough that silence
  never counts as failure, and ping its bare URL by hand after a fix.
- `health-check.sh` runs unwrapped: the bare URL when everything is fresh,
  `<url>/fail` with the reasons otherwise. Thresholds are overridable in
  `/etc/environment`; defaults are in the script.
- With `ALERT_PING_URL` unset, the collector only logs.

Run `health-check.sh` by hand before relying on it: it should exit 0.

### VehiclePositions archive

The app's delay figures are TripUpdates predictions. The collector also archives
VehiclePositions, to rebuild observed passages and check the predictions against
them ([prediction validation](features/prediction-validation.md)); nothing in
the app ingests them. Run [Stop](#stop) only if that check is abandoned.

- `vp-poller.sh` writes `data/<id>/vp/<UTCDAY>/VehiclePosition_HHMMSS.pb` and
  never pushes to the app. R2 holds `vp/<id>/<YYYYMMDD>.tar.gz`.
- Rotation, sync, spool cleanup and `prune.sh` treat `data/*/vp` like `rt/`, so a
  failed `vp/` upload withholds the sync marker. `health-check.sh` and
  `verify-r2.sh` check only the feeds in `etc/vehicle_positions.tsv`.

#### Enable

`etc/vehicle_positions.tsv` lists the feeds (`id, name, interval, url`,
tab-separated); every id must also be an `agencies.tsv` row. With no file
nothing runs. Copy outside 09:00-09:45 JST, then install the unit:

```bash
# from the workstation's repo root (KEY and VM as in Install or update):
scp -i $KEY oracle_cloud/v3/bin/* $VM:/home/opc/collector/bin/
scp -i $KEY oracle_cloud/v3/etc/vehicle_positions.tsv.example $VM:/home/opc/collector/etc/vehicle_positions.tsv
scp -i $KEY oracle_cloud/v3/vp-poller@.service $VM:/home/opc/
ssh -i $KEY $VM 'chmod +x /home/opc/collector/bin/*.sh'

# on the VM
sudo cp /home/opc/vp-poller@.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now vp-poller@8 vp-poller@9 vp-poller@10
journalctl -u vp-poller@8 -n 5    # expect "OK VehiclePosition_HHMMSS.pb" lines
```

Check that each row has four tabs and its url answers 200 with a body. Enable
each unit in the same sitting as its row, since `health-check.sh` pages on a
listed feed with no `vp/` directory.

#### Stop

Stop the pollers and delete the rows at once, before `health-check.sh` pages:

```bash
sudo systemctl disable --now vp-poller@8 vp-poller@9 vp-poller@10
rm /home/opc/collector/etc/vehicle_positions.tsv
```

The next cron run uploads the last partial day and frees local copies once R2
confirms them. Then remove the empty directories, or `sync-r2.sh` keeps syncing
them (`rmdir` refuses one still holding an unconfirmed day):

```bash
rmdir /home/opc/collector/data/8/vp /home/opc/collector/data/9/vp /home/opc/collector/data/10/vp
```

The archive stays in R2.

## Data retention

This table is the one statement of how long each store keeps data. When you
change a horizon, change it here and in its enforcer together.

| Store | Horizon | Enforced by | Setting |
|---|---|---|---|
| R2 `rt/<id>/` (raw GTFS-RT archives) | 1,825 days | `oracle_cloud/v3/bin/prune-r2.sh` | `R2_RT_RETENTION_DAYS` |
| R2 `static/<id>/` (GTFS static zips) | 3,650 days; each agency's current timetable is always kept | `prune-r2.sh` | `R2_STATIC_RETENTION_DAYS` |
| R2 `vp/<id>/` (VehiclePositions archives) | 180 days | `prune-r2.sh` | `R2_VP_RETENTION_DAYS` |
| Collector spool on Oracle | RT and VP 90 days, static 365 days; most files go sooner, once R2 confirms its copy | `prune.sh`, `spool-cleanup.sh` | `RETENTION_DAYS`, `STATIC_RETENTION_DAYS` |
| ClickHouse `updates`, production | every day while the prune is off (the default). With it on, 400 days, dropped in whole UTC months, and never a month whose dates are not all aggregated (below) | `gtfs_pipeline.py prune-updates` (`pipeline/retention.py`) | `--days` (default 400, constant `UPDATES_RETENTION_DAYS`); switch `updates_prune_enabled` |
| ClickHouse `updates_live` | 3 days | the table's TTL | none |
| ClickHouse `updates_filed`, `updates_filed_dates` | the dates `updates` still holds; the dates ledger is indefinite | `pipeline/refiled.py` | none |
| ClickHouse `updates`, VPS ML replica | every day synced, until the disk needs room | trimmed by hand (`docs/features/ml-forecast.md`, "Trimming it") | none |
| Postgres `agg_*` and the ClickHouse aggregates, except the one below | indefinite; analyze never rebuilds a date before the agency's retention floor (below) | nothing | none |
| Postgres `agg_route_forecast_ml` (published ML forecasts) | 14 days past each service date | `pipeline/ml_forecast_ingest.py` (constant `FORECAST_ML_RETENTION_DAYS`) | none |

The privacy policy's periods for personal data and logs are in
`pipeline/retention.py`; the API enforces them daily.

### The retention floor and the `updates` prune

An agency can have a **retention floor**, always the first day of a month
(`pipeline.retention.retention_floor`). Every date before it is final:

- No analyze rebuilds earlier aggregates, in Postgres, ClickHouse or the
  feed-quality scorecard. A method change rebuilds only dates from the floor on;
  older aggregates keep their method (`updates_pruned_months.method_version`),
  and a report reaching before the floor names it in its stamp.
- Rows landing below the floor later are never aggregated, and a
  ClickHouse/Postgres disagreement there is never repaired.
  `scripts/ch_agg_parity.py` skips its history check for such an agency.

The floor comes from `updates_pruned_months`, which only a real prune writes.
Turning the switch off keeps every floor.

`prune-updates` drops a UTC month only when it is wholly past the horizon and
every agency with rows in it clears the holds in
`pipeline.retention.plan_updates_prune`. A drop sets the floor at the first day
of the month after next, so dropping January sets March 1st. The dry run shows
what holds each month. One hold belongs to no agency: readings for the day
before the new floor arrive until 08:00 JST on the floor date, so only a short
`--days` meets it, and time clears it. Each other hold names an agency:

- one `analyze_all` never visits (soft-deleted, or no `agencies` row);
- service dates in the month without aggregates;
- dates up to the new floor whose ledger no longer matches `updates`;
- ClickHouse aggregates that disagree with Postgres;
- a timetable or builder change analyze has not applied.

Analyzing the agency clears each hold except the first two, which need a
decision to keep or delete the rows.

Once any agency has a floor, `migrate up`, which every deploy runs, refuses a
pending migration that would lose rebuildable-aggregate data
(`db.migrate.data_losing_tables`) and applies nothing, until the owner names it
with `--allow-destructive-up VERSION` or `MIGRATE_ALLOW_DESTRUCTIVE_UP=V1,V2` in
the deploy's environment. `migrate down` needs `--force-destructive`. The first
prune that records a floor must not overlap a deploy.

Live reads check the floor before and after their scans
(`pipeline.retained_reads`), so none returns or caches an answer missing rows a
drop took. A dropping run records the new floors, waits
`LIVE_REQUEST_DRAIN_SECONDS` before the first drop and holds the affected
agencies' ingest locks; an analyze or promotion meeting the lock is turned away,
and `prune-updates` exits if the daily step holds it. Schedule it clear of that
step: soon after 00:00 and 09:00 JST for the standalone poller, 00:05 JST for a
Railway poke.

A run that fails part-way leaves a `retention` row in `pipeline_runs`; the floors
it recorded stand (`dropped_at` empty in `updates_pruned_months`) and the next
run drops those months.

To turn the prune on in production (the `standalone` Compose profile; see the
[standalone guide](deploy-standalone.en.md)):

1. Run a current build (the guide's section 7).
2. Add `prune-updates` to the host's crontab, clear of the poller's daily steps
   and the nightly backup. Without the line the switch never drops anything:

   ```cron
   30 5 * * * cd /path/to/transit-app && PATH=/usr/local/bin:/usr/bin:/bin docker compose --profile standalone exec -T app python gtfs_pipeline.py prune-updates >>"$HOME/transit-prune.log" 2>&1
   ```

3. Run `docker compose --profile standalone exec app python gtfs_pipeline.py
   prune-updates --dry-run`. It writes nothing whatever the switch says, and
   lists the months it would drop with their floors and those it keeps with the
   agency and date that keep each. Analyze any agency it names first.
4. Turn on `updates_prune_enabled` from `/admin/flags`, or set
   `UPDATES_PRUNE_ENABLED=true` in `.env` and run `docker compose --profile
   standalone up -d app`.
5. After the first run, check its `retention` row on the board and that its
   `updates_pruned_months` rows have `dropped_at` set.

On Railway, add `python gtfs_pipeline.py prune-updates` after `analyze_all` in
the archive ingest job ([deploy-railway.md](deploy-railway.md), "If a collector
archives your feeds to R2"), first checking that the job runs no
`ALTER TABLE updates DELETE`: a delete sets no floor, so the next analyze purges
the aggregates of the rows it removed.

A dropped month's rows come back only by a replay from R2; its aggregates need
none.
