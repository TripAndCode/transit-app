# Deploy for your city: run it on one machine

English | [日本語](deploy-standalone.md)

This guide runs the whole app on one machine with Docker, for the bus feeds you choose. It uses the Compose `standalone` profile, which is also how this project's production runs.

It needs no cloud account, no object storage and no LLM key. Readers need no account either.

## What you need

- Docker with the Compose plugin, and `git`. Any Linux, macOS or Windows (WSL) host will do.
- Outbound HTTPS to your feed and timetable URLs. Nothing needs to reach the machine from outside.
- For each agency, two public URLs: its **GTFS-RT TripUpdates** feed and its **GTFS (GTFS-JP) static zip**.

[`feeds/`](../feeds/README.en.md) lists known feeds. A row whose verdict is `accept` passed the probe on its recorded date. Use a row's `realtime_url` as `--feed-url` and its `static_url` as `--static-url` in step 3.

## 1. Clone and configure

```bash
git clone https://github.com/TripAndCode/transit-app.git && cd transit-app
cp .env.example .env
```

The stack runs with `.env` as copied. Set these only when you need them:

| Variable | Set it when |
| --- | --- |
| `DEFAULT_ADMIN_USERNAME`, `DEFAULT_ADMIN_PASSWORD`, `SESSION_SIGNING_KEY` | You sign in as the local administrator (step 4). Set all three, and uncomment the two admin lines. Make the key with `openssl rand -hex 32`. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `ADMIN_EMAILS`, `SESSION_SIGNING_KEY` | You sign in with Google and GitHub instead of the local administrator. This needs all four client variables and the key. `ADMIN_EMAILS` lists the administrators' email addresses; without it, every OAuth sign-in is refused. `.env.example` explains them. |
| `POLL_INTERVAL_SEC` | You want a different number of seconds between polls. The default is 60. `.env.example` has it commented out, so uncomment that line. |
| `STANDALONE_PORT`, `PUBLIC_BASE_URL` | You want a host port other than 8000. The port listens on `127.0.0.1` only. Set both together, such as `STANDALONE_PORT=9000` and `PUBLIC_BASE_URL=http://localhost:9000`. Sign-in only accepts requests from the origin `PUBLIC_BASE_URL` names. |
| `FORWARDED_HOPS` | You put reverse proxies in front of the app. It holds their number, and defaults to 0. See "What is not automated". |
| `POSTGRES_PASSWORD`, `CLICKHOUSE_PASSWORD` | Others can reach the machine's Docker network. Change them from `transit`. The databases keep the password they were created with, so set these before the first start. |

Ignore the Oracle, R2, weather and LLM settings. Leave `GEMINI_API_KEY` and `OPENAI_API_KEY` empty. Only the Notebook's model-backed answers are then off, and everything else works.

## 2. Start

To start from an existing R2 archive's history rather than empty, skip this section and the next and go to section 9.

```bash
GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app poller
```

Naming `app poller` starts only the standalone services:

- their own Postgres and ClickHouse, with no host port and their own volumes;
- the schema step (`migrate`);
- the app;
- the poller.

Do not run a bare `--profile standalone up` without `app poller`. It also starts the two development databases.

