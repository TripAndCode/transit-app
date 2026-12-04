---
name: postgres-perf
description: Performance patterns and known traps for this repo's Postgres/PostGIS/pgvector DB and ClickHouse `updates` store. Use when optimizing queries, adding aggregates, or diagnosing slow endpoints.
---

# Postgres + ClickHouse performance — transit-app

Postgres (major version pinned by `db/Dockerfile`) + PostGIS + pgvector + pg_trgm holds `agg_*`/OLTP/PostGIS/pgvector data.
The raw GTFS-RT `updates` fact table (hundreds of millions of rows, and
growing) lives in ClickHouse
instead (a Postgres `updates` table is kept only as a rollback safety net; no
production code writes to or reads from it). MergeTree/partition-key/
ORDER-BY-key advice applies to the ClickHouse `updates` — its `ORDER BY (agency_id,
captured_at, route_code, trip_id, stop_sequence)` is why route-scoped probes need
a date bound (see below) and why `route_code` needed `allow_nullable_key=1` to
become Nullable.

## Proven patterns
- Daily aggregates beat per-row scans. Analytical endpoints read per-day aggregate
  tables (`agg_stop_daily`, `agg_route_daily`, `agg_route_stop_daily`,
  `agg_feed_health`, …) instead of scanning raw observations — a per-day
  aggregate turns an O(rows) scan into an O(days) read.
  Build aggregates in the analyze step. The default (`time_band=all`, no
  service/route filter) request on every
  read endpoint serves from an `agg_*` table — but a `time_band`/custom-threshold/
  narrow-ctx filter falls back to a live ClickHouse scan of `updates` (see
  `pipeline/reports/filters.py::_dedup_cte_ch`); those live-fallback paths are
  where a new perf trap is most likely to show up first, not the fast path.
- Most departure `agg_*` tables are built in ClickHouse (`pipeline/ch_aggregates.py`)
  over `pipeline/db.py::build_dedup_ch_sql`; `agg_feed_health` and
  `agg_route_headway_daily` run their own ClickHouse SQL from `analyze.py`.
  `analyze()` streams the stop visits
  (`build_stop_visits_ch_sql`, arrivals paired with departures) in blocks into the
  `_analyze_visits` TEMP table (`ON COMMIT DROP`) for its two readers,
  `agg_route_daily_dwell_run` and `agg_route_segment_runtime`, and only for
  agencies that build them; each builds with one server-side
  `INSERT ... SELECT` over it, so a full rebuild's rows never pass through Python; never `.query()`, which buffers the whole
  result in memory, scaling with the agency's row count.
  Exception: `agg_stop_routes` is finalized in ClickHouse from `stop_route_days`,
  which reads every `updates` row rather than the dedup — the dedup is
  pre-filtered by the delay clamp below, which would silently drop stops whose
  every observation was NULL/implausible delay (a real, non-trivial share of keys).
- Data-quality clamp lives in `build_dedup_ch_sql` (`MAX_PLAUSIBLE_DELAY_SEC`,
  120min): frozen/stale-feed delay spikes (e.g. 976min) are dropped before any
  averaging, so they can't skew means/counts on any surface.
- ClickHouse route-scoped probes must be date-bounded. `route_code` is the 3rd
  sort-key column behind an unconstrained `captured_at`, so an unbounded
  `WHERE route_code = ...` forces a full-partition scan (hundreds of millions
  of rows, hundreds of milliseconds to low seconds) even for a route that
  doesn't exist. `api/routers/map.py`'s
  route_trips/route_stop_profile bound to
  `max_captured_at(ch, agency_id) - 30 days` — a route ingested but not yet
  analyzed is by definition within the last cron cycle, so 30 days loses
  nothing real for those. route_shape (`pipeline/reports/map.py::compute_route_shape`)
  is bounded by the request's own date filter instead, and uses that 30-day window
  only as its fallback when the filtered window has no observations.
  `pipeline/query/tools.py`'s `_is_route_registered`
  needs a different bound: a fixed 30-day window there would report a real,
  merely-idle route as unregistered (see its docstring), so it derives the
  bound from `agg_route_daily`'s own analyze horizon for the agency instead —
  and when the agency has no `agg_route_daily` rows at all yet (no horizon to
  derive), it scans unbounded with an execution-time cap and fails open on
  timeout rather than bounding by a guessed constant.
- Prefer `ORDER BY captured_at DESC LIMIT 1` over `maxOrNull(captured_at)` for a
  single-agency max: `captured_at` is the 2nd sort-key column, so the `LIMIT 1`
  form is index-served while the aggregate form is a full per-agency scan.
  See `api/clickhouse.py::max_captured_at`.

