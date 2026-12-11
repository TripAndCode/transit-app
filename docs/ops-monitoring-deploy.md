# Operating the collector, the monitoring hub and data retention

English | [日本語](ops-monitoring-deploy.ja.md)

This doc covers three things. The Oracle collector polls every feed and
archives it to Cloudflare R2. The VPS monitoring hub watches the collector, R2
and GitHub. The retention table says how long each store keeps data. Each
script's and unit file's own header comment covers its file-specific details;
this doc sequences them and holds the facts that span several files.

## The Oracle collector

The collector runs on an Oracle Cloud VM under `/home/opc/collector`, from the
files in `oracle_cloud/v3/`; `oracle_cloud/v3/tests/` tests its scripts. It
polls each agency's GTFS-RT TripUpdates, fetches its static GTFS zip, files
both by day, and mirrors them to R2, which everything else is rebuilt from.

### What runs

`etc/agencies.tsv` lists the agencies, one tab-separated row each:
`id, name, interval_sec, feed_url, static_url, ping_url`.

- `rt-poller@<id>` (systemd, `rt-poller@.service`) polls one row's `feed_url`
  every `interval_sec` and writes `data/<id>/rt/<UTCDAY>/TripUpdate_HHMMSS.pb`.
  After a successful fetch it pings the row's `ping_url`, at most every five
  minutes.
