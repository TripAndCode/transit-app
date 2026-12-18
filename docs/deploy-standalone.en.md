# Deploy for your city: run it on one machine

English | [日本語](deploy-standalone.md)

Run the whole app on one machine with Docker, for the bus feeds you choose. It uses the Compose `standalone` profile and needs no cloud account and no LLM key.

You need Docker with the Compose plugin, `git`, outbound HTTPS, and two public URLs per agency: its **GTFS-RT TripUpdates** feed and its **GTFS (GTFS-JP) static zip**. [`feeds/`](../feeds/README.en.md) lists known feeds. Use the `realtime_url` and `static_url` of a row whose verdict is `accept` as `--feed-url` and `--static-url` in step 3.

## 1. Clone and configure

```bash
git clone https://github.com/TripAndCode/transit-app.git && cd transit-app
cp .env.example .env
```

Set these only when you need them:

| Variable | Set it when |
| --- | --- |
| `DEFAULT_ADMIN_USERNAME`, `DEFAULT_ADMIN_PASSWORD`, `SESSION_SIGNING_KEY` | You sign in as the local administrator (step 4). Set all three. Make the key with `openssl rand -hex 32`. |
| `GOOGLE_*`, `GITHUB_*`, `ADMIN_EMAILS` | You sign in with SSO. The variables are in [Operations](operations.md#configuration). If `ADMIN_EMAILS` is empty, every sign-in is refused. |
| `POLL_INTERVAL_SEC` | You want a different number of seconds between polls. The default is 60. |
| `STANDALONE_PORT`, `PUBLIC_BASE_URL` | You want a port other than 8000. Set both together. It listens on `127.0.0.1` only. |
| `FORWARDED_HOPS` | You put reverse proxies in front of the app. It holds their number, and defaults to 0. |
| `POSTGRES_PASSWORD`, `CLICKHOUSE_PASSWORD` | Others can reach the Docker network. Change them before the first start. |

## 2. Start

To start from an existing R2 archive's history, use section 9 instead of this section and the next.

```bash
GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app poller
```

Without `app poller`, the development databases start too. Afterwards open `PUBLIC_BASE_URL` (<http://localhost:8000> by default).

## 3. Add an agency

```bash
docker compose --profile standalone exec app python gtfs_pipeline.py add_agency \
  --feed-url 'https://example.test/trip_updates.pb' --static-url 'https://example.test/gtfs.zip'
```

Run it with `--dry-run` first to see the verdict only. The command downloads the timetable, polls the feed for 120 seconds, and checks that the StopTimeUpdates join the timetable by `(trip_id, stop_sequence)`. Every verdict except `accept` and `accept_empty` adds nothing: fix the cause and run again.

| Verdict | Meaning and what to do |
| --- | --- |
| `accept` | At least 80% of StopTimeUpdates joined. Added. |
| `accept_empty` | Only with `--accept-empty`. Added even if nothing arrived during the probe, outside service hours for example. |
| `name_required` | `agency.txt` lists several agencies, or none by name. Add `--name "..."`. |
| `feed_taken` | The feed is already registered. |
| `url_rejected` | The URL is not http(s), is a private address, or does not resolve. |
| `static_unavailable` | The zip cannot be downloaded. |
| `static_unreadable` | The zip cannot be read. |
| `static_incomplete` | `trips.txt`, `stops.txt` or `stop_times.txt` has no rows. |
| `feed_unreachable` | The feed does not answer. |
| `not_a_feed` | It is not GTFS-RT. |
| `empty` | It has no entities. Retry during service hours. |
| `no_trip_updates` | It has no TripUpdate. |
| `no_trip_ids` | It has no `trip_id`. |
| `no_stop_time_updates` | It has no stop times. |
| `stop_id_only` | There is no `stop_sequence`, so nothing can join. |
| `low_join` | Under 80% joined. The timetable and feed do not match; the output shows examples that did not match. |

If the timetable did not load, run `docker compose --profile standalone exec app python gtfs_pipeline.py refresh-static --agency-id <id>`. To register from a CSV instead, write one with the columns of `agencies.csv`, copy it in with `docker compose --profile standalone cp my_agency.csv app:/tmp/my_agency.csv`, then run `seed_agencies /tmp/my_agency.csv` and `refresh-static` the same way.

## 4. Sign in as an administrator

Open the admin pages from `/login`. Set `DEFAULT_ADMIN_USERNAME`, `DEFAULT_ADMIN_PASSWORD` and a real `SESSION_SIGNING_KEY` in `.env`, then run `docker compose --profile standalone up -d app`. Without the key the app does not start; `logs app` says why.

## 5. When data appears

The poller picks up a new agency within about a minute, and the Live screen shows trips within minutes. Overview and reports read the daily aggregates, so they stay at zero until the first JST midnight has passed. Follow progress with `docker compose --profile standalone logs -f poller`.

## 6. Backups

`scripts/standalone_backup.sh` backs up Postgres (`pg_dump`) and ClickHouse (`BACKUP`) without stopping the stack. Each run makes a UTC-timestamped directory under `BACKUP_DIR` and keeps the newest `BACKUP_KEEP`. Run it nightly from the host's crontab.

```cron
15 3 * * * cd /path/to/transit-app && PATH=/usr/local/bin:/usr/bin:/bin scripts/standalone_backup.sh >>"$HOME/transit-backup.log" 2>&1
```

Put the directory that `command -v docker` prints in cron's `PATH`. Do not quote values.

| Setting | Role |
| --- | --- |
| `BACKUP_DIR` | Where backups go. Absolute or starting with `~/`. Default `~/transit-backup`. Keep it outside the checkout. |
| `BACKUP_KEEP` | How many complete backups to keep. Default 7. |
| `BACKUP_PING_URL` | A [healthchecks.io](https://healthchecks.io)-style check with a 1-day period and 2-hour grace. It pings on success and pings `<URL>/fail` on failure. |
| `BACKUP_STORE_ENDPOINT`, `_BUCKET`, `_ACCESS_KEY_ID`, `_SECRET_ACCESS_KEY` | Also upload to S3-compatible storage (`BACKUP_STORE_PREFIX` defaults to `backups`). Expire old ones with a bucket lifecycle rule. |

The archive volume (raw poll results) is not included. ClickHouse writes the backup to its own volume first, so leave room for one backup.

### Restore

Restore works only into empty databases: a new machine, or after removing the volumes. The script stops if tables exist.

```bash
scripts/standalone_restore.sh ~/transit-backup/20260101T031500Z
docker compose --profile standalone up -d app poller
```

Polls since the backup are missing. If a restore fails partway and leaves data, the script refuses to rerun. Stop with `docker compose --profile standalone down`, remove the two database volumes (`<project>_standalone_pgdata` and `<project>_standalone_chdata`, as `docker volume ls` lists them; keep the archive) with `docker volume rm`, and run it again.

## 7. Upgrade

```bash
git pull
GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app poller
```

Before the app and poller restart, the schema step (`gtfs_pipeline.py schema-up`) applies migrations. On a database that already dropped old history, this step refuses a migration that deletes stored data, and `app` does not start. Read the reason with `docker compose --profile standalone logs migrate`, take a backup, put that version in `MIGRATE_ALLOW_DESTRUCTIVE_UP` in `.env` (comma-separated for several), and run `up` again.

First `git fetch` and look at `git diff --stat HEAD origin/main -- db/`. If the schema changes, restore the section 6 backup into a second checkout, set `STANDALONE_PORT` and `PUBLIC_BASE_URL` there to another port, remove any `COMPOSE_PROJECT_NAME` line (it would make the copy this checkout's project), and rehearse without starting the poller. Afterwards run `docker compose --profile standalone down -v` only inside that directory. Run in the real checkout, it deletes the real data.

## 8. Monitor the daily step

The daily step moves finished days into history and reports, and reports stall when it stops. The poller can report its result to a check such as [healthchecks.io](https://healthchecks.io). Create a check with a 1-day period and 2-hour grace, put its ping URL in `.env` as `POLLER_PING_URL=<URL>`, and restart with `docker compose --profile standalone up -d poller`.

- Success: it pings after each run in which no stage failed, usually twice a day.
- Failure: it pings `<URL>/fail` when a stage uses up its roughly 2-hour retries or aggregates fail to catch up. Load a missing timetable with `refresh-static` (section 3).
- Stopped: if the poller stops, you are alerted 26 hours after its last ping.

## 9. Start from an R2 archive

This is for operators whose collector already stores feeds in an R2 bucket (see [deploy-railway.md](deploy-railway.md)); everyone else skips it. Do it once, before the poller first starts. Afterwards the daily step would ingest that day twice.

1. Put `OBJECT_STORE_ENDPOINT`, `OBJECT_STORE_BUCKET`, `OBJECT_STORE_ACCESS_KEY_ID` and `OBJECT_STORE_SECRET_ACCESS_KEY` in `.env` (a read-only key is enough).
2. Start only the app: `GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app`.
3. Add agencies with `seed_agencies` ([section 3](#3-add-an-agency)), each with the `agency_id` the bucket files it under (`rt/<agency_id>/`). For this project's own bucket, `seed_agencies` with no argument loads the image's `agencies.csv`. Run neither `add_agency` nor `refresh-static`: the catch-up loads the timetable in force on its first day itself.
4. Read the plan.

   ```bash
   docker compose --profile standalone run --rm app python scripts/catch_up_from_r2.py --seed-days 7
   ```

   The rules are in [Operations](operations.md#history).
5. Run the same command with `--apply --analyze`. It asks you to type the database name (`transit`).
6. Remove the four bucket settings from `.env` and start the poller with `docker compose --profile standalone up -d app poller`.

The first day holds only its hours from 09:00 JST, and the day the poller starts lacks the hours before its first poll.

## 10. Monitor the site from outside

`/health/ready` returns 200 when the app can query both databases and 503 when it cannot. Check `https://<hostname>/health/ready` every minute from outside the machine, and alert after five minutes of failures, because a machine cannot report its own outage. The app connects to ClickHouse only at startup, so if it was unreachable then, fix it with `docker compose --profile standalone restart app`.

## 11. Deliver the digest and the monthly report

The site can send a daily digest (yesterday's delays and worsening routes, to Slack or email) and a monthly council report (an email with an Excel attachment, pinned as a [snapshot](features/snapshots.md) before sending). The council report is a [frozen feature](features/audience.md#frozen-features) and gets nothing new.

1. Put the settings for the channels you use in `.env`, unquoted.

   | Setting | Content |
   | --- | --- |
   | `DELIVERY_SLACK_WEBHOOK_URL` | Only `https://hooks.slack.com/...`. The URL is a credential. |
   | `DELIVERY_SMTP_HOST`, `_PORT`, `_SECURITY`, `_USERNAME`, `_PASSWORD`, `_FROM` | The mail server. `_SECURITY` is `starttls` (default, 587) or `ssl` (465). Set both username and password, or neither. |
   | `DELIVERY_DIGEST_EMAIL_TO`, `DELIVERY_COUNCIL_EMAIL_TO` | Recipients, comma-separated. |

2. Recreate the container with `docker compose --profile standalone up -d app`, then turn on `scheduled_delivery_enabled` on the admin feature-flag page (or set `SCHEDULED_DELIVERY_ENABLED=true` in `.env`). While it is off nothing is sent.
3. Send once by hand to check the settings. `--to` takes `stdout`, `slack` or `email` and can repeat.

   ```bash
   docker compose --profile standalone exec app python gtfs_pipeline.py digest --to email
   docker compose --profile standalone exec app python gtfs_pipeline.py deliver-council-report
   ```

4. Add each line of [`deploy/standalone/delivery.crontab`](../deploy/standalone/delivery.crontab) to the host's crontab with this checkout's path, keeping only your channels in `--to`.

However often you run it, each channel gets the digest once a day and the report once per month and agency. The `delivery_log` table records it; to resend, delete that row.

Nothing is sent before its period is settled. An unsettled run logs the reason and exits 75. Send a missed day with `digest --day YYYY-MM-DD --final --to slack --to email`, and a month with `deliver-council-report --month YYYY-MM`. A failed channel logs its reason, the others still send, the command exits 1, and the next run resends.

## What is not automated

- Loading a timetable an agency republished: run `docker compose --profile standalone exec app python gtfs_pipeline.py refresh-static`.
- Copying and tidying the archive tarballs.
- Deleting old months from ClickHouse `updates`. [ops-monitoring-deploy.md](ops-monitoring-deploy.md) says how to turn it on.
- TLS and a public hostname: put your own reverse proxy in front and set `PUBLIC_BASE_URL` and `FORWARDED_HOPS`.

## Troubleshooting

- `docker compose --profile standalone ps -a` shows whether `app` and `poller` are running.
- If something does not start, read `docker compose --profile standalone logs app` (or `poller`). A missing `SESSION_SIGNING_KEY` shows up here too.
- If ingest falls behind, the poller log names the tarballs each run reads. To ingest an agency's whole archive by hand, run `docker compose --profile standalone exec poller python gtfs_pipeline.py ingest /app/archive/<id>/rt --agency-id <id>`.
