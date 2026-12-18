# Deploy to Railway

English | [日本語](deploy-railway.ja.md)

Railway runs the app and its two databases from this repository's images, with TLS and a domain, from your GitHub copy of the repository. Use it for a public URL without a host of your own. With a machine, run the `standalone` profile instead ([deploy-standalone.en.md](deploy-standalone.en.md)). Its poller does the daily work; here you schedule it.

## Before you start

- `railway.json` configures the app service: the Dockerfile builder, the `/health` healthcheck, and `python gtfs_pipeline.py schema-up` as the pre-deploy command, which migrates up and applies the ClickHouse schema.
- Point every service at the `production` branch, not `main`, under **Settings → Source → Branch**. A service watching `main` would deploy and migrate every merge untried. `production` moves only when a person promotes a commit ([step 7](#7-updates)).
- Postgres runs from `db/Dockerfile`, because the migrations need `postgis`, `vector` and `pg_trgm`.
- Add no public TCP proxy to either database, so they stay reachable only on the private network. Run one-off commands in `railway ssh --service app`; `railway run` runs on your machine.
- Railway starts a Dockerfile service without a shell: wrap a start command that uses variables or pipes in `/bin/sh -c '...'`.

## 1. Postgres

1. Create an empty project, then **+ New → GitHub Repo →** your repository, named `db`. Under **Settings → Build** set Root Directory `db`, Builder **Dockerfile**, Dockerfile Path `Dockerfile`.
2. **Variables**: `POSTGRES_USER=transit`, `POSTGRES_PASSWORD=<openssl rand -hex 24>`, `POSTGRES_DB=transit`, `PGDATA=/var/lib/postgresql/data/pgdata`.
3. Add a volume at `/var/lib/postgresql/data`, then deploy.

Without the volume, a redeploy wipes the database. `PGDATA` must be a directory inside the mount, since `initdb` refuses the mount itself.

## 2. ClickHouse

1. **+ New → Empty Service**, `clickhouse`, with the `clickhouse/clickhouse-server` image and tag that `compose.yml` pins.
2. **Variables**, read at first start: `CLICKHOUSE_USER=transit`, `CLICKHOUSE_PASSWORD=<openssl rand -hex 24>`, `CLICKHOUSE_DB=transit`.
3. Add a volume at `/var/lib/clickhouse`, then deploy.

## 3. The app

1. **+ New → GitHub Repo →** the same repository, named `app`.
2. **Variables**:

   ```
   DATABASE_URL=postgresql://transit:<POSTGRES_PASSWORD>@${{db.RAILWAY_PRIVATE_DOMAIN}}:5432/transit
   CLICKHOUSE_HOST=${{clickhouse.RAILWAY_PRIVATE_DOMAIN}}
   CLICKHOUSE_PORT=8123
   CLICKHOUSE_USER=transit
   CLICKHOUSE_PASSWORD=<CLICKHOUSE_PASSWORD>
   CLICKHOUSE_DATABASE=transit
   CLICKHOUSE_SECURE=false
   CRON_SECRET=<openssl rand -hex 32>
   SESSION_SIGNING_KEY=<openssl rand -hex 32>
   DEFAULT_ADMIN_USERNAME=<admin-name>
   DEFAULT_ADMIN_PASSWORD=<long-random-password>
   CORS_ORIGINS=
   ```

3. **Settings → Networking → Generate Domain** gives an `https://<name>.up.railway.app` address.
4. Deploy by promoting `main` to `production` ([step 7](#7-updates)).

- Keep the local admin set even with SSO. Any sign-in needs a real `SESSION_SIGNING_KEY`, or the app refuses to start. Google or GitHub sign-in takes all four client variables, `ADMIN_EMAILS` and `PUBLIC_BASE_URL`, and a partial set stops the app ([Operations ▸ Configuration](operations.md#configuration)). Register `https://<domain>/api/auth/{google,github}/callback` at each provider.
- The image assumes one proxy in front (`FORWARDED_HOPS=1`), which is Railway's edge. Set it to the proxy count if you add another.

For your own domain, add it under **Settings → Networking → Custom Domain** and create the CNAME record Railway shows. With SSO on, update `PUBLIC_BASE_URL` and the redirect URIs.

## 4. Load data

`migrate up` creates the schema only. Add an agency, with `--dry-run` first:

```bash
python gtfs_pipeline.py add_agency \
  --feed-url 'https://example.test/trip_updates.pb' --static-url 'https://example.test/gtfs.zip'
```

[deploy-standalone.en.md, section 3](deploy-standalone.en.md#3-add-an-agency) explains the verdicts. Data then arrives through the daily poke; `python gtfs_pipeline.py ingest_live` takes a first sample.

`ingest` and `ingest_live` refuse an agency with no timetable (exit 78). Load one from the admin Agencies page or with `refresh-static --agency-id <id>`, or load a zip you already have with `load_static <zip-or-dir> --agency-id <id>`.

## 5. Schedule the daily poke

`POST /internal/cron/ingest` polls each agency's feed, promotes every closed JST day from `updates_live` into `updates`, and runs analyze. `updates_live` drops a day after three days, so an unpromoted day is lost. Nothing in the app calls the endpoint; confirm a scheduler does.

Poke at least twice a day: soon after JST midnight, and once between 07:00 and 20:00 agency time, the only window that renews each agency's [RT field-coverage verdict](features/admin-control-room.md#rt-field-coverage-verdicts). Without one some reports go blank.

One Railway cron service does both. Create it from the same repository with **Cron Schedule** `5 1,15 * * *` (00:05 and 10:05 JST; Railway reads UTC), the variables `APP_URL` and `CRON_SECRET`, and this start command (the image has no `curl`):

```bash
python -c "import os, urllib.request as u; u.urlopen(u.Request(os.environ['APP_URL'] + '/internal/cron/ingest', method='POST', headers={'X-Cron-Secret': os.environ['CRON_SECRET']}), timeout=60)"
```

The endpoint answers 202 at once. A 401 means `X-Cron-Secret` differs from `CRON_SECRET`; a 503 means it is unset. Without a collector these pokes are the only realtime data.

## 6. If a collector archives your feeds to R2

A collector ([runbook](ops-monitoring-deploy.md)) files each day's polls in an S3-compatible bucket. It adds two things.

**Streaming.** Set `COLLECTOR_INGEST_SECRET` on `app` and the collector, and point the collector at `https://<your-app>/internal/collector`.

**The archive ingest.** A scheduled service, run after the collector's daily upload, replaces each promoted day with its complete archive. It needs the app's `DATABASE_URL` and `CLICKHOUSE_*`, the `OBJECT_STORE_*` bucket variables with a read-only key, and a bucket client such as the `aws` CLI, which the app image lacks. For each agency it:

1. syncs the last two UTC days' `rt/<id>/<YYYYMMDD>.tar.gz` into one folder, because `ingest` replaces a promoted day only when the folder holds both its UTC archives;
2. runs `python gtfs_pipeline.py ingest <folder> --agency-id <id>`, retrying after a pause on exit 75.

After all agencies it runs `python gtfs_pipeline.py analyze_all` once, and the job exits nonzero if any step failed.

- Exit 75 means the ingest lock was busy or a day is unsettled. If retries run out, the day is counted twice until a later ingest settles it.
- Exit 78 means no timetable: load one ([step 4](#4-load-data)) and ingest again by hand.

A backlog spanning a timetable change needs [`scripts/catch_up_from_r2.py`](operations.md#history) instead. With the `updates` prune on, add `prune-updates` after `analyze_all`. Set no lifecycle rule on the archive bucket: it is the only complete history, and `prune-r2.sh` already bounds it at the [retention horizons](ops-monitoring-deploy.md#data-retention).

## 7. Updates

A push to `main` deploys nothing. Promote a reviewed `main` commit to `production`:

```bash
git fetch origin --tags
git diff "$(git describe --tags --match 'deploy-*' --abbrev=0 origin/main)"..origin/main

PROMOTION=$(git commit-tree 'origin/main^{tree}' -p origin/production -p origin/main \
  -m "Promote main to production")
git push origin "$PROMOTION:production"
TAG="deploy-$(date -u +%Y-%m-%dT%H%M%SZ)"
git tag "$TAG" origin/main
git push origin "$TAG"
```

The push triggers the deploy; tag only after it succeeds.

- The promotion is its own commit with two parents. Pushing `origin/main` directly is refused, and a squash breaks the next promotion.
- The first time, with no `production` branch or `deploy-*` tag yet, skip the diff and create the branch with `git push origin origin/main:production`.

Two cases need care:

- **New index on a large table.** Before deploying, run `psql "$DATABASE_URL" -f scripts/prebuild_indexes_concurrently.sql` over the private network ([why](../db/migrations/README.md)).
- **A migration that loses data.** With a retention floor set, the deploy fails safely. Set `MIGRATE_ALLOW_DESTRUCTIVE_UP=<version>` on `app` for that deploy, then remove it.

## 8. Backups

Run a scheduled service with `DATABASE_URL` that pipes `pg_dump "$DATABASE_URL" | gzip` into `aws s3 cp -` (with `set -o pipefail`) to a separate backup bucket. Its key can write, and its lifecycle rule expires old dumps (`BACKUP_STORE_*` in `.env.example`). The image needs `aws` and `pg_dump` 14 or newer. ClickHouse's `updates` can be rebuilt from the R2 archive.

## Troubleshooting

- **`/health` fails or the app refuses to start.** The deploy log names the cause, usually a `DATABASE_URL` not on `${{db.RAILWAY_PRIVATE_DOMAIN}}:5432` or a missing `SESSION_SIGNING_KEY`. `connection refused` to `db` can also mean its first boot has not finished.
- **A slow first boot, or `/health` timing out after a redeploy.** Check the deploy's `PUBLISH_IMAGE` and `CREATE_CONTAINER` timing first: a large image takes time to pull before the app starts.
- **Reports stop at some day.** The poke did not run after JST midnight. Check the cron service's runs.