## Known traps
- `GROUP BY` binds the input column, not the output alias. A COALESCE-sentinel
  aggregate (e.g. `COALESCE(service_type, '∅')`) must `GROUP BY` the same COALESCE
  expression — grouping by the bare column duplicates the PK and aborts analyze.
- Sargable rewrites don't always help: when filter columns are correlated (e.g.
  `agency_id` with a time column), the planner's row estimate stays off whatever the
  predicate's shape. Benchmark before assuming an index/sargable win.
- `service_type` can be NULL, and `route_code` is Nullable too (both ClickHouse and
  the underlying GTFS-RT feeds); a typed aggregate that neither COALESCEs nor
  filters them silently drops the NULL rows. Check whether a new
  aggregate/live-fallback query needs the COALESCE-sentinel or an explicit filter.
- ClickHouse's `quantileExact`/`round()` do not reproduce Postgres semantics.
  `quantileExact` is a positional pick (`sorted[floor(q*n)]`); Postgres's
  `PERCENT_RANK()` uses min-rank ties — they silently disagree whenever the
  column has ties (common: `dep_delay` is dominated by exact-zero and
  clamped/rounded values). `round()` is round-half-to-even vs Postgres's
  round-half-away-from-zero. See `pipeline/reports/rankings.py::_ranking_live`
  (rank()/count() window functions) and its `_round2`/`_round1` helpers.
- A ClickHouse JOIN of the observations to a small table can be planned with
  the sides swapped, building the hash table from the observation scan. On
  agency-scale scans that costs several times the read itself. The API client
  turns `query_plan_join_swap_table` off (`api/clickhouse.py`). A JOIN on
  several String keys is also slow to probe at that scale; a live filed read
  joins the schedule archive on one `cityHash64` of them instead
  (`archive_key` in `pipeline/static_archive.py::_archive_join`, which
  `observation_rows(live_form=True)` uses).
- A ClickHouse `Array(String)` parameter cannot contain `None` — a Nullable
  column's NULL value must be filtered out in Python before it reaches a
  `col IN {param:Array(String)}` binding, or the query raises a DatabaseError.

## DB safety
- Dev Postgres (the instance `DATABASE_URL` names — not necessarily `compose.yml`'s
  `:5433`; see `AGENTS.md`) and dev ClickHouse (`docker compose exec clickhouse`,
  hundreds of millions of real rows) are EXPLAIN/SELECT only for agents, except
  through the two sanctioned paths of the dev-database rule in `AGENTS.md`
  (`scripts/dev_upgrade.py` runs `make migrate` and `make ch-bootstrap` there).
  `db/clickhouse/bootstrap.py` describes operator maintenance.
- Tests run against throwaway Postgres `:5544` (built from `db/`, needs
  PostGIS+pgvector+pg_trgm) and throwaway ClickHouse `:8124` (`make ch-test`).
  `RUN_CH_INTEGRATION=1` + the `CLICKHOUSE_*` env vars gate the ClickHouse-touching
  tests — see `transit-app-gotchas` for the exact env block.
- The API's async ClickHouse client (`api/clickhouse.py::get_ch_client`) runs
  `readonly=2` — it only ever `SELECT`s, every write/DDL path goes through
  `pipeline/clickhouse.py`'s sync client instead. It's a per-request default on
  that client object, not server-side enforcement — a future call site passing
  its own `settings={...}` to `ch.query(...)` can still lift it; a genuinely
  read-only CH user/profile is the only thing that would survive that.
- Both client factories take a `CLICKHOUSE_SECURE` env var (default `false`,
  plaintext HTTP) — set it for any non-local ClickHouse, and move
  `CLICKHOUSE_PORT` to match (e.g. 8443) since an explicit port defeats
  clickhouse-connect's own port-based TLS inference.
- `api/routers/internal.py`'s cron ingest+analyze job and `gtfs_pipeline.py`'s
  CLI ingest/ingest_live/analyze/analyze_all commands all take the same
  shared Postgres advisory lock (`pipeline.locks.INGEST_ANALYZE_LOCK_KEY`),
  narrowing (not closing) the window for a double poke, or a poke
  overlapping a scheduled CLI run, to double-`ingest_live` every agency
  (ClickHouse has no `ON CONFLICT DO NOTHING`). Per-CLI-invocation, not
  job-level: production runs `ingest`/`load_static`/`analyze` as separate
  per-agency processes, each independently acquiring/releasing the lock, so
  a poke can still land *between* two of them. On a miss, `ingest`/`analyze`
  log a warning and exit `EX_TEMPFAIL` (75) — self-healing, since a hard
  exit(1) there would abort the whole remaining per-agency shell loop —
  while `analyze_all`/`ingest_live` (nothing shell-loops over those) still
  fail loudly with exit 1, per their documented contract.
- Benchmark via `PERF_DEBUG_ENABLED` + `scripts/perf_bench.py`.
