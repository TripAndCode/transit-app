# Weather station registration runbook

English | [日本語](weather-station-runbook.ja.md)

How an operator turns on the rain-vs-dry delay comparison for one agency. Read it when you give an agency its
weather station, or when the rain panel on Why stays empty.

## Why a person picks the station

The station that stands for a service area is a judgement about geography, and GTFS cannot supply it. An agency
that crosses a mountain pass may want the inland station even though its depot is nearer the coast.

- An operator fills `agency_weather_stations` by hand, like `ridership_weights` and `route_performance_standards`.
  No agent or pipeline writes it, and the dev databases stay read-only for agents.
- An agency with no row gets no weather figure. `/weather_delay` returns `available: false`, and the app never
  guesses the nearest station.

## Step 1: find the station id

JMA (気象庁) publishes the AMeDAS station list at `https://www.jma.go.jp/bosai/amedas/const/amedastable.json`. It
is one JSON object keyed by five-digit station id:

```json
"31312": {
  "type": "A",
  "elems": "11111111",
  "lat": [40, 49.3],
  "lon": [140, 46.1],
  "alt": 3,
  "kjName": "青森",
  "knName": "アオモリ",
  "enName": "Aomori"
}
```

- Search `kjName` for the town nearest the service area. The key, here `31312`, is the station id.
- The id must be exactly five digits. `_STATION_ID_RE` in `pipeline/weather.py` refuses anything else before it
  builds a URL.
- Any station type that reports precipitation works. Ingest reads precipitation and temperature only. A station
  without temperature still gives rows, with the temperature columns left NULL.
- Use `kjName` as the station name.

## Step 2: find the agency_id

This is a plain `SELECT`. Run it yourself against the target database.

```sql
SELECT agency_id, agency_name FROM agencies WHERE agency_name ILIKE '%<name>%';
```

## Step 3: insert the row

```sql
INSERT INTO agency_weather_stations (agency_id, station_id, station_name, source, note)
VALUES (<agency_id>, '<station_id>', '<station_name>', 'jma_amedas', '<note>');
```

- `note` is public. `/weather_delay` returns it word for word to every caller, signed in or not. Say why this
  station stands for the service area. Never put contract terms, contact details or staff names in it.
- An example note, for 青森市バス on station `31312`:
  「青森市バスの運行区域は青森市街地に集中しており、青森地方気象台（AMeDAS 31312・青森）が最も近い代表観測点のため採用。」
- `source` defaults to `'jma_amedas'`, the only source ingest knows (`WEATHER_SOURCE`).
- `agency_id` is the primary key, so an agency has one station. Several agencies may share a station.
- To move an agency to another station, update its row instead:

  ```sql
  UPDATE agency_weather_stations
  SET station_id = '<station_id>', station_name = '<station_name>', note = '<note>'
  WHERE agency_id = <agency_id>;
  ```

On a standalone install, run the SQL through
`docker compose --profile standalone exec standalone-db psql -U transit transit`.

## Step 4: turn on ingest

The `weather_ingest_enabled` flag is off by default. It gates every fetch from JMA, and also the "Rain vs. dry
average delay" panel on Why. It is one switch for the whole fleet. Ingest only fetches the stations that a row of a
non-deleted agency points at, so the flag needs no per-agency scope.

- Turn it on at `/admin/flags`. No restart is needed.
- Or set `WEATHER_INGEST_ENABLED=true` in the environment and restart. An override on the flags page wins over the
  env var, and the page's Source column shows which one is in force.

Turning the flag off stops the fetches and hides the panel. Stored rows stay.

## Step 5: keep it fetched

JMA keeps only the last five days (`PUBLICATION_WINDOW_DAYS`). A day that leaves that window before ingest fetches
it is gone for good, so ingest has to run at least once every five days. It never fetches today; it walks whole days ending
yesterday.

- **Full deployment:** the scheduled `POST /internal/cron/ingest` runs the weather pass after the feed ingest,
  within `CRON_INGEST_BUDGET_SEC`. Only the fleet-wide call does. A run scoped to agencies, an analyze-only run, or
  a run started from the admin board skips weather.
- **Standalone:** nothing schedules it. Add a daily line to the host's crontab, with this checkout's path:

  ```cron
  30 6 * * * cd /path/to/transit-app && PATH=/usr/local/bin:/usr/bin:/bin docker compose --profile standalone exec -T app python gtfs_pipeline.py ingest_weather >>"$HOME/transit-weather.log" 2>&1
  ```

- **Backfill now:** run `make ingest-weather`. It writes, so it is an operator step. Put the variables after the
  target, because the Makefile's `.env` outranks an env prefix:

  ```bash
  make ingest-weather DAYS=5 DATABASE_URL=<target database URL>
  ```

`DAYS` above five is clamped to the window. Each run records a `weather` row in `pipeline_runs`, and the command
exits 1 when any station failed.

## Confirming it worked

All of these only read.

- Rows arrive in `weather_daily_observations` for the station after the next scheduled run or backfill.
- The log says `weather: wrote N of M station-days examined`. If it says
  `weather: ingest disabled (source=...); skipping weather ingest`, the source is `override` (the flags page) or
  `env (WEATHER_INGEST_ENABLED)`.
- `GET /api/{agency_id}/weather_delay` returns `available: true` once one service day in range matches an
  observation. Expect `low_confidence: true` at first. It clears when both the wet and the dry side have enough
  days and observations (`pipeline/reports/weather.py`).

## Where the code lives

- `db/migrations/0042_weather_observations.up.sql`: the two tables, and why the station table is hand-filled.
- `pipeline/weather.py`: the fetch, the flag check and `ingest_weather()`.
- `pipeline/reports/weather.py`: the rain-vs-dry comparison behind `/weather_delay`.
- `api/routers/internal.py`: `_run_weather_ingest`, the scheduled pass.
- `gtfs_pipeline.py`: `cmd_ingest_weather`, the CLI behind `make ingest-weather`.
