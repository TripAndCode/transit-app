# Deploy to Railway

English | [日本語](deploy-railway.ja.md)

> **Production runs the `standalone` Compose profile on one host**
> ([deploy-standalone.en.md](deploy-standalone.en.md), 日本語:
> [deploy-standalone.md](deploy-standalone.md)), which also covers its
> upgrades, their cadence, backups and starting from the R2 archive. Railway
> is the fallback when a public URL is needed and no host is available.

Lowest-effort path: Railway runs your **existing Docker images** — the app
(`Dockerfile`, with the SPA baked in) and the custom PostGIS+pgvector DB
(`db/Dockerfile`) — on private networking, with free TLS and a managed
domain. No box to harden, no Caddy, no SSH.

**Point every Railway service at the `production` branch, not `main`.**
An agent session may squash-merge a reviewed PR into `main` with no separate
human go-ahead (AGENTS.md, "Git and pull requests"). A service watching
`main` would deploy each of those merges, and run its `preDeployCommand`
migrations, before anyone had tried it in a real deploy. `main` is the
integration branch; `production` moves only when a person promotes a
merged commit to it (step 6). That promotion is the last human checkpoint
before a deploy, and its push is what triggers one.

Cost: usage-based, in exchange for zero server ops and git-push deploys —
pick this if you'd rather not manage a Linux box yourself.

> **Why not a managed Postgres add-on?** Migration `0001` does
> `CREATE EXTENSION postgis / vector`, and `0012` adds `pg_trgm`. Not every
> managed PG offering supports all three. Running our own `db/Dockerfile` on
> Railway keeps app + DB on one usage bill and sidesteps any "does the
> platform have my extension" question entirely.

---

## 0. Prereqs

