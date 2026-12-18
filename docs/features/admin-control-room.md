# Admin control room

English | [日本語](admin-control-room.ja.md)

The admin job: keep the feeds flowing and the figures trustworthy for readers, who never sign in
([audience.md](audience.md)). Each page below lists its route, endpoints and tables, and the rules that are easy
to break.

- Every `/admin/*` page sits behind `RequireAdmin`, and every `/api/admin/*` route has its own `require_admin`
  (`tests/unit/test_admin_route_guard.py`).
- Every admin write records an `admin_audit` entry (`api.admin_audit.record_admin_action`); the action names
  follow the endpoints.

## Board

Route `/admin` (`AdminBoardPage`). Tables: `agencies`, `agg_meta`, `agg_feed_health`, `pipeline_runs`, `users`,
`schema_migrations`, `admin_alert_acks`.

- `GET /api/admin/board`: Collector tiles, freshness heatmap, alerts, today's runs.
- `GET /api/admin/runs?date=`: One JST day of runs.
- `POST /api/admin/runs`: Start the ingest + analyze sweep, all live agencies or one. `pipeline.run`.
- `POST /api/admin/board/alerts/{key}/ack`: Acknowledge an alert for all admins for 7 days. `board_alert.ack`.

- Staleness alerts come from `pipeline.health.aggregate_freshness`, as on Ops, cached 5 minutes. An alert's key
  covers its figure, so a lag that grows a day reads as new. The header bell (`AlertCenter`) reads the same
  snapshot.
- A run started here never fetches weather. Scoped to one agency, it takes the run actions' 409 guard. A missing
  table gives an empty panel.
- A full rebuild of `agg_route_daily_dist` stores the headline before and after in
  `pipeline_runs.rebuild_headline`.

## Agencies health + diagnostics drawer

Route `/admin/agencies`. Tables: `agencies`, `agg_meta`, `pipeline_runs`,
`rt_field_coverage_probes`, `agg_feed_health`, `feed_quality_monthly`, `static_*`, `agg_static_version_summary`,
`agency_weather_stations`, `route_performance_standards`, `ridership_weights`.

- `GET /api/admin/agencies`: Every agency, soft-deleted included.
- `POST /api/agencies`, `PATCH /api/agencies/{id}`, `DELETE /api/agencies/{id}`, `POST /api/agencies/{id}/restore`:
  Add, edit, soft-delete, restore. `agency.created`, `.updated`, `.deleted`, `.restored`.
- `GET /api/admin/agencies/health`: Fleet health, load day, running job, latest operator run.
- `GET /api/admin/agencies/{id}/diagnostics`: The drawer's data.
- `PATCH .../standards`, `PATCH .../weights`: Edit the two policy tables. `agency.standards_updated`, `.weights_updated`.
- `POST .../probe`: Probe RT field coverage. `agency.probed`.
- `POST .../reanalyze`: Ingest + analyze. `agency.reanalyze_requested`.
- `POST .../refresh-static`: Reload the timetable. `agency.static_refresh_requested`.
- `POST .../update`: Timetable reload, then ingest + analyze; stops at the first failure. `agency.update_requested`.