The first build takes several minutes. Then open the URL `PUBLIC_BASE_URL` names (<http://localhost:8000> by default). The page loads but shows no agency yet.

`GIT_SHA` records the checked-out commit as the release. The admin Ops page shows it with a link to what `main` has gained since. A build without it is a release of unknown commit.

## 3. Add an agency

```bash
docker compose --profile standalone exec app python gtfs_pipeline.py add_agency \
  --feed-url 'https://example.test/trip_updates.pb' --static-url 'https://example.test/gtfs.zip'
```

Run it with `--dry-run` first to see the verdict and write nothing. Keep the quotes: URLs often contain `&`.

The command checks the feed in three steps:

1. It downloads the timetable.
2. It polls the feed for 120 seconds. `--probe-seconds` changes the length.
3. It checks that the feed's StopTimeUpdates join the timetable by `(trip_id, stop_sequence)`.

Read the last lines of its output. On success it prints `verdict: accept`, the agency name and `agency_id`, and has loaded the timetable. Every verdict except `accept` and `accept_empty` adds nothing.

| Verdict | Meaning and what to do |
| --- | --- |
| `accept` | At least 80% of StopTimeUpdates joined. Added with `static_join`. |
| `accept_empty` | Only with `--accept-empty`. The feed sent nothing during the probe, outside service hours for example. Added unchecked. |
| `name_required` | `agency.txt` lists several agencies, or none by name. Run again with `--name "..."`. |
| `feed_taken` | The feed URL already belongs to an agency. |
| `url_rejected` | The URL is not http(s), points at a private address, or its host does not resolve. |
| `static_unavailable`, `static_unreadable`, `static_incomplete` | The zip cannot be downloaded, cannot be read, or lacks `trips.txt`, `stops.txt` or `stop_times.txt` rows. |
| `feed_unreachable`, `not_a_feed`, `empty` | The feed does not answer, is not GTFS-RT, or sent no entities. Run again during service hours. |
| `no_trip_updates`, `no_trip_ids`, `no_stop_time_updates` | The feed has no TripUpdates, or they carry no `trip_id` or no stop times. |
| `stop_id_only` | StopTimeUpdates name stops but carry no `stop_sequence`, so they cannot join. |
| `low_join` | Under 80% joined: the timetable and the feed disagree. The output quotes sample misses. |

The exact reason follows the verdict. A refusal writes nothing, and the poller never retries it: fix the cause, then run the command again. The output can also say:

- You passed `--dry-run`: run it again without to add the agency.
- Nothing was added because the stores cannot take the load: check `docker compose --profile standalone logs migrate`, then run the command again.
- The agency was added but its timetable did not load: run `docker compose --profile standalone exec app python gtfs_pipeline.py refresh-static --agency-id <id>`.

To set the columns yourself (another strategy, a `trip_id_pattern`, a fixed `agency_id`), add the agency without the probe:

1. Write a CSV with the columns of `agencies.csv`.
2. Copy it into the container with `docker compose --profile standalone cp my_agency.csv app:/tmp/my_agency.csv`.
3. Run `seed_agencies /tmp/my_agency.csv` and then `refresh-static`, the same way as `add_agency` above.

## 4. Sign in as administrator

Readers need no sign-in. Administrators sign in at `/login` to reach the admin pages. The Agencies page edits each agency's strategies.

To use the local administrator:

1. Set `DEFAULT_ADMIN_USERNAME`, `DEFAULT_ADMIN_PASSWORD` and a real `SESSION_SIGNING_KEY` in `.env`. All three are needed.
2. Run `docker compose --profile standalone up -d app`.

Without the key the app refuses to start, and `docker compose --profile standalone logs app` shows why. The Google and GitHub alternative is in `.env.example`.

## 5. When data appears

- **Live**: the poller reads the agency list every cycle, so it picks a new agency up within a minute. The Live view shows today's trips within a few minutes of `add_agency`.
- **Pulse and Reports**: they read daily aggregates, so they show a day only after it closes. Until the first JST midnight after the first poll they show no data, which is expected. Once the UTC day closes, the archive replaces that day.
- **A feed outside service hours**: it has nothing to show until its first trips run.

Follow progress with `docker compose --profile standalone logs -f poller`.

If the agency publishes GTFS-RT Service Alerts, an administrator can enter that feed's URL as the agency's **Service Alerts URL** on the Agencies page. The poller reads it every 5 minutes, and the alerts appear as operator alerts on the trend charts. A failing alerts feed is logged and never affects the trip polls.

## 6. Back up

`scripts/standalone_backup.sh` backs up both databases while the stack runs. Postgres goes through `pg_dump`, and ClickHouse through its own `BACKUP`. Each run writes a new directory under `BACKUP_DIR`, named for the UTC time, and keeps the newest `BACKUP_KEEP`.

Run it nightly from the host's crontab (`crontab -e`):

```cron
15 3 * * * cd /path/to/transit-app && PATH=/usr/local/bin:/usr/bin:/bin scripts/standalone_backup.sh >>"$HOME/transit-backup.log" 2>&1
```

cron's own `PATH` can lack Docker. The `PATH=` there must include the directory that `command -v docker` prints.

The script reads `BACKUP_DIR`, `BACKUP_KEEP` and `BACKUP_PING_URL` from the environment, else from `.env`. The `BACKUP_STORE_*` settings must go in `.env` itself, because the upload runs in a container that reads only that file. Write the values there without quotes.

| Setting | What it does |
| --- | --- |
| `BACKUP_DIR` | Where backups go, as an absolute path or one starting `~/`. Default `~/transit-backup`. Keep it outside the checkout, so backups are never committed or built into an image. |
| `BACKUP_KEEP` | How many complete backups stay on this machine. Default 7. A directory a run left incomplete, cut off by a crash or power loss, does not count, and is removed once it is older than all of them. |
| `BACKUP_PING_URL` | A [healthchecks.io](https://healthchecks.io)-style check with a period of 1 day and a grace time of 2 hours. It is pinged when a backup completes, and at `<url>/fail` when one fails, so a failed or missed night alerts. |
| `BACKUP_STORE_ENDPOINT`, `BACKUP_STORE_BUCKET`, `BACKUP_STORE_ACCESS_KEY_ID`, `BACKUP_STORE_SECRET_ACCESS_KEY` | Also upload each backup to S3-compatible storage, such as Cloudflare R2, under `<BACKUP_STORE_PREFIX>/<time>/`. The prefix defaults to `backups`. The key needs write access to that bucket. Set the bucket's own lifecycle rule to delete old backups. A failed upload keeps the local copy and pings `/fail`. |

ClickHouse writes its backup onto its own volume before the script copies it out. While it runs, that disk needs room for one more backup.

Each backup holds the whole of both databases, so it grows with the history. It leaves out the archive volume (the raw polls), because ClickHouse already holds what was ingested from it. To keep the archive too, or to move the whole machine, stop the stack and copy its three volumes:

```bash
B=${BACKUP_DIR:-$HOME/transit-backup}
P=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' $(docker compose --profile standalone ps -a -q standalone-db))
docker compose --profile standalone stop app poller standalone-clickhouse standalone-db
mkdir -p "$B"
for v in $(docker volume ls -q --filter label=com.docker.compose.project=$P --filter name=standalone_); do
  docker run --rm -v "$v":/data:ro -v "$B":/backup alpine tar czf "/backup/$v.tgz" -C /data .
done
docker compose --profile standalone up -d app poller
```

`P` is this checkout's Compose project, so the loop reaches only its three volumes. The poller records nothing while stopped, so a stop leaves a gap of the same length. Nothing prunes the archive volume: it grows by one tarball per agency per day.

### Restore

A backup restores only into empty databases: on a new machine, or after this checkout's standalone volumes are removed. The script stops when either database already holds a table, so it never overwrites data.

Run this from the checkout:

```bash
scripts/standalone_restore.sh ~/transit-backup/20260101T031500Z
docker compose --profile standalone up -d app poller
```

The script starts only the two databases and restores both. `up` then runs the schema step, which applies any migration newer than the backup, and starts the app and the poller. Polls between the backup and the restore are missing.

To restore from the bucket, first download one `<prefix>/<time>/` folder into a local directory with your storage provider's tools.

If a restore fails partway, Postgres may already hold data, and the script then refuses to run again. Remove the two database volumes, which leaves the archive, and run it again:

```bash
P=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' $(docker compose --profile standalone ps -a -q standalone-db))
docker compose --profile standalone down
docker volume rm "${P}_standalone_pgdata" "${P}_standalone_chdata"
```

## 7. Upgrade

```bash
git pull
GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app poller
```

The schema step (`gtfs_pipeline.py schema-up`) runs before the app and the poller restart, so migrations apply themselves.

On a database that has already discarded old history, the schema step refuses a migration that would delete stored data. `up` then reports the failure, and `app` does not start because it waits for that step.

1. Read the reason in `docker compose --profile standalone logs migrate`.
2. Take a backup.
3. Name the migration version in `MIGRATE_ALLOW_DESTRUCTIVE_UP` in `.env` (comma-separated for several), and run the `up` command again.

Upgrade every two weeks or so, so that each upgrade stays small, and sooner for a fix you need. Before each one, see whether it changes the schema:

```bash
git fetch
git diff --stat HEAD origin/main -- db/
```

When that lists files, take a backup with `scripts/standalone_backup.sh` (section 6). Rehearse the upgrade on that backup, then upgrade this checkout.

A second checkout in another directory is its own Compose project, with its own volumes. It needs disk for a second copy of both databases:

```bash
git clone https://github.com/TripAndCode/transit-app.git ~/transit-rehearsal && cd ~/transit-rehearsal
cp /path/to/transit-app/.env .env
```

In the copy's `.env`, set `STANDALONE_PORT=9000` and `PUBLIC_BASE_URL=http://localhost:9000`. Remove any `COMPOSE_PROJECT_NAME` line: it would make the copy this checkout's project.

Restore the newest backup and start the app alone, never the poller:

```bash
scripts/standalone_restore.sh ~/transit-backup/<newest>
docker compose --profile standalone up -d --build app
docker compose --profile standalone logs migrate
```

When the schema step has succeeded and <http://localhost:9000> shows the history, upgrade this checkout.

Finally, in `~/transit-rehearsal` only, run `docker compose --profile standalone down -v` to delete that checkout's volumes, and delete the directory. In this checkout the same command deletes the real data.

## 8. Monitor the daily step

The poller can report its daily step to a [healthchecks.io](https://healthchecks.io) check, or to any service that takes the same pings. That step moves each closed day into history and the reports, so when it stops, the reports stop advancing.

1. Create a check with a period of 1 day and a grace time of 2 hours.
2. Put its ping URL in `.env` as `POLLER_PING_URL=<url>`, then restart the poller: `docker compose --profile standalone up -d poller`.
3. Look for the first ping. The poller runs a step right after its first poll cycle, and pings when no stage fails. A first cycle that archives no poll at all (no agency yet, or every feed failing) runs no step, and the first one follows the next UTC midnight.

If no ping arrives, the poller's log says why: a failing stage, or a ping it could not send. The log never prints the URL.

What the check receives:

- **Success**: a ping each time a step ends with no stage failing. That is normally twice a day, after JST midnight and after UTC midnight (09:00 JST).
- **Retries used up**: when a stage has failed every retry, about two hours of them, a ping to `<url>/fail`, and the check alerts at once. An agency whose aggregates still lag its newest closed day after analyze counts as a failed analyze.
- **No timetable**: an agency with no timetable loaded skips its ingest, which no retry heals, so the step pings `<url>/fail` at once. Load the timetable with `refresh-static` (section 3).
- **Stopped**: when the poller stops, or a step never ends, the pings stop. The check alerts 26 hours after the last one.

After a failure, the check comes back up once a later day's step ends with no stage failing.

## 9. Start from an R2 archive

This section is for an operator whose feeds a collector already archives into an R2 bucket, such as the Oracle collector in [deploy-railway.md](deploy-railway.md). Everyone else can skip it.

It fills the new databases with the bucket's recent days instead of starting empty. Follow it instead of sections 2 and 3, once, before the poller first starts. Done after the poller has started, the daily step would ingest the same days a second time, since the poller archives them from its own polls too.

1. Put the bucket's settings in `.env`: `OBJECT_STORE_ENDPOINT`, `OBJECT_STORE_BUCKET`, `OBJECT_STORE_ACCESS_KEY_ID` and `OBJECT_STORE_SECRET_ACCESS_KEY`. A read-only key is enough.
2. Start the app alone: `GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app`.
3. Add the agencies with `seed_agencies` (section 3). Give each the `agency_id` the bucket files it under (`rt/<agency_id>/`). For this project's own bucket those are the rows of `agencies.csv`, and `seed_agencies` with no argument loads the copy in the image. Run neither `add_agency` nor `refresh-static`. The catch-up loads the timetable in force on its first day itself, and refuses an agency whose ingest joins the timetable when a newer one is already loaded.
4. Read the plan, which writes nothing:

   ```bash
   docker compose --profile standalone run --rm app python scripts/catch_up_from_r2.py --seed-days 7
   ```

   `--seed-days` is how many JST days back it starts. `--agency-id <id>` limits it to that agency, and can repeat. The plan stops an agency at the first day the bucket has no archive for. `--allow-gaps` passes over such days.
5. Run the same command with `--apply --analyze` added. It asks you to type the database name (`transit`). It downloads into its own container, ingests each day joined to the timetable in force on it, then builds the aggregates. `--rm` removes the downloads with the container. The plan lists any agency whose timetables are left to load by hand, one whose ingest reads none. Run `refresh-static --agency-id <id>` (section 3) for each of them now.
6. Remove the four settings from `.env`. Nothing else on this profile reads them, and the poller logs a warning while they are set. Then start the poller: `docker compose --profile standalone up -d app poller`.

The first day holds only its hours from 09:00 JST. The day the poller starts lacks the hours before its first poll.

## 10. Watch the site from outside

`/health/ready` answers 200 when the app can query both databases. When it cannot, it answers 503 and names the one that failed:

```json
{"status": "unavailable", "postgres": "ok", "clickhouse": "down"}
```

Each database gets 5 seconds to answer, so the endpoint answers even when one hangs. `/health` shows only that the app process responds. `/api/config` keeps answering while Postgres is down. Neither shows that the site works.

1. Set up an HTTP uptime monitor that runs outside this machine, a hosted service or a check on another host. Point it at `https://<your host>/health/ready`, through your reverse proxy.
2. Have it check every minute and alert once the check has failed for 5 minutes.

Because the monitor runs elsewhere, it also alerts when this machine, its network or the reverse proxy is down. Nothing on the machine can report those.

The app connects to ClickHouse only when it starts. If ClickHouse was unreachable then, `/health/ready` and the pages that read ClickHouse stay down after ClickHouse comes back, until the app restarts: `docker compose --profile standalone restart app`.

## 11. Deliver the digest and the monthly report

The site can send two things by itself, to the Slack channel and the email addresses you set. Recipients need no account. Readers cannot subscribe themselves: who receives what is this deployment's setting.

- **The daily digest**: yesterday's figures (Japan time), to a Slack channel's incoming webhook, an email list, or both. It holds each agency's delay, the routes that ran worse than their own history, and each feed's health. Each figure names the number of stop events it rests on. The text ends with the day, the delay's definition and the method version.
- **The monthly council report**: each agency's council summary for the previous calendar month, to an email list. It is the Excel workbook the report's export writes.

Feed text such as route and agency names cannot mention a whole Slack workspace.

The council report is frozen as a snapshot first ([snapshots.md](features/snapshots.md)). The message names the snapshot id and the method version, and the workbook carries both with its definitions sheet. The figures stay those of the snapshot's link after any later re-analyze. The snapshot is saved with no creator, titled `月次配信 <YYYY-MM>` (`Monthly delivery <YYYY-MM>` in English), and the message links to it when `PUBLIC_BASE_URL` starts with `https://`.

The council report is a frozen feature: it keeps working, but nothing new is built for it ([audience.md](features/audience.md#frozen-features)).

1. Put the settings for the channels you use in `.env`, without quotes:

   | Setting | What it does |
   | --- | --- |
   | `DELIVERY_SLACK_WEBHOOK_URL` | A Slack incoming webhook. Only `https://hooks.slack.com/...` is accepted. The URL is the channel's credential. |
   | `DELIVERY_SMTP_HOST`, `DELIVERY_SMTP_PORT` | The mail server. The port defaults to 587, or 465 with `ssl`. |
   | `DELIVERY_SMTP_SECURITY` | `starttls` (the default) or `ssl`. Mail is never sent unencrypted: a server that offers no STARTTLS is a failed send. |
   | `DELIVERY_SMTP_USERNAME`, `DELIVERY_SMTP_PASSWORD` | The mail account, both or neither. |
   | `DELIVERY_SMTP_FROM` | The sender address. Each message's To header names only this address, and the recipients travel in the envelope, so they do not see one another. |
   | `DELIVERY_DIGEST_EMAIL_TO`, `DELIVERY_COUNCIL_EMAIL_TO` | Comma-separated addresses for the digest and for the council report. |

2. Recreate the app container so it reads them: `docker compose --profile standalone up -d app`.
3. Turn delivery on: the `scheduled_delivery_enabled` switch on the admin Feature flags page, or `SCHEDULED_DELIVERY_ENABLED=true` in `.env` followed by step 2 again. While it is off, nothing is sent and nothing is recorded, and the commands say so in their log. `digest` without `--to` still prints the digest.
4. Send once by hand to check the settings:

   ```bash
   docker compose --profile standalone exec app python gtfs_pipeline.py digest --to email
   docker compose --profile standalone exec app python gtfs_pipeline.py deliver-council-report
   ```

   `--to` takes `stdout`, `slack` or `email`, and repeats. `--final` marks the day's last run (below). `deliver-council-report` takes `--month YYYY-MM`, `--locale en` and `--agency-id <id>` (repeatable). By default it covers every agency, in Japanese.
5. Add the lines of [`deploy/standalone/delivery.crontab`](../deploy/standalone/delivery.crontab) to the host's crontab (`crontab -e`), with this checkout's path. Keep only the `--to` channels you configured. The digest runs at 10:00, and with `--final` at 13:00 and 14:00. The report's line runs at 10:15 and 13:15 from the 2nd of each month, so the first run normally finds the month settled. Whether the host clock is on Japan time or UTC, every run falls after the poller's 09:00 JST step and before midnight in Japan time. A day's runs therefore all target the same day.

**Nothing is sent twice**: each message goes to each channel once per day for the digest, or once per month and agency for the report, each per language, however often the commands run. The `delivery_log` table records what each channel accepted. A run sends only what is not yet recorded, so the day's second run sends only what the first failed to send.

**Settled periods**: since a sent message is never sent again, nothing is sent before its period is settled. A day is settled for an agency once its observations are read from the archive. The poller first analyzes each day from its live polls at JST midnight, and replaces it from the archive in its 09:00 JST step. The delivery reads this from each day's source counts (`agg_feed_health`).

How the digest is sent:

- Never before its day has ended in Japan time. A run before 04:00 JST, when yesterday's service day has not ended, is refused even with `--final`.
- The day's first run (10:00) sends it once every agency that recorded the day reads it from the archive. An agency that recorded no day, a dead feed or a day without service, reads "no data" and holds nothing back. An agency whose aggregates lag data already collected does hold it back.
- Until the day is settled, a run prints the digest if asked, sends and records nothing, logs why, and exits 75 (`EX_TEMPFAIL`). A day that no agency has recorded yet also waits, for the `--final` run.
- The `--final` runs at 13:00 and 14:00 send what there is. An agency still read from live polls is marked provisional in its own section, one without figures reads "no data", and one whose aggregates lag is marked not final. A feed that has died is reported in the digest rather than silencing it. The 14:00 run sends only what the 13:00 run failed to send.
- Send a missed day by hand with `digest --day YYYY-MM-DD --final --to slack --to email`.

How the council report is sent:

- It covers a closed month only. `--month` naming the current month is refused.
- An agency's report is frozen and sent once the month's last day is read from the archive. When the agency recorded no last day, the day after it must be read from the archive instead. Until then, the agency is skipped and logged, and the run exits 75.
- From the 7th of the next month, the report goes out as it stands, so a deployment whose days never reach an archive still gets it. The days read from live polls alone are then listed as provisional in the message.
- An agency with no observations in the month gets no report, and this is not a failure.
- The cron runs target the previous month. A month still unsent when the following month begins goes out only by hand, with `deliver-council-report --month YYYY-MM`. That run reuses the snapshot already frozen for the month, if there is one.

**When a send fails**: a channel that fails is logged with its reason, the server's status code or the error's type, never a URL, address or password. The other channels still get their message, the command exits 1, and the next run tries the failed channel again. Exit 1 means only a failed send or report; 75 means only that something waits for its period to settle.

A mail server that refuses some addresses but accepts others has delivered the message. The log says how many it refused, and the message is not sent again.

One case sends twice: a run stopped after the channel accepted the message but before it recorded that. To send a period again on purpose, delete its row:

```bash
docker compose --profile standalone exec standalone-db psql -U transit transit \
  -c "DELETE FROM delivery_log WHERE kind = 'digest' AND period = '2026-12-04'"
```

## What is not automated

- Loading a timetable the agency republishes: run `docker compose --profile standalone exec app python gtfs_pipeline.py refresh-static` again.
- The weather and forecast passes that the full deployment's scheduled jobs run.
- Copying the archive's tarballs off the machine, and pruning the archive.
- Dropping old months from ClickHouse's `updates` (the ingested observations). By default every day is kept. Turning it on takes the `updates_prune_enabled` switch and a crontab line; [ops-monitoring-deploy.md](ops-monitoring-deploy.md) has the steps.
- TLS and a public hostname: the app listens on `127.0.0.1` only. Put your own reverse proxy in front, and in `.env` set `PUBLIC_BASE_URL` to its public address and `FORWARDED_HOPS` to the number of proxies.

## Troubleshooting

- `docker compose --profile standalone ps -a` shows whether `app` and `poller` are running or restarting.
- If `app` or `poller` keeps restarting, or does not start, read `docker compose --profile standalone logs app` (or `poller`). A missing or default `SESSION_SIGNING_KEY` shows up there.
- If ingest falls behind, the poller log names the tarballs each run reads. To ingest an agency's whole archive by hand, run `docker compose --profile standalone exec poller python gtfs_pipeline.py ingest /app/archive/<id>/rt --agency-id <id>`.