- `vp-poller@<id>` archives VehiclePositions for the feeds in
  `etc/vehicle_positions.tsv` ([VehiclePositions archive](#vehiclepositions-archive)).
- cron runs the rest from `crontab.snippet`, in Asia/Tokyo time:

| When (JST) | Job | What it does |
|---|---|---|
| Daily 09:00 | `static-fetch.sh` | Fetches each row's `static_url` and stores the zip only when its content changed |
| Daily 09:05 | `rotate-day.sh` | Tars each closed UTC day of `rt/` and `vp/` |
| Daily 09:10 | `sync-r2.sh` | Mirrors `data/<id>/{rt,vp,static}` to R2 |
| Daily 09:15 | `verify-r2.sh` | Lists R2 itself and checks freshness and byte sizes |
| Daily 09:20 | `spool-cleanup.sh` | Deletes each local archive R2 has confirmed |
| Sunday 09:30 | `prune.sh` | Prunes the local spool by age |
| Sunday 09:35 | `prune-r2.sh` | Prunes R2 by age |
| Sunday 09:40 | `reconcile-r2.sh` | Reports R2 objects no roster row explains |
| Every 30 min | `health-check.sh` | Checks every output for freshness and pages |
| :05 and :35 | `status-snapshot.sh` | Writes the operations-status document |
| :07 and :37 | `publish-status.sh` | Sends it to GitHub |
| :10 and :40 | `storage-metrics.sh` | Writes the storage document |
| :12 and :42 | `publish-status.sh` | Sends that one to GitHub |

`cron-wrap.sh` wraps every job but `health-check.sh`
([Alerting](#alerting)). The horizons the two prunes enforce are in
[Data retention](#data-retention).

### Install or update

Before a first install, create one check per `agencies.tsv` row at
healthchecks.io (period 10 min, grace 5 min) for its `ping_url`, and one
"collector health" check (period 1 h, grace 30 min) for `ALERT_PING_URL`.

Copy the files from the workstation's repo root. Do it outside 09:00–09:45
JST, while no daily job is running from `bin/`:

```bash
KEY=~/.ssh/<key>; VM=opc@<oci-public-ip>
ssh -i $KEY $VM 'mkdir -p /home/opc/collector/{etc,bin,data}'
scp -i $KEY oracle_cloud/v3/bin/* $VM:/home/opc/collector/bin/
scp -i $KEY oracle_cloud/v3/rt-poller@.service oracle_cloud/v3/logrotate-collector.conf oracle_cloud/v3/crontab.snippet $VM:/home/opc/
ssh -i $KEY $VM 'chmod +x /home/opc/collector/bin/*.sh'
```

On a first install only, copy the agency roster as well. On an update it
would replace the live roster and its ping URLs with the example's:

```bash
scp -i $KEY oracle_cloud/v3/etc/agencies.tsv.example $VM:/home/opc/collector/etc/agencies.tsv
# replace the FILL-ME ping URLs in etc/agencies.tsv, then expect no BAD ROW and a count of 0:
ssh -i $KEY $VM "awk -F'\t' '/^#/{next} NF!=6 {print \"BAD ROW: \" \$0}' /home/opc/collector/etc/agencies.tsv"
ssh -i $KEY $VM 'grep -c FILL-ME /home/opc/collector/etc/agencies.tsv'
```

On the VM, install the unit and the log rotation:

```bash
sudo cp /home/opc/rt-poller@.service /etc/systemd/system/
sudo cp /home/opc/logrotate-collector.conf /etc/logrotate.d/collector
sudo systemctl daemon-reload
```

The settings go in `/etc/environment` (cron does not source `~/.bashrc`):
`OBJECT_STORE_ENDPOINT`, `OBJECT_STORE_BUCKET`, `OBJECT_STORE_ACCESS_KEY_ID`,
`OBJECT_STORE_SECRET_ACCESS_KEY` and `SPOOL_DISK_BUDGET_BYTES`, then
`ALERT_PING_URL` (and optionally `CRON_ALERT_PING_URL`),
`ORACLE_STATUS_GH_TOKEN` and the two `COLLECTOR_INGEST_*` values described
below. The units load the file with `EnvironmentFile=`. The crontab lines
that reach R2 or GitHub source it themselves; the other jobs, `health-check.sh`
among them, see it only through cron's PAM stack (`pam_env`), so a job added
to the crontab that needs one of these values sources it the same way. Every
job in the snippet is live once it is installed, so set them before installing
it. Installing it replaces the whole crontab:

```bash
crontab -l > /tmp/crontab.backup.$(date +%s)
crontab /home/opc/crontab.snippet
```

Start one poller per row:

```bash
sudo systemctl enable --now rt-poller@1 rt-poller@8 rt-poller@9 rt-poller@10
journalctl -u rt-poller@8 -n 5
```

After copying a new `bin/`, restart the pollers so they run it now rather than
at the next reboot: `sudo systemctl restart 'rt-poller@*'`, and
`'vp-poller@*'` where it runs. The next morning, check that cron fired:

```bash
tail -20 /home/opc/collector/cron.log
systemctl status 'rt-poller@*' --no-pager
```

On the workstation, `.env` sets `COLLECTOR_DATA_DIR=/home/opc/collector/data`,
and `make fetch` copies the RT and static archives still on the VM. Because
`spool-cleanup.sh` deletes each archive once R2 confirms it, the VM and the
workstation hold different counts, and comparing them is no parity check.

### Aomori static

Agency 1 (Aomori) has no direct static zip URL. Its source is an open-data
index page that the `aomori_index_scrape` strategy reads, so its `static_url`
in `agencies.tsv` is empty and the VM never fetches it. A new Aomori timetable
comes only from `poetry run python gtfs_pipeline.py refresh-static
--agency-id 1`, or from the admin control room's refresh-static action, which
runs the same code. `make fetch-ingest` does not refresh it: it loads the zips
copied from the VM, which never receives a new Aomori one. Hiroshima's (8, 9
and 10) static zips are fetched on the VM.

For the same reason, R2's `static/1/` holds only what the VM once had, and it
stays as old as `data/1/static/` on the VM.

### Daily R2 sync, verify, cleanup and prune

`sync-r2.sh` mirrors the VM's `data/<id>/{rt,vp,static}` to R2 and, on
success, writes `.sync-r2.last-ok`. That marker is prune's parity gate:
`prune.sh` refuses to run (exit 65) unless it is fresh, and so do
`prune-r2.sh` and `reconcile-r2.sh --execute`. `SYNC_R2_MAX_STALE_DAYS`
(default 3) sets how fresh. Before relying on a Sunday prune, check that the
marker is from this morning:

```bash
ls -l /home/opc/collector/.sync-r2.last-ok
```

`verify-r2.sh` waits for a sync still running to release its lock (a problem
in itself past `VERIFY_R2_SYNC_WAIT_SECONDS`, default one hour). It then lists
each agency's R2 objects itself and checks their freshness and byte sizes
against local disk, rather than trusting `sync-r2.sh`'s exit status.

`spool-cleanup.sh` reclaims local disk file by file, as soon as its own R2
listing confirms the matching byte size of that RT, VP or static archive,
well before `prune.sh`'s age window. An archive that failed or only partly
uploaded stays for `sync-r2.sh` to retry. The bytes left after cleanup are
checked against the required `SPOOL_DISK_BUDGET_BYTES`; exceeding it is
reported as a failure, never answered with more deletion.

`prune-r2.sh` enforces the R2 horizons in [Data retention](#data-retention).
It only looks at prefixes for ids in the current roster, so
`reconcile-r2.sh` covers the rest. It lists the whole bucket and flags any
object under an id no longer in `agencies.tsv`, or whose name breaks the
naming rule (`rt/<id>/<YYYYMMDD>.tar.gz`, `vp/<id>/<YYYYMMDD>.tar.gz`,
`static/<id>/gtfs_static_<YYYYMMDD>.zip`). By default it only reports, with a
nonzero exit so that `cron-wrap.sh` pages. To delete, an operator reruns it by
hand with `--execute` (or `RECONCILE_R2_EXECUTE=1`). It then reconfirms each
object right before deleting it.

### Pushing to the app

Each poller can push a successful protobuf to the running API every
`COLLECTOR_INGEST_INTERVAL_SEC` (default 300; set it to the poll interval to
push every poll). Set the same secret on both sides, and the Oracle URL to the
API's base path, without `/updates`:

```bash
# API environment
COLLECTOR_INGEST_SECRET=<generate-a-long-random-secret>

# Oracle /etc/environment
COLLECTOR_INGEST_URL=https://<api-host>/internal/collector
COLLECTOR_INGEST_SECRET=<same-secret>
```

Then reinstall the unit, reload systemd and restart the pollers:

```bash
sudo cp /home/opc/rt-poller@.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl restart 'rt-poller@*'
```

A 2xx response means the payload reached `updates_live`, not `updates`.
History comes from the daily promotion (`POST /internal/cron/ingest`), which
copies each closed JST day out of `updates_live` into `updates` and `agg_*`.
A failed push is logged and polling goes on; the next push sends a newer
snapshot. The endpoint is authenticated and deduplicates retries by the
collector's source filename.

### Alerting

The per-agency checks cover only RT polling, and only for a poller running
well enough to ping. `health-check.sh` and `cron-wrap.sh` cover the rest
(static fetching, the R2 mirror, empty output, an agency configured but never
started), and both report to the "collector health" check:

```bash
# on the VM, /etc/environment:
ALERT_PING_URL=https://hc-ping.com/<collector-health-uuid>
```

`cron-wrap.sh` pings `<url>/fail` with the job's exit status and the tail of
its output when a wrapped job fails. When `CRON_ALERT_PING_URL` is set,
`cron-wrap.sh` reports to it instead, which gives job failures a check of
their own. Nothing ever sends that check an all-clear, so give it a period
long enough that silence never counts as a failure, and ping its bare URL by
hand once a failed job is fixed. `health-check.sh` runs unwrapped every 30
minutes and pings the bare URL when everything is fresh, or `<url>/fail`
with the reasons when something is not. With `ALERT_PING_URL` unset the
collector only logs: nothing fails and nothing pages.

The thresholds are overridable in `/etc/environment`, with their defaults in
`health-check.sh`. `SYNC_R2_MAX_STALE_DAYS` is shared with `prune.sh`, so the
R2 staleness that stops pruning is the one that alerts. Check it before
relying on it:

```bash
/home/opc/collector/bin/health-check.sh; echo "exit=$?"     # expect exit=0
ALERT_PING_URL= COLLECTOR_BASE=/tmp/nope /home/opc/collector/bin/health-check.sh; echo "exit=$?"
# expect exit=64 (missing roster) and the reason on stderr, nothing pinged
```

### Status and storage heartbeats

`status-snapshot.sh` writes one operations-status document (the contract is
`scripts/ops_status.py`) to `$COLLECTOR_BASE/.status/oracle-crawler-status.json`.
It reads the same evidence `health-check.sh` and `verify-r2.sh` leave on disk:
RT and static freshness, disk usage, `.sync-r2.last-ok`, and two markers from
`verify-r2.sh`. `.verify-r2.last-result` (`<ISO8601> <ok|fail>
<object_count>`) is written on every completed run and drives the `failed`
state. `.verify-r2.last-success` is written only on success, and
`last_success_at` always comes from it, so a failed run's time never passes for
a success; with no success on record, `last_success_at` is `null`. An
unhealthy state in the document is a valid result, not a failure, so this job
never pages on its own.

`storage-metrics.sh` writes a second document, component `"r2"`, to
`.status/r2-storage-status.json`: the VM's disk usage and R2's object count
and bytes per prefix (`rt/`, `static/`, `vp/`), each against a warning and a
critical threshold (`DISK_WARN_PCT`/`DISK_CRIT_PCT`, default 80/90;
`R2_BYTES_WARN_THRESHOLD`/`R2_BYTES_CRIT_THRESHOLD`, default 50/100 GiB). It
needs the `OBJECT_STORE_*` values; without them `r2_state` is
`not_applicable`. A prefix whose listing fails reports `r2_state=failed` with
null numbers, and `.storage-metrics.last-success` keeps the time of the last
run where every prefix listed.

`publish-status.sh` sends each document to GitHub as a `repository_dispatch`
event; `ORACLE_STATUS_FILE` and `ORACLE_STATUS_EVENT_TYPE` choose which.
It authenticates with `ORACLE_STATUS_GH_TOKEN`, a fine-grained token for this
repository. The dispatch endpoint's only grant is Contents read and write,
which can also push commits, so hold and rotate it as push access. With it
unset, publishing logs that it is off and exits 0, and every other job runs as
before. The VPS reads the events back through `gh`
(`.github/workflows/oracle-heartbeat-listener.yml` with
`scripts/collect_oracle_status.py`, and
`.github/workflows/r2-storage-heartbeat-listener.yml` with
`scripts/collect_r2_status.py`), so no Oracle or R2 credential ever reaches it
([Least-privilege credentials](#least-privilege-credentials)).

### VehiclePositions archive

Every delay figure in the app is a feed's TripUpdates prediction
(`dep_delay`), never an observed departure. To measure how far those
predictions fall from what the buses did, the collector archives GTFS-RT
VehiclePositions, from which observed stop passages are rebuilt
(`scripts/validate_vp_predictions.py`,
[prediction validation](features/prediction-validation.md)). The archive also
feeds a value basis built from observed passages, which the agencies board
could rank where it ranks no feed's predictions, so collection continues; run
the [Stop](#stop) steps only once that basis is abandoned. Nothing in the app
ingests these samples: `make fetch` copies only `rt/` and `static/`, and
`ml/sync.py` and `scripts/catch_up_from_r2.py` list only those two prefixes.

Where the samples land:

- On the VM, `vp-poller.sh` (`vp-poller@<id>`) writes one raw FeedMessage per
  poll to `data/<id>/vp/<UTCDAY>/VehiclePosition_HHMMSS.pb`. It never pushes
  to the app.
- `rotate-day.sh` tars each closed UTC day to `data/<id>/vp/<YYYYMMDD>.tar.gz`,
  as it does `rt/`.
- In R2 they land in `vp/<id>/<YYYYMMDD>.tar.gz`, beside `rt/<id>/`.

What each job does with them:

- `rotate-day.sh`, `sync-r2.sh`, `spool-cleanup.sh` and `prune.sh` act on every
  `data/*/vp` directory on disk, as on `rt/`, so the last day still reaches R2
  after collection stops. A failed `vp/` upload fails `sync-r2.sh` like a
  failed `rt/` one, which withholds `.sync-r2.last-ok` and pauses `prune.sh`
  until a later run succeeds.
- `health-check.sh` and `verify-r2.sh` check only the feeds listed in
  `etc/vehicle_positions.tsv`: a sample younger than interval ×
  `VP_STALE_FACTOR` (default 60, so 20 minutes at 20 s, the grace a 60 s RT
  feed gets from `RT_STALE_FACTOR`), and a fresh, size-matched day in
  `vp/<id>/` on the RT thresholds.
- `reconcile-r2.sh` and `prune-r2.sh` treat `vp/<id>/` as expected for any id
  in `agencies.tsv`, so stopping collection never turns the archive into
  orphans. `prune-r2.sh` prunes it at `R2_VP_RETENTION_DAYS`.
- `storage-metrics.sh` reports `vp_object_count`/`vp_bytes` and counts them in
  `r2_bytes_total`. `status-snapshot.sh` leaves VP out.

#### Enable

`etc/vehicle_positions.tsv` lists the feeds (`id, name, interval, url`,
tab-separated); every id must also be an `agencies.tsv` row. An agency
without a row runs no VP poller, and with no file at all nothing above
changes. Copy the files outside 09:00–09:45 JST, then install the unit:

```bash
# from the workstation's repo root (KEY and VM as in Install or update):
scp -i $KEY oracle_cloud/v3/bin/* $VM:/home/opc/collector/bin/
scp -i $KEY oracle_cloud/v3/etc/vehicle_positions.tsv.example $VM:/home/opc/collector/etc/vehicle_positions.tsv
scp -i $KEY oracle_cloud/v3/vp-poller@.service $VM:/home/opc/
ssh -i $KEY $VM 'chmod +x /home/opc/collector/bin/*.sh'

# on the VM: the TABs survived, and each url answers 200 with a nonzero body.
# Delete any row that does not before enabling its unit.
awk -F'\t' '!/^#/ && NF!=4 {print "BAD ROW: " $0}' /home/opc/collector/etc/vehicle_positions.tsv
for u in $(awk -F'\t' '!/^#/ && NF==4 {print $4}' /home/opc/collector/etc/vehicle_positions.tsv); do
    curl -s -o /dev/null -w "%{http_code} %{size_download} $u\n" "$u"
done

sudo cp /home/opc/vp-poller@.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now vp-poller@8 vp-poller@9 vp-poller@10
journalctl -u vp-poller@8 -n 5    # expect "OK VehiclePosition_HHMMSS.pb" lines
```

Enable a unit in the same sitting as its row: `health-check.sh` pages on a
listed feed with no `vp/` directory. Avoid 09:00–09:15 JST, when no closed VP
day exists yet for `verify-r2.sh`'s 09:15 run to find. The next morning,
`cron.log` should show `rotated .../vp/<day>.tar.gz` and `[a8] vp synced`.

#### Stop

To stop collecting, stop the pollers and delete the rows (or the whole
`etc/vehicle_positions.tsv`) right away, before `health-check.sh` pages on
the stopped feeds:

```bash
sudo systemctl disable --now vp-poller@8 vp-poller@9 vp-poller@10
rm /home/opc/collector/etc/vehicle_positions.tsv
```

The next morning's cron run tars the last partial day, uploads it to
`vp/<id>/` and reclaims the local copies once R2 confirms them. Once
`data/<id>/vp/` is empty, remove those directories, or `sync-r2.sh` keeps
syncing them daily and a transient failure there still withholds its success
marker. `rmdir` refuses a directory that still holds an unconfirmed day:

```bash
rmdir /home/opc/collector/data/8/vp /home/opc/collector/data/9/vp /home/opc/collector/data/10/vp
```

The archive stays in R2:

```bash
aws s3 ls "s3://$OBJECT_STORE_BUCKET/vp/" --recursive --endpoint-url "$OBJECT_STORE_ENDPOINT"
```

## The VPS monitoring hub

The monitoring hub is the combined operations-status page, CLI and JSON
endpoint (`scripts/ops_status_server.py`, `scripts/ops_status_page.py`), plus
anomaly-only alerting (`scripts/ops_alerts.py`) on top of it. Both ship as
systemd units in `deploy/systemd/`.

### What runs, and as what

| Unit | Type | Trigger | Purpose |
|---|---|---|---|
| `ops-status.service` | `simple` (long-running) | `systemctl enable --now` | Serves the authenticated HTML/text/JSON status page on `127.0.0.1:8642`. |
| `ops-alerts.service` + `ops-alerts.timer` | `oneshot` | Timer, every 5 minutes | One poll: compares the current combined status document against persisted history and reports only genuine transitions (see `scripts/ops_alerts.py`'s own docstring). |

Both run as `User=root` under `WorkingDirectory=/root/transit-app`, matching
every other VPS-side automation this repo already runs that way (see
`.claude/README.md`'s "VPS operations" section — the persistent clone itself
is provisioned and owned as `root`). Splitting these two units onto a
separate, narrower system user would need re-provisioning the checkout's own
ownership without affecting every other root-run VPS unit that reads/writes
the same tree — out of scope here; least-privilege for this feature instead
comes from bounding *credentials*, not the OS user (see
[Least-privilege credentials](#least-privilege-credentials)).

### Least-privilege credentials

Only one genuinely new secret exists for this feature: `OPS_STATUS_TOKEN`,
the HTTP Basic password gating the status page (see
`deploy/systemd/ops-status.env.example`). It is VPS-local, unrelated to any
other credential in this repo, and grants nothing beyond read access to the
already-read-only status page — generate it with `openssl rand -hex 32` and
never commit it.

Nothing else on the VPS side needed a new or broadened credential:

- **GitHub** (`scripts/collect_github_status.py`): shells out to the `gh`
  CLI, reusing whatever `gh auth` session already exists on the
  VPS — no separate token, and no new scope requested.
- **Oracle** (`scripts/collect_oracle_status.py`): reads a heartbeat
  relayed through GitHub Actions run logs. The VPS never holds an Oracle
  credential of any kind, and specifically never the Oracle SSH private key
  — a compromised VPS gains nothing toward Oracle.
- **R2** (`scripts/collect_r2_status.py`): same relay pattern as Oracle —
  storage metrics are aggregated on Oracle (where the R2 credentials
  already live) and only the aggregated numbers are relayed through GitHub.
  The VPS never holds an R2/AWS credential.

The optional `OPS_ALERT_PING_URL` ([Notification endpoint](#notification-endpoint))
is the only other secret-shaped value this feature can introduce, and only if
an operator chooses to configure real notification delivery.

### Install

```bash
# 1. Status page token (required — the page fails closed without it):
sudo install -m 600 -o root -g root /dev/null /etc/transit/ops-status.env
echo "OPS_STATUS_TOKEN=$(openssl rand -hex 32)" | sudo tee /etc/transit/ops-status.env

# 2. Alerting overrides (optional — see ops-alerts.env.example):
sudo install -m 600 -o root -g root /dev/null /etc/transit/ops-alerts.env

# 3. Install the units:
sudo cp deploy/systemd/ops-status.service deploy/systemd/ops-alerts.service \
     deploy/systemd/ops-alerts.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ops-status.service ops-alerts.timer

# 4. Log rotation:
sudo cp deploy/logrotate/ops-monitoring /etc/logrotate.d/ops-monitoring
sudo logrotate -d /etc/logrotate.d/ops-monitoring   # dry run, confirm no errors
```

Each unit file's own header comment covers the file-specific details
(paths, exact env var names); this doc only sequences them.

### Restart limits

`ops-status.service` sets `StartLimitIntervalSec=300`/`StartLimitBurst=6`
alongside its existing `Restart=on-failure`/`RestartSec=5`: six crashes
within five minutes stops systemd from retrying further (`systemctl status`
then shows a plain `failed` instead of an endless restart cycle chewing CPU
on, e.g., a bad `EnvironmentFile` or the port already in use elsewhere).

`ops-alerts.service` deliberately has no such limit — see the comment in
that file. It is a `Type=oneshot` unit invoked fresh by the timer every 5
minutes, and exit code 1 is its *expected*, correct outcome for as long as a
real anomaly is ongoing. A start limit here would eventually stop the timer
from being able to start new polls at all mid-incident, silencing the one
thing meant to keep firing throughout it — worse than the crash-loop such a
limit would otherwise guard against.

### Notification endpoint

`scripts/ops_alerts.py` can forward every poll's outcome to an external
endpoint via `OPS_ALERT_PING_URL`, reusing the same healthchecks.io-style
convention `oracle_cloud/v3/bin/alert-lib.sh` already uses on the Oracle
collector side: a bare ping to the configured URL means "nothing is bad right
now", a ping to `<url>/fail` (carrying the rendered alert text, or a summary of
what is still bad, as the POST body) means "something is bad". Both follow the
current health, so a poll inside the dedup window during an outage still
sends `/fail`. To set it up:

1. Create a check at a healthchecks.io-compatible provider (or point the
   variable at any endpoint that accepts a plain POST body).
2. Set `OPS_ALERT_PING_URL=<that url>` in `/etc/transit/ops-alerts.env`
   (mode 600, **not committed** — the URL itself is a bearer secret; anyone
   holding it can POST a false all-clear).
3. `sudo systemctl restart ops-alerts.timer` to pick it up.

Leaving the variable unset is fully supported: delivery is skipped and the
existing systemd exit-code signal (`systemctl --failed`, journald) is
unchanged either way — see `scripts/ops_alerts.py`'s module docstring for
the exact delivery/no-op contract, and
`tests/unit/test_ops_alerts.py`'s "ping delivery" section for the behavior
under test.

### Smoke check

`scripts/ops_smoke_check.py` verifies the three collectors (`github`,
`oracle_crawler`, `r2`) are wired correctly — not that the
underlying systems they observe are currently healthy. Run it right after
install, and again after any rollback, before trusting the deployed state:

```bash
poetry run python3 scripts/ops_smoke_check.py
```

Exit 0 means all three components were returned by
`scripts/ops_status_page.collect_all` and every one validates against the
shared `scripts/ops_status.py` contract — `unknown` is an expected state
right after a fresh install and does not fail the check on its own. A
`collector_error` on one component (e.g. `gh` not authenticated yet, a cache
path that doesn't exist yet) is printed as a `WARN` line, not a failure — fix
it and re-run to confirm it clears, or leave it if it is expected on this box
(e.g. no `gh` auth configured on a throwaway host). Exit 1 means the wiring
itself is broken: a missing component, an unexpected one, or a document that
fails contract validation.

### Rollback

Both units are ordinary, idempotent installs — rolling back means reversing
the [Install](#install) steps:

```bash
sudo systemctl disable --now ops-status.service ops-alerts.timer
sudo rm -f /etc/systemd/system/ops-status.service \
           /etc/systemd/system/ops-alerts.service \
           /etc/systemd/system/ops-alerts.timer
sudo systemctl daemon-reload
sudo rm -f /etc/logrotate.d/ops-monitoring
```

This does not touch `/etc/transit/ops-status.env` or
`/etc/transit/ops-alerts.env` (the secrets are left in place, so a
subsequent re-install does not need a new token) or the persisted alert
history at `/root/.ops-alert-state.json` (safe to leave — the next install's
first poll reads it as ordinary prior state, not something requiring a
clean slate). Delete either by hand only if a token itself needs rotating or
a corrupted state file needs discarding.

After rolling back, run the [smoke check](#smoke-check) against the
*previous* deployed checkout to confirm the three collectors still work there,
and `journalctl -u ops-status.service -u ops-alerts.service --since "-10min"`
to confirm no stray process from the rolled-back units is still running.

To roll back to a specific previous commit rather than removing the units
entirely, check out that commit in the deployed checkout and skip straight
to re-running the smoke check — the unit files themselves rarely need
reinstalling unless the rollback target predates them.

### CI on an ops-monitoring PR

Nothing here is special: this hub follows the repo-wide CI rule in
`AGENTS.md`'s "Git and pull requests" section, and `transit-app-gotchas`'s
"Git" section owns how a push decides whether CI runs.

```bash
# What the gate reads. An EMPTY rollup means no run was triggered, not a pass.
gh pr view <number> --json statusCheckRollup
```

## Data retention

This table is the one statement of how long each store keeps data. Every
pruning script and env var below cites it. Change a horizon here and in its
enforcer together.

| Store | Horizon | Enforced by | Setting |
|---|---|---|---|
| R2 `rt/<id>/` (raw GTFS-RT archives) | 1,825 days | `oracle_cloud/v3/bin/prune-r2.sh` | `R2_RT_RETENTION_DAYS` |
| R2 `static/<id>/` (GTFS static zips) | 3,650 days; each agency's current timetable is always kept | `prune-r2.sh` | `R2_STATIC_RETENTION_DAYS` |
| R2 `vp/<id>/` (VehiclePositions archives) | 180 days | `prune-r2.sh` | `R2_VP_RETENTION_DAYS` |
| Collector spool on Oracle (local copies of the above) | RT and VP 90 days, static 365 days; most files go sooner, once R2 confirms its copy | `oracle_cloud/v3/bin/prune.sh`, `spool-cleanup.sh` | `RETENTION_DAYS`, `STATIC_RETENTION_DAYS` |
| ClickHouse `updates`, production | every day while the prune is off (the default). With it on, 400 days, dropped in whole UTC months, and never a month whose dates are not all aggregated (below) | `gtfs_pipeline.py prune-updates` (`pipeline/retention.py`) | `--days` (default 400, constant `UPDATES_RETENTION_DAYS`); switch `updates_prune_enabled` |
| ClickHouse `updates_live` | 3 days | the table's TTL (`db/clickhouse/schema.sql`) | none |
| ClickHouse `updates_filed` (refiled rows) | follows `updates`: the dates it still holds | `pipeline/refiled.py`: whatever rewrites `updates` rows writes the affected dates off first (`rows_rewritten`), and their rows go at the agency's next analyze | none |
| ClickHouse `updates_filed_dates` | indefinite; one small row per write or write-off of a date | nothing | none |
| ClickHouse `updates`, VPS ML replica | every day synced, until the disk needs room | trimmed by hand (`docs/features/ml-forecast.md`, "Trimming it") | none |
| Postgres `agg_*`, except the one below | indefinite; analyze never rebuilds a date before the agency's retention floor (below) | nothing prunes them | none |
| Postgres `agg_route_forecast_ml` (published ML forecasts) | 14 days past each service date | `pipeline/ml_forecast_ingest.py`, on each forecast ingest (constant `FORECAST_ML_RETENTION_DAYS`) | none |
| ClickHouse aggregates (`pipeline.ch_aggregates.COPIED_TABLES` and `INTERNAL_TABLES`) | indefinite, as `agg_*` | nothing prunes them | none |

The privacy policy's periods for personal data and logs are in
`pipeline/retention.py`, which the API enforces daily.

### Why these horizons

- **R2 raw RT and static** keep years because R2 is the source everything else
  is rebuilt from. Production `updates` is rebuilt from it by catch-up, the ML
  replica replays it, and it is the open dataset's source. A static zip
  outlives the realtime days it governs because a replay has to load each
  timetable version before those days.
- **R2 VehiclePositions** are collected to check the feeds' predicted delays
  against observed passages ([prediction validation](features/prediction-validation.md)).
  180 days covers a validation and a rerun of it, and they carry vehicle
  descriptors, so each day is kept no longer than that. A value basis built
  from observed passages could reach back only that far, so building one is
  when to revisit this horizon.
- **Production `updates`** keeps 400 days once the prune is on, because a
  report's widest range is a year, plus a margin. Older days can be replayed
  from R2, and the aggregates built from them are kept indefinitely.
- **`agg_*` and the ClickHouse aggregates** are small and are what every page
  reads, so they keep all history. analyze rebuilds the ClickHouse ones from the
  same scopes as `agg_*` and copies them into Postgres.
- **ML forecasts** in Postgres fill forecast cells for the days ahead, and a
  forecast for a day long past serves nothing there, so they keep two weeks.
- **The VPS replica** is disposable and rebuilt from R2, so its disk decides.
  A replay can bring back only what R2 still holds.

### The retention floor and the `updates` prune

Each agency has a **retention floor**, always the first day of a month.
`pipeline.retention.retention_floor` says why every date before it is final
and where the floor lies. For an operator, that means:

- No analyze, incremental or full, purges or rebuilds the aggregates of those
  dates, in Postgres, in the ClickHouse aggregates or in the feed-quality
  scorecard.
- A method or builder change rebuilds only the dates from the floor on, so
  older aggregates keep the method they were built under. Each drop records
  the method in force (`updates_pruned_months.method_version`), and a report
  or export whose period reaches dates before the floor names that method in
  its stamp. Its text notes those dates only when their method is not the
  current one, or was not recorded.
- Rows that land below the floor later, from a backfill or a restamp, are never
  aggregated.
- A ClickHouse/Postgres disagreement before the floor is never repaired. A
  table moved to ClickHouse keeps its history before the floor in Postgres
  alone.
- `scripts/ch_agg_parity.py` skips its whole-history parity check for an agency
  with a floor, since its ledger no longer matches `updates` date for date.

The floor comes from `updates_pruned_months`, which only a real prune writes.
An agency with nothing dropped has no floor, and analyze behaves as it always
has. Turning the prune's switch off stops further drops but keeps every floor,
so the aggregates of the months already dropped stay.

`prune-updates` drops a UTC month of `updates` only when the whole month is
past the horizon and every agency with rows in it clears the holds
`pipeline.retention.plan_updates_prune` states. A drop raises those agencies'
floors to the first day of the month after the next one: dropping January
sets the floor at March 1st. February's aggregates are then final while
`updates` still holds its rows. The dry run names what holds each month. One
hold applies to the month as a whole and names no agency:

- readings that file under the day before the new floor can still arrive.
  That day's readings keep arriving until 08:00 JST on the floor date, and
  only a short `--days` horizon reaches such a month. This hold clears as
  time passes; analyzing does not clear it.

The others each name the agency that holds the month:

- an agency that `analyze_all` never visits, because it is soft-deleted or
  has no `agencies` row;
- service dates in the month without aggregates;
- dates up to and including the new floor whose ledger no longer matches
  `updates`;
- ClickHouse aggregates that disagree with their Postgres copies;
- a timetable or builder change analyze has not applied yet, or a date whose
  version in force moved since it was built.

Each of these clears once that agency is analyzed, except two, where an
operator decides whether to keep the agency's rows or delete them: an agency
`analyze_all` never visits, and dates without aggregates below an agency's
floor, where analyze never builds.

Once any agency has a floor, the migration runner treats the rebuildable
aggregates like every other table (`db.migrate.data_losing_tables`): no analyze
restores their rows below the floor. `migrate up`, which every deploy runs,
refuses a pending migration that deletes, truncates or drops such rows or
columns, adds a column analyze fills, or creates such a table, and applies
nothing. The owner names each version, with `--allow-destructive-up VERSION`
or `MIGRATE_ALLOW_DESTRUCTIVE_UP=V1,V2` in the environment of the deploy that
runs it. `migrate down` refuses such a down migration, marked or not, without
`--force-destructive`.

A live report never returns or caches an answer missing rows a drop took
mid-read. Each live read checks the floor before it scans, and again once
the report's last scan has ended (`pipeline.retained_reads`). A drop always
comes after its floor is recorded, so a report that sees the old floor on
the second check finished reading before any rows went. One that sees the
new floor past its start does not answer:

- A cached report, an Ask tool and the map's look for an undated route
  view's day check before they keep or return the answer. On a refusal they
  compute once more, so a window they derived starts at the new floor. A
  requested period that now starts before it is refused.
- A snapshot checks before it is stored.
- Any other API request checks before its response is sent, and is refused
  like any read before the floor.

A run that drops a month records the new floors, then waits
`pipeline.retention.LIVE_REQUEST_DRAIN_SECONDS` before the first drop. A
live report that checked the old floor nearly always finishes in that time,
so the refusal above stays rare; the wait does not decide correctness. It holds
the affected agencies' ingest locks for that wait, so an analyze or promotion
that meets it is turned away rather than queued: the standalone poller retries
its daily step later, a cron poke is recorded `skipped`, and the CLIs exit.
`prune-updates` likewise exits when the daily step holds the lock. Schedule it
clear of that step: the poller's, soon after 00:00 and 09:00 JST, or Railway's
00:05 JST poke. A run that drops nothing does not wait.

`migrate up` reads whether a floor exists once, before it applies anything,
so the first prune that ever records a floor must not overlap a deploy.

A run that fails part-way leaves a `retention` row in `pipeline_runs` with the
rows dropped so far. The months it did not reach stay in
`updates_pruned_months` with `dropped_at` empty. Their floor stands, and the
next run drops them under a new row. So an empty `dropped_at` means only that
the run which wrote the row did not confirm the drop; ClickHouse's
`system.parts` says whether `updates` still holds the month.

To turn it on in production, which runs the `standalone` Compose profile
(`docs/deploy-standalone.en.md`):

1. Upgrade to `main` at or past the commit that adds
   `pipeline/retained_reads.py` (`docs/deploy-standalone.en.md`, section 7).
   An older build already has the prune command but not the re-check that
   keeps a live read from answering over a month it is dropping.
2. Add `prune-updates` to the host's crontab, at an hour clear of the
   poller's daily steps and of the nightly backup. cron reads the host's time
   zone; on a host set to JST, for example:

   ```cron
   30 5 * * * cd /path/to/transit-app && PATH=/usr/local/bin:/usr/bin:/bin docker compose --profile standalone exec -T app python gtfs_pipeline.py prune-updates >>"$HOME/transit-prune.log" 2>&1
   ```

   The crontab leaves it out until this step adds it, so the switch alone
   never arms a drop.
3. Run `docker compose --profile standalone exec app python gtfs_pipeline.py
   prune-updates --dry-run`. It writes nothing, whatever the switch says. It
   lists each month past the horizon: the ones it would drop, with the floor
   each sets, and the ones it keeps, with the agency and date that keep each.
   Analyze any agency it names first.
4. Turn on `updates_prune_enabled` from `/admin/flags`, or set
   `UPDATES_PRUNE_ENABLED=true` in `.env` and run `docker compose --profile
   standalone up -d app`.
5. After the first run, check its `retention` row on the board, and that the
   run's rows in `updates_pruned_months` have `dropped_at` set.

On Railway instead, promote that commit to `production`, check that the
deployed ingest job runs no `ALTER TABLE updates DELETE` (a delete sets no
floor, so the next analyze purges the aggregates of the rows it removed), and
add `python gtfs_pipeline.py prune-updates` after `analyze_all` in that job
(`docs/deploy-railway.md`, step 4); the dry run, switch and check are the same.

A dropped month's rows come back only by a replay from R2. Its aggregates need
none.