- `alerts_url` is the optional Service Alerts feed ([annotations.md](annotations.md#service-alerts)). It passes
  `feed_url`'s SSRF guard or the request is a 422, and only the admin shape returns it.
- Run actions open an umbrella `pipeline_runs` row with each step under it. Each is a 409 while any job works on
  the agency or it is disabled; the timetable actions also when it has no static URL or strategy.
- A timetable step closes `ok` (loaded a zip), `unchanged` (nothing newer than the change manifest) or `error`.
  Only `ok` moves the load day. With no timetable loaded the manifest is ignored.
- `update` loads the timetable first: a `static_join` agency's ingest fails without one.
- **Trap:** a column the loader derives reaches an unchanged timetable only through
  `gtfs_pipeline.py refresh-static --force` (`--agency-id <id>` for one). The page has no button for it.

### Feed-quality scorecard

The drawer's 月次フィード品質 section reads `feed_quality_monthly` (`pipeline/feed_quality.py`): the newest month in
full, then six months of trend. `docs/delay-analysis.md` defines each figure. `docs/methodology.md` holds the grade
thresholds and the outage figures.

- A missing figure prints as a dash with its reason, never 0.
- The newest month carries its A–F grade, computed at read time (`pipeline/feed_quality_grade.py`).
  **Only the diagnostics endpoint carries a grade** (`tests/unit/test_agency_feed_quality.py`).
- Validator counts (`rt_validation_daily`), poll success and outage minutes (`pipeline/poll_outages.py`) are never
  graded. A month with no validated day reads "not validated". The collector's minutes are labelled as ours.

### RT field-coverage verdicts

Service delivered, dwell and running time, schedule padding and headway quality read their RT-optional fields only
for an agency with a complete, unexpired, confirmed verdict in `rt_field_coverage_probes`. Writers all use
`record_field_coverage_probe`: the probe button, `scripts/probe_rt_field_coverage.py --record`, and the renewal in
`pipeline/rt_coverage_reprobe.py`.

The renewal runs after an unscoped `POST /internal/cron/ingest` sweep, in the standalone poller's hourly thread
and as `make reprobe-rt-coverage`:

- It probes each active `static_join` agency whose verdict is missing, partial, expired, within 14 days of
  expiring, or refuted by a probe 20+ hours old, skipping one probed in the last 3 hours.
- It probes only in 07:00–20:00 local time. **A deployment needs at least one trigger in service hours.**
- It ignores a poll with under 20 stop_time_updates. Verdicts last 180 days.
- Each probe is a `probe` run row on the board. One agency's failure never stops the rest.

## Users bulk/drawer

Route `/admin/users`, with `/admin/users/:uid` as a drawer. Tables: `users`, `sessions`,
`oauth_identities`, `ask_conversations`, `user_activity_daily`.

- `GET /api/admin/users`, `GET /api/admin/users/{uid}`: List; one user.
- `PATCH /api/admin/users/bulk`: Role, suspend or approve a set. `user.bulk_patched`.
- `PATCH /api/admin/users/{uid}`, `DELETE /api/admin/users/{uid}`: Edit; soft-delete. `user.updated`, `.deleted`.
- `GET /api/admin/users/{uid}/sessions`, `DELETE .../sessions/{sid_prefix}`: Sessions by hash prefix; revoke. `user.session_revoked`.
- `GET /api/admin/users/{uid}/activity?days=30`: Requests and errors per route template and agency (1–365 days).

- **Sign-in is for administrators only:** an address in `ADMIN_EMAILS`, created at its first OAuth sign-in, or the
  break-glass account (`DEFAULT_ADMIN_USERNAME`/`DEFAULT_ADMIN_PASSWORD`). Any other OAuth identity is refused
  with `not_admin` before anything is written.
- Suspend and delete revoke sessions. Delete anonymizes the row and removes `ask_conversations`.
- **A deleted user is terminal:** a PATCH naming one, or a second DELETE, is a 409.
- Signed-in activity keeps route templates and days only (`api/activity.py`).

## Ops

Route `/admin/ops` (`AdminOpsPage`). Tables: `schema_migrations`, `agg_meta`, `agg_route_daily`,
`agg_feed_health`, `deploys`.

- `GET /api/admin/ops`: Read-only snapshot of three checks.

A failed check shows as unknown, never healthy.

- **Migrations** (`pipeline.health.migration_status`): applied version, pending count.
- **Aggregate freshness** (`pipeline.health.aggregate_freshness`, live): per active agency, last analyze, how far
  `agg_route_daily` trails the newest completed day in `updates`, recent clamp rate.
- **Last deploy** (`pipeline.deploys.latest_deploy`): written by `gtfs_pipeline.py schema-up`, not `make migrate`,
  with the commit and migrations applied. A rerun that applies nothing adds no row. `deploys_ok` tells "none
  recorded" (null, true) from a failed lookup (null, false).

## Architecture

Route `/admin/architecture` (`AdminArchitecturePage`). No tables; it renders these guides.

- `GET /api/admin/architecture/docs`, `GET /api/admin/architecture/docs/{slug}`: Each `docs/features/*.md` slug and
  `# Title`; one doc's Markdown.

- Files are read per request. The listing is English; a Japanese request gets the `*.ja.md` twin, language
  switch stripped. A comment-only file is left out; a bad slug or a missing or comment-only file is a 404.
- The Mermaid diagram follows `AGENTS.md`'s "Architecture pointers"; update it by hand.

## Audit log

Route `/admin/audit` (`AdminAuditPage`). Tables: `admin_audit`, `login_events`.

- `GET /api/admin/audit`: Cursor-paged, filterable.

It merges `admin_audit` with sign-ins and failures (`login.ok`, `login.fail`); other `login_events` kinds are out.

## Feature flags

Route `/admin/flags` (`AdminFlagsPage`). Table: `feature_flags`.

- `GET /api/admin/flags`: Every registered flag, resolved.
- `PATCH /api/admin/flags/{key}`: Set the database override; `reason` required. `flag.set`.
- `DELETE /api/admin/flags/{key}`: Clear it, idempotent. `flag.cleared` only when a row was removed.

- An unregistered key is a 404. `pipeline/flags.py` owns the registry, precedence and cache; `docs/operations.md`
  lists the keys. No flag closes the reader pages.

## Transfer pairs

Route `/admin/transfers`. Table: `transfer_pairs`.

- `GET`, `POST` (409 past `MAX_TRANSFER_PAIRS`), `PATCH /{id}` (replaces the definition) and `DELETE /{id}` on
  `/api/admin/transfer-pairs`. Audited as `transfer_pair.create`, `.update`, `.delete`.

- Each side names an agency, route code, optional direction and that operator's own stop ids. A write is a 422
  unless both agencies are live and hold the routes and stops.
- Pair, corridor, experiment and annotation writes audit the row before and after, in their own transaction.

## Corridors

Route `/admin/corridors`. Tables: `corridors`, `corridor_points`.

- `GET`, `POST` (409 past `MAX_CORRIDORS`), `PATCH /{id}` (replaces the definition) and `DELETE /{id}` on
  `/api/admin/corridors`. Audited as `corridor.create`, `.update`, `.delete`.

A corridor names two to thirty distinct places in order; a write is a 422 when a place has no stop now
([corridors.md](corridors.md)).

## Pilot evaluations

Route `/admin/experiments`. Tables: `experiments`, `experiment_routes`,
`experiment_hub_stops`.

- `GET`, `POST` (409 past `MAX_EXPERIMENTS`), `PATCH /{id}` (replaces the definition) and `DELETE /{id}` on
  `/api/admin/experiments`. Audited as `experiment.create`, `.update`, `.delete`.

A period is at most `api.range.MAX_RANGE_DAYS` days, with a pre-period of 7 to 366 days, an optional post-period,
one to twenty routes (at least one treated) and an optional hub place. A write is a 422 for an unknown operator
or a hub with no stop ([experiments.md](experiments.md)). A soft-deleted operator's routes are refused.

## Ridership data

Route `/admin/ridership`. Tables: `ridership_imports`, `ridership_observations`.

- `POST /api/admin/ridership/preview`: Parse an upload, write nothing.
- `POST /api/admin/ridership/imports`: Store the rows as one import. `ridership.import`.
- `GET /api/admin/ridership/imports`: Every import.
- `DELETE /api/admin/ridership/imports/{id}`: Delete an import and its rows. `ridership.delete`.
- `GET /api/admin/ridership/imports/{id}/coverage`: Per-route coverage.

Both POSTs take the raw CSV body, capped before reading, with provenance (`agency_id`, `source_kind`,
`label`, `period_start`, `period_end`) as query parameters. A bad file, a period running backwards or past 366
days, or an unknown operator is a 422 with a machine `code`; an oversized body is a 413. Audit keeps provenance only. Format and the k ≥ 10 rule: [ridership.md](ridership.md).

## Annotations

No page. An admin clicks a day on Time's trend chart ([annotations.md](annotations.md)). Table: `annotations`.

- `POST`, `PATCH /{id}` (replaces content, keeps the agency) and `DELETE /{id}` on `/api/admin/annotations`.
  Audited as `annotation.create`, `.update`, `.delete`.

A write is a 422 unless the agency is live and the dates are in order. A route note's route must be in the
agency's timetable or in `agg_route_daily` within `ROUTE_OBSERVED_DAYS` days; a PATCH keeping its route is not
rechecked.

## Snapshots

No page. A snapshot is taken from an Export menu ([snapshots.md](snapshots.md)). Table: `snapshots`.

- `POST /api/admin/snapshots` (returns the id and `/s/{id}`), `GET /api/admin/snapshots` (no payloads),
  `DELETE /api/admin/snapshots/{id}`. Audited as `snapshot.create`, `snapshot.delete`.

Audit entries hold screen, agency, scope and method version, never figures.

## Report card issues

No page. An admin issues or withdraws a month's cards from **Routes** → "Report cards"
([route-report-card.md](route-report-card.md)). Tables: `report_card_issues`, `route_report_cards`.

- `POST /api/admin/agencies/{id}/report-card-issues`: Store a closed month's cards (`month`, optional `note`). `report_card.issue`.
- `POST .../report-card-issues/{issue_id}/withdraw`: Withdraw (`reason` required); the month can be reissued. `report_card.withdraw`.

An open month is a 422; aggregates not built through its last day, a 409 `aggregates_behind`; a month already
issued, a 409 `already_issued`. Issued cards are never updated or deleted.

## Ask ops

Route `/admin/ask` (`AdminAskOpsPage`). Table: `ask_query_log`, kept 90 days (`pipeline/retention.py`).

- `GET /api/admin/ask/queries`: Paged log. Card and follow-up rows only under the `route` filter `card_signed_in`, `card_signed_out` or `followup`.
- `GET /api/admin/ask/funnel`: Free-text router stage counts, no cards or follow-ups.
- `GET /api/admin/ask/tools`: Notebook usage per tool over the trailing `DEFAULT_RANGE_DAYS` JST days.

**Notebook rows carry no user id, conversation id, arguments or text**, only whether a card ran signed in. A
follow-up row keeps its context tool, latency and numeric-guard verdict.

## Usage

Route `/admin/usage` (`AdminUsagePage`). Tables: `anonymous_activity_daily`, `user_activity_daily`.

- `GET /api/admin/usage`: Requests per route template per day, signed out and in, over the trailing `days` JST days (1–400, default 30); optional `agency_id`.

- `anonymous_activity_daily` is the only server-side count of how much the app is read, with no caller identity
  ([audience.md](audience.md)).
- Failed signed-out requests count under no agency, since a caller can put any agency id in the path, so the
  `agency_id` filter omits them.

## Model evaluation

Route `/model` (`ModelPage`), behind `RequireAdmin`. Tables: `ml_evaluations`, `ml_live_evaluations`.

- `GET /api/ml/evaluations`: Evaluated weeks, the newest week's detail, the newest live scorecard.

See [ml-forecast.md](ml-forecast.md).