- A [Railway](https://railway.com) account (the Hobby plan covers this).
- The repo pushed to GitHub.
- `railway.json` (in repo root) — pins the app service to the Dockerfile
  builder, the `/health` healthcheck, and runs `gtfs_pipeline.py schema-up`
  (`migrate up`, then the ClickHouse schema) as a
  **pre-deploy command** before every release. Railway's equivalent of
  Fly's `release_command`; `migrate up` is idempotent (tracked in
  `schema_migrations`), so re-running is a no-op. Once the `updates` prune has
  set a retention floor, `migrate up` refuses a pending migration that loses
  aggregate rows below it, and the deploy fails before anything is applied.
  To let one through, set `MIGRATE_ALLOW_DESTRUCTIVE_UP=<version>[,<version>]`
  on the service for that release, and remove it afterwards (see
  `docs/ops-monitoring-deploy.md`, "The retention floor and the `updates`
  prune"). The step then records the release for the admin Ops page, naming
  the commit Railway sets in `RAILWAY_GIT_COMMIT_SHA` on a deploy from
  GitHub.
- Optional CLI: `npm i -g @railway/cli` then `railway login`. The steps
  below are dashboard-driven; the CLI is only needed for `railway run`
  one-offs (migrations from your Mac, ad-hoc psql).

---

## 1. Create the project + the database service

Two services in one project. Do the **DB first** so its private hostname
exists when you wire the app.

1. New Project → **Empty Project**.
2. **+ New → GitHub Repo → your `transit-app`**. Name this service `db`.
3. `db` service → **Settings → Source → Branch**: change it from the
   default (`main`) to **`production`**. Do this for every service in this
   guide (`db`, `app`, `ingest`) — see the note above on why.
4. `db` service → **Settings → Build**:
   - Root Directory: `db`
   - Builder: **Dockerfile**
   - Dockerfile Path: `Dockerfile`

   The root directory is what makes the build context `db/`, matching every
   other caller. The Dockerfile copies its extension gate from alongside
   itself, so a context rooted at the repository instead cannot resolve it and
   the build fails on the COPY.
5. `db` → **Variables** (these feed the `postgres` image `db/Dockerfile` builds on):
   ```
   POSTGRES_USER=transit
   POSTGRES_PASSWORD=<openssl rand -hex 24>
   POSTGRES_DB=transit
   PGDATA=/var/lib/postgresql/data/pgdata
   ```
   `PGDATA` must be a subdirectory of the volume mount below, not the mount
   path itself: Railway's block-storage volumes arrive pre-populated with a
   `lost+found` directory, and `initdb` refuses to treat a non-empty
   directory as fresh — every first boot crash-loops on `initdb: error:
   directory "/var/lib/postgresql/data" exists but is not empty` without
   this.
6. `db` → **Settings → Volumes → + Volume**, mount path:
   ```
   /var/lib/postgresql/data
   ```
   **Without this the database is wiped on every redeploy.** This is the
   one stateful piece of the whole deploy.
7. Deploy `db`. Wait until it's running.

> Postgres is reachable **only** on the private network. Don't add a public
> TCP proxy to it — the app talks to it internally, same as the compose
> `db` service. Reference it from other services as `${{db.RAILWAY_PRIVATE_DOMAIN}}`
> (Railway's own variable-interpolation syntax) rather than a hardcoded
> `db.railway.internal` name — the exact hostname is Railway's implementation
> detail, and the reference stays correct if that ever changes; step 1b's
> `clickhouse` service uses the same convention. The daily ingest + backup
> jobs (steps 4 and 7) also run **inside** the project, so nothing external
> ever needs to reach the DB.

---

## 1b. Create the ClickHouse service

Raw GTFS-RT `updates` lives in ClickHouse, not Postgres (see AGENTS.md ▸
Architecture pointers) — `db` above only covers the OLTP/aggregate/pgvector
side. Unlike `db`, ClickHouse needs no custom extensions, so this service
deploys straight from the official image: no Dockerfile, no repo checkout.

1. **+ New → Empty Service**. Name it `clickhouse`.
2. `clickhouse` → **Settings → Source → Source Image**: set it to the
   `clickhouse/clickhouse-server` image and tag that `compose.yml` pins, so
   dev and production run identical ClickHouse behavior.
3. `clickhouse` → **Variables** (the official image's own bootstrap vars,
   read once on first start):
   ```
   CLICKHOUSE_USER=transit
   CLICKHOUSE_PASSWORD=<openssl rand -hex 24>
   CLICKHOUSE_DB=transit
   ```
4. `clickhouse` → **Settings → Volumes → + Volume**, mount path:
   ```
   /var/lib/clickhouse
   ```
   Same reason as `db`'s volume: without it, every redeploy starts from an
   empty `updates` table.
5. Deploy `clickhouse`. Wait until it's running.

> Like `db`, ClickHouse is reachable **only** on the private network — no
> TCP proxy, no public port. Reference it from other services as
> `${{clickhouse.RAILWAY_PRIVATE_DOMAIN}}`, Railway's own variable-
> interpolation syntax, rather than hardcoding a `.railway.internal` name:
> the exact hostname is Railway's implementation detail, and the reference
> stays correct if that ever changes. `app`'s pre-deploy command (step 2.3)
> applies the ClickHouse schema the same way `migrate up` applies Postgres's,
> so there's no separate manual bootstrap step here beyond this service
> existing and being reachable.

---

## 2. Create the app service

1. **+ New → GitHub Repo → the same `transit-app`**. Name it `app`.
2. `app` → **Settings → Source → Branch**: change it from the default
   (`main`) to **`production`** (see "Point every Railway service at the `production` branch" above).
3. Railway auto-detects `railway.json` → Dockerfile builder + `/health`
   healthcheck + the pre-deploy command (applies Postgres migrations, then
   the ClickHouse schema from step 1b). Nothing to configure.
4. `app` → **Variables**:
   ```
   DATABASE_URL=postgresql://transit:<the POSTGRES_PASSWORD from step 1.5>@${{db.RAILWAY_PRIVATE_DOMAIN}}:5432/transit
   CLICKHOUSE_HOST=${{clickhouse.RAILWAY_PRIVATE_DOMAIN}}
   CLICKHOUSE_PORT=8123
   CLICKHOUSE_USER=transit
   CLICKHOUSE_PASSWORD=<the CLICKHOUSE_PASSWORD from step 1b.3>
   CLICKHOUSE_DATABASE=transit
   CLICKHOUSE_SECURE=false                 # private network, no TLS needed internally
   GEMINI_API_KEY=...
   CRON_SECRET=<openssl rand -hex 32>      # gates POST /internal/cron/ingest, required daily (step 4)
   CHAT_PROVIDERS=gemini                    # add ",openai" (and set OPENAI_API_KEY) for a paid fallback rung
   CORS_ORIGINS=                           # leave EMPTY — SPA + API are same-origin
   ```
   - `PORT` is injected by Railway automatically; the Dockerfile's
     `--port ${PORT:-8000}` honours it. Don't set it yourself.
   - Any sign-in method, SSO or the local admin below, needs
     `SESSION_SIGNING_KEY=<openssl rand -hex 32>`. Startup refuses to boot
     with sign-in on while it is unset or the dev default.
   - SSO is optional. To enable it, also set all four
     `GOOGLE_/GITHUB_CLIENT_ID/SECRET`, `ADMIN_EMAILS`, and
     `PUBLIC_BASE_URL=https://<your-railway-domain>` (a *partial* set of the
     four client variables is rejected at startup). Add the
     `https://<domain>/api/auth/{google,github}/callback` redirect URIs at
     the provider. See [Operations ▸ Configuration](operations.md#configuration).
   - `DEFAULT_ADMIN_USERNAME`/`DEFAULT_ADMIN_PASSWORD` are an optional
     break-glass local-admin login, independent of SSO but not of
     `SESSION_SIGNING_KEY` — see
     [Operations ▸ Configuration](operations.md#configuration). Never set `DEFAULT_ADMIN_USERNAME` to a real SSO user's
     email; rotate the password by editing the Railway variable and
     redeploying.
   - `OPS_STATUS_REPO` (see [Operations ▸ Configuration](operations.md#configuration)) is not needed here
     unless this service's own checkout path differs from the collectors'
     default — leaving it unset just means the admin board's `github`
     collector tile reads "unknown".
5. `app` → **Settings → Networking → Generate Domain**. Railway issues
   `https://<something>.up.railway.app` with TLS. Copy it — that's
   `PUBLIC_BASE_URL` for SSO and the base of `COLLECTOR_INGEST_URL` (step 4).
6. First deploy: promote `main` to `production` now (see the "Updates"
   section below) to actually trigger it. The pre-deploy `migrate up` runs
   first; watch **Deploy Logs** for its `Applied N migration(s).` line (see
   `db/migrations/README.md` for how migrations are numbered — the count
   grows over time, so no specific range is quoted here), then the uvicorn
   boot line.

Smoke test:

```bash
curl -fsS https://<your>.up.railway.app/health      # → 200
```

Open the domain in a browser — SPA loads. Tabs are empty until data lands
(next step), and Ask works once `GEMINI_API_KEY`/`OPENAI_API_KEY` is valid.

---

## 3. Load data

`migrate up` only creates the schema; the DB is empty until you ingest.

**Production data path — the live path, promoted daily.** The Oracle Cloud
VM keeps collecting GTFS-RT (every 30–60 s, set per agency in the
collector's `etc/agencies.tsv`) and streams polls to `app`, which stores them in
`updates_live` (step 4, "Continuous freshness"). The cron poke
(step 4) promotes each closed JST day into `updates` and runs `analyze`, so
until the day's archive replaces it, history holds the polls the collector
pushes, one every `COLLECTOR_INGEST_INTERVAL_SEC`. Without streaming it holds only the one
`ingest_live` sample each poke takes. Oracle also rolls per-day, per-agency
archive zips and uploads them once a day to S3-compatible object storage
(Cloudflare R2 or AWS S3). The **daily Railway scheduled job** (step 4) pulls
them over HTTPS and runs `ingest → analyze_all` into the private
`clickhouse` and `db` services. It replaces a day the live path promoted
once it holds the day's complete archive (`pipeline/archive_replace.py`).
The DB is never exposed and Oracle never accepts inbound connections.

To kick the first load by hand, from your Mac through the app service so it
executes on the private network, load the agency's timetable (below), then run
the same commands the daily job runs:

```bash
railway run --service app python gtfs_pipeline.py refresh-static --agency-id <id>
railway run --service app python gtfs_pipeline.py ingest <zips-dir> --agency-id <id>
railway run --service app python gtfs_pipeline.py analyze_all
```

Or just let the daily job (next step) do the first tick.

**Live fetch (no Oracle).** `ingest_live` HTTP-GETs each agency's `feed_url`
into `updates_live`. It samples the live feed once per call, so it needs no
Oracle and no bucket, but a day sampled this way is only as dense as the
calls. A sample reaches history and `agg_*` only when the cron poke (step 4)
promotes its day after JST midnight:

```bash
railway run --service app python gtfs_pipeline.py ingest_live
```

Static GTFS (stop names, route polylines, and the schedule a `static_join`
agency's realtime rows join to) is not loaded by `ingest` or `ingest_live`, and
both refuse a `static_join` agency with none loaded, before reading or fetching
anything (exit 78; `REQUIRES_STATIC_TIMETABLE` in
`pipeline/strategies/__init__.py`). `refresh-static` (above) fetches it from the
agency's configured source; to load a zip you already have instead:

```bash
railway run --service app python gtfs_pipeline.py load_static <zip-or-dir> --agency-id <id>
```

---

## 4. Wire the daily ingest job (Railway scheduled service)

> **Which object store? Use Cloudflare R2.** The pattern is write-once /
> read-once-a-day, cross-provider (Railway pulls from the bucket) — so the cost
> that matters is *egress*, and R2 charges **zero egress** (every daily pull and
> backup restore is free; S3 bills egress on every pull). It's S3-compatible,
> so the `aws s3` commands below work unchanged against its endpoint; storage is
> billed per GB-month, with a free tier that likely covers early use. Alternative:
> **Backblaze B2** (cheapest storage + egress-free to Cloudflare) if you end up
> retaining many months of raw archives. Avoid plain AWS S3 here (egress cost)
> and Wasabi (90-day minimum-storage charge). **Set no
> bucket lifecycle rule.** The bucket is the only complete history: the VPS ML
> replica replays it, and a lost `updates` day is rebuilt from it.
> `oracle_cloud/v3/bin/prune-r2.sh` bounds it at the horizons in the retention
> table (`docs/ops-monitoring-deploy.md`, "Data retention").

Production ingest runs **inside the project**, on the private network, so the
DB stays private (step 1). Add a third service that runs once a day and exits:

1. **+ New → GitHub Repo → the same `transit-app`**. Name it `ingest`.
2. `ingest` → **Settings → Source → Branch**: change it from the default
   (`main`) to **`production`** (see "Point every Railway service at the `production` branch" above).
3. `ingest` → **Settings → Build**: Dockerfile builder (same image as `app`).
4. `ingest` → **Settings → Deploy → Cron Schedule**: `0 18 * * *`
   (daily; pick an hour after Oracle finishes its upload).
5. `ingest` → **Settings → Deploy → Start Command** — pull the last two UTC
   days' realtime archives from object storage, then ingest and analyze.
   The collector uploads each agency's day as `rt/<id>/<YYYYMMDD>.tar.gz`.
   Sketch (adjust to your bucket client; the image needs an S3 client +
   `postgresql-client` added to the Dockerfile for this service):
   ```bash
   export AWS_ACCESS_KEY_ID="$OBJECT_STORE_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$OBJECT_STORE_SECRET_ACCESS_KEY"
   for id in $AGENCY_IDS; do
     aws s3 sync "s3://$OBJECT_STORE_BUCKET/rt/$id/" "/tmp/zips/$id" \
       --endpoint-url "$OBJECT_STORE_ENDPOINT" --exclude '*' \
       --include "$(date -u -d '2 days ago' +%Y%m%d).tar.gz" \
       --include "$(date -u -d yesterday +%Y%m%d).tar.gz"
   done
   for id in $AGENCY_IDS; do
     python gtfs_pipeline.py ingest "/tmp/zips/$id" --agency-id "$id"
   done
   python gtfs_pipeline.py analyze_all
   ```
   `python gtfs_pipeline.py prune-updates` joins this job, after `analyze_all`, only
   when an operator turns the prune on by the steps in
   `docs/ops-monitoring-deploy.md` ("Data retention"). It drops nothing unless
   `updates_prune_enabled` is on as well.
6. `ingest` → **Variables**: the same `DATABASE_URL` (private host) plus the
   same `CLICKHOUSE_*` variables as `app` (step 2.4),
   `OBJECT_STORE_ENDPOINT`, `OBJECT_STORE_BUCKET` and the bucket's read-only
   key pair `OBJECT_STORE_ACCESS_KEY_ID`/`OBJECT_STORE_SECRET_ACCESS_KEY`,
   and `AGENCY_IDS` (see `.env.example`).

> **This job writes closed JST days only.** An archive is named for a UTC
> day, so it runs to 09:00 JST the next day. `ingest` skips any file whose
> rows would land on a JST day that has not ended yet, and reads it on a
> later run once that day has closed. An archive reaches the bucket only
> after its UTC day ends, so pull the last two archived days, not just the
> newest one: a day the live-table promotion cron (below) promoted is
> replaced only once both of its UTC days' archives are in the folder
> (`pipeline/archive_replace.py` says what else that takes).

> **A `static_join` agency's timetable must be loaded before this job runs.**
> `ingest` exits `EX_CONFIG` (78) for one with none loaded, having read none
> of its files. The sketch has no `set -e`, so the loop moves on and those
> days are not ingested; load the timetable (step 3), then pull and ingest
> them again.

> **A backlog spanning a timetable change needs `scripts/catch_up_from_r2.py`,
> not this loop.** `ingest` joins every row to the timetable loaded when it
> runs, so ingesting a week of archives at once joins the days before a
> timetable change to the timetable after it. The script plans the catch-up from
> the bucket for every agency: the days after its newest row, with each newer
> `static/<id>/gtfs_static_YYYYMMDD.zip` loaded at the JST day it came into
> force, when R2's archives reach that day (a timetable past them waits for a
> later run; the script's docstring has the rule). It prints the plan (days,
> timetable loads, download size) and changes nothing without `--apply`; its
> docstring also has the refusals. It reads
> the same `OBJECT_STORE_*`, `DATABASE_URL` and `CLICKHOUSE_*` variables, and
> locally it is `make catch-up-from-r2`.

> **Lock contention in the sketch above is not free to ignore.** `ingest`
> exits `EX_TEMPFAIL` (75) if another ingest/analyze process holds
> `pipeline.locks`' advisory lock (e.g. this job overlapping a manual
> `POST /internal/cron/ingest` poke) — the sketch has no `set -e`, so a
> failed iteration is swallowed and the loop moves to the next `$id`
> automatically, same effect as `scripts/fetch_and_ingest.sh`'s explicit
> `continue` on exit 75. `ingest` also exits 75 when it could not leave a day
> with one source (`pipeline/archive_replace.py`); a retry over the same
> archives settles it. Once the retries run out, the day keeps both sources,
> and `analyze_all` counts it twice until a later ingest whose folder reaches
> it settles it. But unlike that script's local replay, this job's
> `/tmp/zips` is on **ephemeral** compute and the bucket pull is a
> **two-day window** (the two UTC days before the run) — a skipped
> agency's newer day is pulled once more by the next run, but its older day
> then leaves the window, and no later run of this job pulls it again. The
> archive stays in the bucket, so only a manual pull and `ingest` recovers
> it. Given exit 75 is the one failure in this loop that's known to be
> transient, add a short bounded retry around each `ingest`
> call (the archives are still local for the rest of this job's run)
> rather than relying on "next scheduled run" to recover it, e.g.:
> ```bash
> for id in $AGENCY_IDS; do
>   for attempt in 1 2 3; do
>     python gtfs_pipeline.py ingest "/tmp/zips/$id" --agency-id "$id" && break
>     code=$?
>     [ "$code" -eq 75 ] || { exit "$code"; }
>     sleep 60
>   done
> done
> ```

> **Required: the live-table promotion cron.** `updates_live` (today's and
> future observations) is never copied into `updates` (history, `agg_*`'s
> source) except by the sweep `POST /internal/cron/ingest` runs (the admin
> console's ingest runs and per-agency 再集計/まとめて更新 run it on demand),
> and ClickHouse's TTL drops
> each day out of `updates_live` 3 days after capture. If nothing pokes this
> endpoint, a day silently never becomes history. **Before deploying, confirm
> an external scheduler actually calls it** — this is not configured by the
> app itself. Poke it at least once daily after JST midnight, in addition to
> whatever sampling cadence it already runs on (next note);
> add a poke at 00:05 JST (`15:05` UTC) specifically to close the midnight
> gap promptly rather than waiting for the next regularly scheduled one.
> Each call is gated by `CRON_SECRET` via the `X-Cron-Secret` header and runs
> `ingest_live` → `promote_closed_days` → `analyze` per agency:
> ```bash
> curl -X POST "https://<api-host>/internal/cron/ingest" \
>   -H "X-Cron-Secret: $CRON_SECRET"
> ```
> Cron expression for the 00:05 JST poke: `5 15 * * *` (UTC).
>
> **Required: one poke in service hours.** The same sweep renews each
> agency's RT field-coverage verdict before it lapses (see
> `docs/features/admin-control-room.md`, "RT field-coverage verdicts"). It
> probes only between 07:00 and 20:00 agency local time, so a deployment
> whose only poke is the 00:05 one never renews anything. When a verdict
> lapses, service delivered, dwell and running time, schedule realism and
> headway quality go blank for that agency. Add a daily poke in the late
> morning, e.g. 10:00 JST: `0 1 * * *` (UTC). A deployment that already
> pokes through the day needs nothing more. The renewal can also run on its
> own schedule as `python gtfs_pipeline.py reprobe_rt_coverage`, which exits
> 1 when an agency's probe closes `error` (the feed could not be fetched, was
> not a GTFS-RT feed, or the verdict could not be written).
>
> **Without collector streaming.** This same endpoint is then the only way RT
> data reaches `updates_live`, so poke it on a shorter interval. Each poke
> takes one `ingest_live` sample, and those samples are all the history a day
> gets: promotion claims each day before its archive could be ingested. Stream
> from the collector (next note) for dense history.

> **Continuous freshness (optional, replaces the daily batch's RT lag).**
> Everything above lands RT data once a day. If the Oracle collector VM is
> already running, its pollers can stream every successful protobuf poll
> straight into `app`'s ClickHouse instead — see `docs/ops-monitoring-deploy.md`
> ▸ "Pushing to the app" for the exact
> `COLLECTOR_INGEST_URL`/`COLLECTOR_INGEST_SECRET` wiring. Set
> `COLLECTOR_INGEST_URL` to `app`'s public domain (step 2.5) plus
> `/internal/collector`, generate a shared `COLLECTOR_INGEST_SECRET` on both
> Oracle and `app`, and restart the Oracle poller units. The cron poke
> (above) then promotes each closed JST day from what the collector pushed,
> one poll every `COLLECTOR_INGEST_INTERVAL_SEC` (default 300 s), until the
> daily batch job above replaces it with its archive, which holds every poll.

---

## 5. Custom domain (optional)

1. Buy a domain.
2. Railway `app` → **Settings → Networking → Custom Domain** → enter it.
3. Add the CNAME Railway shows you at your registrar. TLS issues
   automatically once DNS resolves.
4. If SSO is on, set `PUBLIC_BASE_URL=https://<your-domain>` in app
   Variables and add the new callback URIs at Google/GitHub. (The ingest job
   talks to the DB on the private network, so a domain change doesn't touch
   it.)

---

## 6. Updates — promote `main` to `production`

Pushing to `main` does **not** deploy anything — every Railway service
watches `production` (step 1.3 / 2.2 / 4.2 above). A deploy only happens
when you deliberately promote a reviewed `main` commit:

```bash
# 1. Review what's new since the last promotion.
git fetch origin --tags
git diff "$(git describe --tags --match 'deploy-*' --abbrev=0 origin/main)"..origin/main

# 2. If it looks good, promote — this push is what actually triggers the
#    Railway deploy. Tag only once it succeeds: the tag is the durable
#    "reviewed up to here" marker step 1 diffs from.
PROMOTION=$(git commit-tree 'origin/main^{tree}' -p origin/production -p origin/main \
  -m "Promote main to production")
git push origin "$PROMOTION:production"
TAG="deploy-$(date -u +%Y-%m-%dT%H%M%SZ)"
git tag "$TAG" origin/main
git push origin "$TAG"
```

The promotion is a commit of its own, with `main`'s tree and two parents,
`production` and `main`. Pushing `origin/main` to `production` directly is
refused: `production` already holds earlier promotion commits that `main`
does not. With `main` as a parent, the next promotion starts from the
commit promoted last. Never squash a promotion: a squash leaves
`production` with one parent, an older `main` commit, and the next
promotion then reports conflicts on files neither side changed.

(First-ever promotion: there's no prior `deploy-*` tag yet, so skip the
`git diff` step and review `main`'s history with `git log` before promoting.
With no `production` branch yet, `git push origin origin/main:production`
creates it.)

Before step 2, if the diff adds a migration that builds an index on a table
that already holds production data, pre-build it: `migrate up` builds indexes
inside a transaction that blocks writes to the table until the build
finishes. Run `scripts/prebuild_indexes_concurrently.sql` with `psql -f`
against the production database, over the same private route as step 7's
backups; it builds them `CONCURRENTLY` and skips any whose migration is
already applied. Check for invalid indexes afterwards as its header
describes.

Railway rebuilds from whatever `production` now points to, runs
`migrate up` (pre-deploy), then swaps in the new release once `/health`
passes. The `db` service only redeploys when `db/Dockerfile` itself
changed in that promotion; its volume persists across app deploys.

---

## 7. Backups

Railway has no built-in pg_dump scheduler, and the DB is private — so backups
run **inside the project** too, never over a public connection.

```bash
# one-off / manual, through the private network
railway run --service db pg_dump -U transit transit | gzip > transit-$(date +%F).sql.gz
```

For automation, add a fourth scheduled service (like the `ingest` one in
step 4) whose start command dumps and uploads to a backup bucket. It is not
the archive bucket: its key writes, where the archive's is read-only, and
the backup bucket's own lifecycle rule expires old dumps, where the archive
bucket has none (step 4). Give the service the `BACKUP_STORE_*` variables
`.env.example` names:

```bash
set -o pipefail  # a failed pg_dump must fail the job, not upload an empty dump
export AWS_ACCESS_KEY_ID="$BACKUP_STORE_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$BACKUP_STORE_SECRET_ACCESS_KEY"
pg_dump "$DATABASE_URL" | gzip | \
  aws s3 cp - "s3://$BACKUP_STORE_BUCKET/backups/transit-$(date -u +%F).sql.gz" \
  --endpoint-url "$BACKUP_STORE_ENDPOINT"
```

Skip entirely if it's only demo data.

---

## Troubleshooting

| Symptom | Check |
|---------|-------|
| DB empty after redeploy | Volume not mounted at `/var/lib/postgresql/data` on the `db` service (step 1.6). |
| App healthcheck failing | Deploy Logs — usually `DATABASE_URL` wrong (private host must resolve `${{db.RAILWAY_PRIVATE_DOMAIN}}`, port `5432`). |
| Ask answers "No AI provider is configured." | No provider key is set for any provider in `CHAT_PROVIDERS`; the app still runs, with LLM-backed Ask off. |
| `connection refused` to db | `db` service not finished its first boot, or you used the public domain instead of the private one. |
| Migrations didn't run | Confirm `railway.json` `preDeployCommand` is present and the service picked it up (Settings → Deploy). |
| `POST /internal/cron/ingest` returns 401 / 503 | 401: the caller's `X-Cron-Secret` header doesn't match `CRON_SECRET` in the `app` Variables. 503: `CRON_SECRET` is unset on `app`. |
| Slow first boot / `/health` timeout after a redeploy | Check the deploy's `PUBLISH_IMAGE`/`CREATE_CONTAINER` timing first — a large image takes real time to pull onto the runtime host before the process even starts, independent of anything the app itself does. |
| Nobody can sign in (Google/GitHub OAuth down) | Readers are unaffected: every reader page works signed out. To reach the admin pages, sign in at `/login` with the break-glass `DEFAULT_ADMIN_USERNAME`/`DEFAULT_ADMIN_PASSWORD` account. Keep those two variables set in production for exactly this. |
