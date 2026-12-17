# Deploy to Railway

English | [日本語](deploy-railway.ja.md)

Railway can run the app and its two databases from this repository's images,
with TLS and a domain. Use it when you need a public URL and have no host of
your own. If you have a machine, run the `standalone` profile on it instead
([deploy-standalone.en.md](deploy-standalone.en.md)). There a poller runs
the daily work by itself; on Railway you schedule it yourself.

This page sets up the app and its two databases, loads data, and schedules the
daily work.

## Before you start

- You need a Railway account and your copy of the repository on GitHub.
- `railway.json` in the repository root configures the app service:
  - the Dockerfile builder and the `/health` healthcheck;
  - `python gtfs_pipeline.py schema-up` as the pre-deploy command. It runs
    `migrate up`, applies the ClickHouse schema, and records the release for
    the admin ops page, with the commit Railway sets in
    `RAILWAY_GIT_COMMIT_SHA`. Running it again changes nothing.
- Point every service at the `production` branch, not `main`, under
  **Settings → Source → Branch**. An agent session may squash-merge a reviewed
  PR into `main` without a separate human go-ahead (AGENTS.md, "Git and pull
  requests"). A service watching `main` would deploy, and migrate, each of
  those merges before anyone tried it. `production` moves only when a person
  promotes a merged commit to it ([step 7](#7-updates)). That promotion is the
  last human check before a deploy, and its push triggers the deploy.
- Postgres runs from `db/Dockerfile`, not a managed add-on. The migrations
  create the `postgis`, `vector` and `pg_trgm` extensions, and not every
  managed Postgres offers all three.
- The databases are reachable only on Railway's private network. Run one-off
  commands, such as `add_agency` below, in a shell inside the `app` container,
  for example with the Railway CLI's `railway ssh --service app`.
  `railway run` runs a command on your own machine, which cannot reach the
  private hosts.
- Railway runs the start command of a service built from a Dockerfile without
  a shell. A start command below that uses variables, pipes or loops needs one:
  commit it as a script in your repository and start it with `bash <script>`,
  or wrap it in `/bin/sh -c '...'`.

## 1. Postgres

1. Create an empty project.
2. **+ New → GitHub Repo →** your repository. Name the service `db`.
3. `db` → **Settings → Build**: Root Directory `db`, Builder **Dockerfile**,
   Dockerfile Path `Dockerfile`. The Dockerfile copies its extension check
   from its own directory, so the build context must be `db/`.
4. `db` → **Variables**:

   ```
   POSTGRES_USER=transit
   POSTGRES_PASSWORD=<openssl rand -hex 24>
   POSTGRES_DB=transit
   PGDATA=/var/lib/postgresql/data/pgdata
   ```

5. `db` → **Settings → Volumes → + Volume**, mounted at:

   ```
   /var/lib/postgresql/data
   ```

6. Deploy `db` and wait until it runs.

Without the volume, every redeploy wipes the database. `PGDATA` must be a
directory inside the mount, not the mount itself: a new volume already holds
`lost+found`, and `initdb` refuses a directory that is not empty.

Add no public TCP proxy. Other services reach the database as
`${{db.RAILWAY_PRIVATE_DOMAIN}}`, which stays correct if Railway changes its
internal host names.

## 2. ClickHouse

Raw GTFS-RT observations (`updates`) live in ClickHouse. It needs no custom
image.

1. **+ New → Empty Service**. Name it `clickhouse`.
2. `clickhouse` → **Settings → Source → Source Image**: the
   `clickhouse/clickhouse-server` image and tag that `compose.yml` pins.
3. `clickhouse` → **Variables**, read once at first start:

   ```
   CLICKHOUSE_USER=transit
   CLICKHOUSE_PASSWORD=<openssl rand -hex 24>
   CLICKHOUSE_DB=transit
   ```

4. `clickhouse` → **Settings → Volumes → + Volume**, mounted at:

   ```
   /var/lib/clickhouse
   ```

5. Deploy `clickhouse` and wait until it runs.

Like `db`, it stays on the private network, as
`${{clickhouse.RAILWAY_PRIVATE_DOMAIN}}`. The app's pre-deploy command creates
its tables.

## 3. The app

1. **+ New → GitHub Repo →** the same repository. Name the service `app`.
   Railway reads `railway.json`, so the build needs no settings.
2. `app` → **Variables**:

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

3. `app` → **Settings → Networking → Generate Domain**. Railway issues an
   `https://<name>.up.railway.app` address with TLS.
4. Deploy by promoting `main` to `production` ([step 7](#7-updates)). The
   deploy logs show `Applied N migration(s).`, then uvicorn starting.

About the variables:

- Railway sets `PORT` itself. Leave it unset.
- `CRON_SECRET` guards the daily poke ([step 5](#5-schedule-the-daily-poke)).
- The admin pages need a sign-in. `DEFAULT_ADMIN_USERNAME` and
  `DEFAULT_ADMIN_PASSWORD` give one local admin account. Keep both set even
  after Google or GitHub sign-in works: this account is the way in when they
  are down. Any sign-in needs a real `SESSION_SIGNING_KEY`; the app refuses to
  start without one.
- Google or GitHub sign-in is optional. It takes all four client variables,
  `ADMIN_EMAILS` and `PUBLIC_BASE_URL`; a partial set stops the app at startup
  ([Operations ▸ Configuration](operations.md#configuration)). Register
  `https://<domain>/api/auth/{google,github}/callback` as the redirect URI at
  each provider.
- `CORS_ORIGINS` stays empty, because the pages and the API share one origin.
- Ask's free-text questions need an LLM key, such as `GEMINI_API_KEY`. Without
  one the app runs and those questions are off.
- Railway's edge is the one proxy in front of the app, which the image assumes
  (`FORWARDED_HOPS=1`). If you put another proxy in front, set
  `FORWARDED_HOPS` to the number of proxies.

Check the deploy:

```bash
curl -fsS https://<your-app>.up.railway.app/health
```

For a domain of your own, add it under `app` → **Settings → Networking →
Custom Domain**, create the CNAME record Railway shows, and wait for TLS. If
SSO is on, update `PUBLIC_BASE_URL` and the redirect URIs at each provider.

## 4. Load data

`migrate up` creates the schema only. No agency exists until you add one.
In a shell inside the `app` container:

```bash
python gtfs_pipeline.py add_agency \
  --feed-url 'https://example.test/trip_updates.pb' --static-url 'https://example.test/gtfs.zip'
```

Add `--dry-run` first to see the verdict without writing anything. The
command downloads the timetable, probes the feed and checks that the two join.
Its verdicts and what to do about each are in
[deploy-standalone.en.md, section 3](deploy-standalone.en.md#3-add-an-agency).

After that, data arrives through the daily poke (next step). To take a first
sample right away:

```bash
python gtfs_pipeline.py ingest_live
```

Each `ingest_live` call polls every agency's feed once into `updates_live`.
A sample reaches history and the reports only when a poke after JST midnight
promotes its day.

A timetable must be loaded before an agency's realtime rows can join it.
`ingest` and `ingest_live` refuse an agency without one (exit 78). Nothing
reloads a timetable by itself. When an agency publishes a new one, reload it
from the admin Agencies page, or run
`python gtfs_pipeline.py refresh-static --agency-id <id>`. To load a zip you
already have, use `load_static <zip-or-dir> --agency-id <id>`.

## 5. Schedule the daily poke

`POST /internal/cron/ingest` moves `updates_live` into history. For each
agency it polls the feed, promotes every closed JST day into `updates`, and
runs analyze. The admin console's ingest runs do the same on demand.
ClickHouse drops each day from `updates_live` three days after capture, so a
day nobody promotes in time is lost. Nothing in the app schedules this call:
before you rely on the deploy, confirm that a scheduler really calls it.

Poke it at least twice a day:

- once soon after JST midnight, so each day reaches history promptly;
- once between 07:00 and 20:00 agency time. Only a poke in those hours renews
  each agency's RT field-coverage verdict, and without a current verdict some
  reports go blank for that agency
  ([RT field-coverage verdicts](features/admin-control-room.md#rt-field-coverage-verdicts)).

One Railway cron service can do both. Create a service from the same
repository, set its **Cron Schedule** to `5 1,15 * * *` (00:05 and 10:05 JST;
Railway reads the schedule in UTC), give it `APP_URL` (your app's `https://`
address) and the same `CRON_SECRET`, and use this start command. The image has
no `curl`, so it posts with Python:

```bash
python -c "import os, urllib.request as u; u.urlopen(u.Request(os.environ['APP_URL'] + '/internal/cron/ingest', method='POST', headers={'X-Cron-Secret': os.environ['CRON_SECRET']}), timeout=60)"
```

The endpoint answers 202 at once and does the work in the background. Any
scheduler that can send a POST with a header works as well:

```bash
curl -fsS -X POST "https://<your-app>.up.railway.app/internal/cron/ingest" -H "X-Cron-Secret: $CRON_SECRET"
```

Without a collector, these pokes are the only source of realtime data: each
one takes one sample per agency, and those are all the history a day
gets. Poke more often for denser days, or stream from a collector (next step).

## 6. If a collector archives your feeds to R2

A collector polls every feed on its own schedule and files each day in an
S3-compatible bucket. `docs/ops-monitoring-deploy.md` is the runbook for the
Oracle collector in `oracle_cloud/v3/`. Using one adds two things.

**Streaming.** Each poll can go straight to the app. Set
`COLLECTOR_INGEST_SECRET` on `app` and on the collector, and point the
collector at `https://<your-app>/internal/collector`
([Pushing to the app](ops-monitoring-deploy.md#pushing-to-the-app)). The poke
then promotes each day from what the collector pushed.

**The archive ingest.** A scheduled service replaces each promoted day with its
complete archive, which holds every poll. Create it from the same repository,
with a **Cron Schedule** after the collector's daily upload, and these
variables: the same `DATABASE_URL` and `CLICKHOUSE_*` as `app`,
`OBJECT_STORE_ENDPOINT`, `OBJECT_STORE_BUCKET`, a read-only key pair in
`OBJECT_STORE_ACCESS_KEY_ID` and `OBJECT_STORE_SECRET_ACCESS_KEY`, and
`AGENCY_IDS`, the space-separated agency ids. The app image has no `aws` CLI,
so add one to the image this service builds, or replace the `aws s3 sync` line
with another bucket client. A sketch of the start command, to adapt:

```bash
export AWS_ACCESS_KEY_ID="$OBJECT_STORE_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$OBJECT_STORE_SECRET_ACCESS_KEY"
for id in $AGENCY_IDS; do
  aws s3 sync "s3://$OBJECT_STORE_BUCKET/rt/$id/" "/tmp/zips/$id" \
    --endpoint-url "$OBJECT_STORE_ENDPOINT" --exclude '*' \
    --include "$(date -u -d '2 days ago' +%Y%m%d).tar.gz" \
    --include "$(date -u -d yesterday +%Y%m%d).tar.gz"
done
failed=0
for id in $AGENCY_IDS; do
  for attempt in 1 2 3; do
    python gtfs_pipeline.py ingest "/tmp/zips/$id" --agency-id "$id"
    code=$?
    [ "$code" -eq 75 ] && [ "$attempt" -lt 3 ] || break
    sleep 60
  done
  [ "$code" -eq 0 ] || failed=1
done
python gtfs_pipeline.py analyze_all || failed=1
exit "$failed"
```

Why it looks like this:

- Each archive covers one UTC day, `rt/<id>/<YYYYMMDD>.tar.gz`, so it runs to
  09:00 JST the next day. `ingest` writes closed JST days only, and replaces a
  promoted day only when the folder holds both of its UTC archives. Hence the
  two-day pull.
- `ingest` runs once per agency and `analyze_all` once after the loop. Exit 75
  means the ingest lock was busy or a day was left unsettled. Both clear on a
  retry over the same files, which are gone once the job ends, so the loop
  retries before moving on. Once the retries run out, the day keeps both
  sources, and `analyze_all` counts it twice until a later ingest whose folder
  covers that day settles it.
- Exit 78 means the agency has no timetable loaded. Load it
  ([step 4](#4-load-data)), then pull and ingest those days again by hand.
- The job exits nonzero when any step failed, so Railway shows the run as
  failed.

If you turn on the `updates` prune, add `python gtfs_pipeline.py prune-updates`
after `analyze_all`
([The retention floor and the `updates` prune](ops-monitoring-deploy.md#the-retention-floor-and-the-updates-prune)).

A backlog that spans a timetable change needs `scripts/catch_up_from_r2.py`,
not this loop. `ingest` joins every row to the timetable loaded when it runs,
while the script loads each archived timetable at the day it came into force.
It reads the same variables, prints its plan, and changes nothing without
`--apply`.

Set no lifecycle rule on the archive bucket. It is the only complete history,
and `oracle_cloud/v3/bin/prune-r2.sh` already bounds it at the horizons in
[Data retention](ops-monitoring-deploy.md#data-retention).

## 7. Updates

A push to `main` deploys nothing. A deploy happens only when you promote a
reviewed `main` commit to `production`:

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

- The promotion is a commit of its own, with `main`'s tree and two parents,
  `production` and `main`. Pushing `origin/main` to `production` directly is
  refused, because `production` holds earlier promotion commits that `main`
  does not.
- Never squash a promotion. A squash leaves `production` with one parent, an
  older `main` commit, and the next promotion reports conflicts on files
  neither side changed.
- The first time, there is no `deploy-*` tag yet. Skip the `git diff`, read
  `main`'s history with `git log`, and create the branch with
  `git push origin origin/main:production`.

Railway then rebuilds `app`, runs the pre-deploy command, and switches over
once `/health` passes. `db` redeploys only when `db/Dockerfile` changed. The
volumes persist across deploys.

- **New index on a large table.** `migrate up` builds an index inside a
  transaction that blocks writes to the table until it finishes. Before
  deploying such a migration, run `psql "$DATABASE_URL" -f
  scripts/prebuild_indexes_concurrently.sql` over the private network. It
  builds the indexes `CONCURRENTLY` and skips any already applied; its header
  says how to check for invalid ones.
- **A migration that loses data.** Once the `updates` prune has set a retention
  floor, `migrate up` refuses such a migration and the deploy fails before
  anything changes. To let one through, set
  `MIGRATE_ALLOW_DESTRUCTIVE_UP=<version>` on `app` for that deploy, then
  remove it.

## 8. Backups

Run backups inside the project too, as a scheduled service with a
`DATABASE_URL` on the private host. Use a separate backup bucket: its key can
write, and its own lifecycle rule expires old dumps. The archive bucket keeps
everything. The variable names are in `.env.example` (`BACKUP_STORE_*`).

The app image has neither `pg_dump` nor the `aws` CLI, so build this service
from an image that has both. Its `pg_dump` must be version 14 or newer, as
`db/Dockerfile` runs Postgres 14. The start command:

```bash
set -o pipefail
export AWS_ACCESS_KEY_ID="$BACKUP_STORE_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$BACKUP_STORE_SECRET_ACCESS_KEY"
pg_dump "$DATABASE_URL" | gzip | \
  aws s3 cp - "s3://$BACKUP_STORE_BUCKET/backups/transit-$(date -u +%F).sql.gz" \
  --endpoint-url "$BACKUP_STORE_ENDPOINT"
```

`pipefail` makes a failed `pg_dump` fail the job instead of uploading an empty
dump. ClickHouse's `updates` can be rebuilt from the R2 archive, if you keep
one.

## Troubleshooting

| Symptom | Check |
|---------|-------|
| Database empty after a redeploy | The `db` volume is not mounted at `/var/lib/postgresql/data`. |
| `db` crash-loops on first boot with `initdb: error` | `PGDATA` is the mount path itself instead of a directory inside it. |
| `/health` fails | The deploy logs. Usually `DATABASE_URL` is wrong: it must use `${{db.RAILWAY_PRIVATE_DOMAIN}}` and port 5432. |
| `connection refused` to `db` | `db` has not finished its first boot, or the URL uses a public address. |
| Migrations did not run | `railway.json`'s `preDeployCommand` reached the service (**Settings → Deploy**). |
| The app refuses to start | Its log names the cause: `SESSION_SIGNING_KEY` missing while a sign-in is set, or a partial set of SSO variables. |
| `POST /internal/cron/ingest` returns 401 or 503 | 401: the `X-Cron-Secret` header does not match `CRON_SECRET` on `app`. 503: `CRON_SECRET` is unset on `app`. |
| Reports stop at some day | The poke did not run after JST midnight. Check the cron service's runs. |
| Ask answers "No AI provider is configured." | No key is set for any provider in `CHAT_PROVIDERS`. The rest of the app works. |
| Slow first boot, or `/health` times out after a redeploy | Check the deploy's `PUBLISH_IMAGE` and `CREATE_CONTAINER` timing first. A large image takes time to pull onto the host before the app starts. |
| Nobody can sign in with Google or GitHub | Readers are unaffected. Sign in at `/login` with the local admin account. |
