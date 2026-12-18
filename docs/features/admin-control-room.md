# Admin control room

English | [日本語](admin-control-room.ja.md)

What each admin page is for, and the route, endpoints and tables behind it. Read the section for a page
before you change it or its `/api/admin/*` endpoints.

- Every `/admin/*` page sits behind `RequireAdmin`.
- Every `/api/admin/*` route carries its own `require_admin` dependency. `tests/unit/test_admin_route_guard.py`
  keeps every one of them behind it.
- Every admin write records an `admin_audit` entry through `api.admin_audit.record_admin_action`. The action
  names are in each section below.

## Board

Route: `/admin` (`AdminBoardPage`). It draws the day's run timeline inline.

| Endpoint | What it does |
|---|---|
| `GET /api/admin/board` | One snapshot: collector tiles, the freshness heatmap, alerts and today's runs. |
| `GET /api/admin/runs?date=YYYY-MM-DD` | One JST day of runs, oldest first. Today by default. |
| `POST /api/admin/runs` | Start the cron ingest + analyze sweep, for every live agency or one (`api/admin_runs.py`). Audited as `pipeline.run`. |
| `POST /api/admin/board/alerts/{key}/ack` | Acknowledge an alert for every admin on every device, for 7 days. Audited as `board_alert.ack`. |

Tables: `agencies`, `agg_meta`, `agg_feed_health`, `pipeline_runs`, `users` (accounts awaiting AI access),
`schema_migrations` and `admin_alert_acks`.

- Each panel degrades on its own. A missing or unreadable table gives an empty panel, not an error.
- Heatmap rows are grouped by their realtime feed's host (`api.admin_board.upstream_host`). A newest day missing
  for every agency on one host is stated once, as the host's.
- Staleness alerts come from `pipeline.health.aggregate_freshness`, the check Ops reads. Both pages therefore
  name the same agencies as behind. Agencies never analyzed share one alert.
- The board caches that check for 5 minutes per process, because staleness moves by whole days and the page
  polls every 10 seconds. Ops reads it live.
- The `github` collector (`scripts/ops_status_page.py`) runs in a worker thread under a time budget. It reads
  the git checkout that `OPS_STATUS_REPO` names, not the database (`docs/operations.md`).
- At most once every 10 minutes, a board read closes runs whose process died.
- A run started here never fetches weather. Scoped to one agency, it takes the same 409 guard as the agency run
  actions.
- An analyze run that rebuilds `agg_route_daily_dist` in full stores the agency's headline before and after it
  in `pipeline_runs.rebuild_headline`. The timeline shows it. `pipeline/rebuild_headline.py` owns which runs
  count and over which dates.
- **Alert center:** every admin page's header has a bell (`AlertCenter`) over the same snapshot. It polls once a
  minute, except on `/admin`, where the board page already polls.
- An alert's `key` (`api.admin_board.alert_key`) covers its level, code, params and link. An alert whose figure
  changes, such as a lag that grows by a day, gets a new key and reads as new.

## Agencies health + diagnostics drawer

Route: `/admin/agencies` (`AdminAgenciesPage` and its diagnostics drawer).

| Endpoint | What it does |
|---|---|
| `GET /api/admin/agencies` | Every agency, soft-deleted ones included. |
| `POST /api/agencies`, `PATCH /api/agencies/{agency_id}` | Add and edit an agency. CSRF-checked. Audited as `agency.created` and `agency.updated`. |
| `DELETE /api/agencies/{agency_id}`, `POST /api/agencies/{agency_id}/restore` | Soft-delete (`deleted_at`) and restore. Both are idempotent. Audited as `agency.deleted` and `agency.restored`. |
| `GET /api/admin/agencies/health` | Fleet health columns, each agency's timetable load day, whether a job holds it, and its latest operator run step by step. |
| `GET /api/admin/agencies/{agency_id}/diagnostics` | The drawer: freshness, RT field coverage, the feed-quality scorecard, timetable versions, clamp history, weather station and the two policy tables. |
| `PATCH /api/admin/agencies/{agency_id}/standards` | Edit `route_performance_standards` (`agency.standards_updated`). |
| `PATCH /api/admin/agencies/{agency_id}/weights` | Edit `ridership_weights` (`agency.weights_updated`). |
| `POST /api/admin/agencies/{agency_id}/probe` | Probe RT field coverage now (`agency.probed`). |
| `POST /api/admin/agencies/{agency_id}/reanalyze` | Ingest + analyze one agency (`agency.reanalyze_requested`). |
| `POST /api/admin/agencies/{agency_id}/refresh-static` | Reload the timetable through `refresh_static`, the function behind `gtfs_pipeline.py refresh-static` (`agency.static_refresh_requested`). |
| `POST /api/admin/agencies/{agency_id}/update` | Timetable reload, then ingest + analyze, as one job that stops at its first failed step (`agency.update_requested`). The add form's 保存してセットアップ saves, then starts it. |

Tables: `agencies`, `agg_meta`, `agg_route_daily`, `pipeline_runs`, `rt_field_coverage_probes`,
`agg_feed_health`, `feed_quality_monthly`, `static_trips`, `static_calendar`, `static_calendar_dates`,
`agg_static_version_summary`, `agency_weather_stations`, `route_performance_standards` and `ridership_weights`.

- `alerts_url` is the agency's optional GTFS-RT Service Alerts feed. The server fetches it, so it passes the same
  SSRF guard as `feed_url` (`pipeline.url_guard.validate_feed_url`), or the request is a 422. A blank value
  clears it. Only the admin shape returns it, never the public agency list. What is read from it is in
  [annotations.md](annotations.md#service-alerts).
- A standard's metric is `ewt_sec`, `vehicle_km_delivered_pct`, `on_time_pct` or `service_delivered_pct`. The
  last two take a percentage from 0 to 100.
- The page polls the health endpoint every 3 seconds while an operator's run is in flight. It polls every 30
  seconds while only another job, usually the cron sweep, holds an agency, and not at all otherwise.

Run actions (`reanalyze`, `refresh-static`, `update`):

- Each opens an umbrella `pipeline_runs` row (`ingest`, `static` or `update`) and files each step's row under it
  (`parent_run_id`).
- Each answers 409 while any job works on the agency, or when the agency is disabled. The two timetable actions
  also answer 409 when the agency has no static URL or static strategy.
- A timetable step closes `ok` when it loaded a zip, `unchanged` when the source had nothing newer, and `error`
  when the source could not be fetched or held no zip. The run card shows the reason. Only `ok` moves the load
  day.
- "Nothing newer" is judged against the strategy's change manifest
  (`raw_archives_static/<agency_id>/_manifest.json`). It holds the loaded zip's sha256 and, for `direct_url`,
  the ETag and Last-Modified for its conditional GET.
- The manifest can outlive the timetable tables, after a database restore or once static rows are cleared. So a
  reload for an agency with no timetable loaded ignores the manifest and loads whatever the source serves. If
  that still loads nothing, the step closes `error`, not `unchanged`, and an `update` stops there.
- `update` runs the timetable step first, because a `static_join` agency's ingest step fails while it has no
  timetable loaded. `reanalyze` and an ingest run from the board have no timetable step, so for such an agency
  they record that error.
- **Trap:** a column the loader derives, such as one a migration adds to the static tables, reaches an unchanged
  timetable only through `gtfs_pipeline.py refresh-static --force`. Add `--agency-id <id>` for one agency. The
  page has no such button.

### Feed-quality scorecard

The drawer's 月次フィード品質 section reads `feed_quality_monthly`, which analyze keeps per agency and month
(`pipeline/feed_quality.py`). `docs/delay-analysis.md` defines each figure. `docs/methodology.md` holds the grade
thresholds and the outage figures.

- It shows the newest month in full, then a six-month trend, newest first.
- A missing figure prints as a dash with its reason, never as 0.
- Trips reported and the implausible share are the agencies board's own figures over the same days.
- The newest month carries its A–F grade, each criterion it misses and the figure judged. An ungraded month lists
  each missing figure and why. The diagnostics endpoint computes the grade at read time
  (`pipeline/feed_quality_grade.py`).
- **Only this endpoint carries the grade.** `tests/unit/test_agency_feed_quality.py` fails if any other route's
  `response_model` has a grade, or if this route stops requiring an admin.
- The daily GTFS-RT validator's counts come from `rt_validation_daily`, which the ML store ingest fills
  (`docs/features/ml-forecast.md`). They are recorded, never graded. A month with no validated day reads "not
  validated", never "no findings".
- Poll success, the feed's outage minutes and the collector's outage minutes (`pipeline/poll_outages.py`) are not
  graded. The collector's minutes are labelled as ours, so an operator is not held answerable for our downtime.

### RT field-coverage verdicts

The drawer shows the agency's verdicts in `rt_field_coverage_probes`. Service delivered, dwell and running time,
schedule padding and headway quality read their RT-optional fields only for an agency with a complete,
unexpired, confirmed verdict. An expired verdict counts as missing.

Every path writes through `record_field_coverage_probe`, with the same thresholds:

- the drawer's probe button (`POST .../probe`);
- `scripts/probe_rt_field_coverage.py --record`, run by hand;
- the renewal in `pipeline/rt_coverage_reprobe.py`.

The renewal:

- runs as the last pass of an unscoped `POST /internal/cron/ingest` sweep, after the lock is released, in the
  standalone poller's hourly thread, and as `gtfs_pipeline.py reprobe_rt_coverage`
  (`make reprobe-rt-coverage`);
- probes each active `static_join` agency whose verdict is missing, partial, expired or within 14 days of
  expiring, or refuted by a probe at least 20 hours old;
- probes only inside each agency's local service window, 07:00–20:00. With nothing due or the window closed, it
  does nothing and writes no run row. **A deployment needs at least one trigger in service hours.** Late morning
  suits every feed;
- records nothing from a poll with fewer than 20 stop_time_updates. A poll that small often carries arrivals on
  half its updates, which would read as refuting `arr_delay`;
- writes verdicts trusted for 180 days;
- passes over an agency whose latest `probe` row started less than 3 hours ago, whatever its status. A refutation
  is rechecked once a day however often the trigger fires, and a thin poll or a broken feed is retried a few
  times across the window.

Each probed agency gets a `probe` row in `pipeline_runs`, drawn as its own lane on the board. Its row count is
the poll's stop_time_updates. The module docstring of `pipeline/rt_coverage_reprobe.py` is the canonical list of
how that row closes (`ok`, `skipped`, `error`). An error page, or an empty or truncated body, is not a feed
(`is_feed_message` in `pipeline/strategies/_pb.py`). One agency's failure never stops the next agency or the
sweep.

## Users bulk/drawer

Route: `/admin/users` (`AdminUsersPage`). `/admin/users/:uid` (`AdminUserDetailPage`) is a drawer over the list,
through a nested route.

| Endpoint | What it does |
|---|---|
| `GET /api/admin/users` | Filtered, paged list. |
| `GET /api/admin/users/{uid}` | One user, for the drawer. |
| `PATCH /api/admin/users/bulk` | Change role, suspend or approve a set of users (`user.bulk_patched`). |
| `PATCH /api/admin/users/{uid}` | Edit one user (`user.updated`). |
| `DELETE /api/admin/users/{uid}` | Soft-delete one user (`user.deleted`). |
| `GET /api/admin/users/{uid}/sessions` | Active sessions, each identified by a display-safe hash prefix. |
| `DELETE /api/admin/users/{uid}/sessions/{sid_prefix}` | Revoke one session (`user.session_revoked`). |
| `GET /api/admin/users/{uid}/activity?days=30` | The drawer's usage: requests and errors per route template and agency (`days` 1–365). |

Tables: `users`, `sessions`, `oauth_identities`, `ask_conversations` and `user_activity_daily`.

- **Sign-in is for administrators only, with no invite.** An admin is an address in `ADMIN_EMAILS`, created or
  promoted at its first OAuth sign-in, or the break-glass local account (`DEFAULT_ADMIN_USERNAME` /
  `DEFAULT_ADMIN_PASSWORD`). An existing account made admin here can sign in too. Any other OAuth identity is
  refused with `not_admin` before anything is written.
- Suspending and deleting revoke the user's sessions.
- Delete anonymizes the row, sets `users.deleted_at`, and deletes the user's `ask_conversations`, which cascades
  to `ask_conversation_messages`.
- **A deleted user is terminal.** A single or bulk PATCH that includes one, or a second DELETE, gets a 409. The
  list labels the row Deleted and offers no Resume control.
- `UsageCountMiddleware` (`api/middleware/usage.py`) counts every finished `/api/` request that matched a route.
  It skips the sign-in flow, `/api/config`, the who-am-I read (`GET`/`HEAD` `/api/me`) and a 405.
- A signed-in request lands in `user_activity_daily` (`api/activity.py`, flushed every 30 seconds). It stores route
  templates and days only, never raw paths, query text or finer timestamps.

## Ops

Route: `/admin/ops` (`AdminOpsPage`).

| Endpoint | What it does |
|---|---|
| `GET /api/admin/ops` | A read-only health snapshot of three checks. |

The three checks degrade on their own. The response stays 200, and the page shows a failed check as unknown, not
as healthy.

- **Migrations** (`pipeline.health.migration_status`): the migration files on disk against `schema_migrations`,
  as the latest applied version and how many are pending.
- **Aggregate freshness** (`pipeline.health.aggregate_freshness`, read live): per active agency, its last analyze
  (`agg_meta`), the newest completed day in ClickHouse `updates`, how far its newest `agg_route_daily` day trails
  that, and its recent clamp rate (`agg_feed_health`).
- **Last deploy** (`pipeline.deploys.latest_deploy`): the newest row of `deploys`.
  - `gtfs_pipeline.py schema-up` writes the row once it has brought a release's schema up. `make migrate`, which
    `scripts/dev_upgrade.py` runs, records nothing.
  - The row names the commit the image was built from (`GIT_SHA`, else `RAILWAY_GIT_COMMIT_SHA`, else NULL) and
    the migrations it applied.
  - A rerun that applies nothing for the same commit adds no row, so a restart doesn't count as a release.
  - `deploys_ok` tells "none recorded yet" (null, true) from a failed lookup (null, false).

The page links the deploy's commit to GitHub's compare view against `main`, which lists what has merged since.

## Architecture

Route: `/admin/architecture` (`AdminArchitecturePage`).

| Endpoint | What it does |
|---|---|
| `GET /api/admin/architecture/docs` | Every `docs/features/*.md` file's slug and `# Title`, sorted by file name. |
| `GET /api/admin/architecture/docs/{slug}` | One doc's Markdown. |

Tables: none. Both endpoints read the files on every request, so an edited doc shows without a restart.

- The listing holds the English docs only. A Japanese request gets a doc's `*.ja.md` translation when one exists.
  The language-switch line is stripped before serving.
- A file holding only HTML comments or whitespace is left out. A malformed slug, one that would resolve outside
  that directory, a missing file and a comment-only file each answer 404.
- The page's Mermaid data-flow diagram follows `AGENTS.md`'s "Architecture pointers". Nothing derives it, so
  update it by hand when that section changes.

## Audit log

Route: `/admin/audit` (`AdminAuditPage`).

| Endpoint | What it does |
|---|---|
| `GET /api/admin/audit` | One cursor-paged, filterable timeline. |

Tables: `admin_audit` and `login_events`.

The timeline merges every `admin_audit` entry with the sign-in and failed sign-in rows of `login_events`, shown as
`login.ok` and `login.fail`. The other `login_events` kinds, such as a user's own logout, are not part of it.

## Feature flags

Route: `/admin/flags` (`AdminFlagsPage`).

| Endpoint | What it does |
|---|---|
| `GET /api/admin/flags` | Every registered flag, resolved: value, source, env default and override provenance. |
| `PATCH /api/admin/flags/{key}` | Set or replace the flag's database override. `reason` is required. Audited as `flag.set`. |
| `DELETE /api/admin/flags/{key}` | Clear the override, so the flag returns to the deployment's own setting. Idempotent. Audited as `flag.cleared` only when a row was removed. |

Tables: `feature_flags`, one row per overridden key with only its latest reason, actor and time.

- An unregistered key answers 404 on both writes.
- Both writes clear the flag cache at once. `pipeline/flags.py` owns the registry, precedence and cache TTL.
  `docs/operations.md` lists the keys.
- No flag closes the reader pages. They work signed out.

## Transfer pairs

Route: `/admin/transfers` (`AdminTransfersPage`).

| Endpoint | What it does |
|---|---|
| `GET /api/admin/transfer-pairs` | Every pair, inactive ones included. |
| `POST /api/admin/transfer-pairs` | Create a pair. 409 past `MAX_TRANSFER_PAIRS`. |
| `PATCH /api/admin/transfer-pairs/{id}` | Replace a pair's whole definition. |
| `DELETE /api/admin/transfer-pairs/{id}` | Delete a pair. |

Tables: `transfer_pairs`. Each write is audited in its own transaction as `transfer_pair.create`, `.update` or
`.delete`, with the row before and after.

- Each side names an agency, a route code, an optional direction and that operator's own stop ids. The pair adds
  the walk between them and the day types it is read on.
- A write is a 422 unless both agencies are live and the loaded timetables hold both routes and every stop id.
  Nothing matches a place across operators.
- The Transfers board under Compare reads the active pairs through `/api/{agency_id}/transfer-pairs`
  (`api/routers/transfers.py`).

## Corridors

Route: `/admin/corridors` (`AdminCorridorsPage`).

| Endpoint | What it does |
|---|---|
| `GET /api/admin/corridors` | Every corridor, inactive ones included, with its places as they read now. |
| `POST /api/admin/corridors` | Create a corridor. 409 past `MAX_CORRIDORS`. |
| `PATCH /api/admin/corridors/{id}` | Replace a corridor's whole definition. |
| `DELETE /api/admin/corridors/{id}` | Delete a corridor. |

Tables: `corridors` and `corridor_points`. Each write is audited in its own transaction as `corridor.create`,
`.update` or `.delete`, with the row before and after.

- A corridor names two to thirty distinct places in order, found by the page's place search.
- A write is a 422 when a place has no stop now, naming it.
- The form edits the places as they read now, so a place a rebuild moved is saved under its new id
  ([corridors.md](corridors.md)).

## Pilot evaluations

Route: `/admin/experiments` (`AdminExperimentsPage`).

| Endpoint | What it does |
|---|---|
| `GET /api/admin/experiments` | Every experiment, inactive ones included, with its routes. |
| `POST /api/admin/experiments` | Create an experiment. 409 past `MAX_EXPERIMENTS`. |
| `PATCH /api/admin/experiments/{id}` | Replace an experiment's whole definition. |
| `DELETE /api/admin/experiments/{id}` | Delete an experiment. |

Tables: `experiments`, `experiment_routes` and `experiment_hub_stops`. Each write is audited in its own
transaction as `experiment.create`, `.update` or `.delete`, with the row and its routes before and after.

- An experiment names a period of at most `api.range.MAX_RANGE_DAYS` days, a pre-period of 7 to 366 days, an
  optional post-period, one to twenty routes with at least one treated, and an optional hub place.
- A write is a 422 for an unknown operator or a hub place with no stop, naming it
  ([experiments.md](experiments.md)).
- The hub keeps the stops saved with it, so it survives a places rebuild that moves its id. `refresh_hub`, sent
  when the hub is picked from the search, reads them again.
- A soft-deleted operator's routes stay listed so an admin can remove them, but a write naming one is refused.

## Ridership data

Route: `/admin/ridership` (`AdminRidershipPage`).

| Endpoint | What it does |
|---|---|
| `POST /api/admin/ridership/preview` | Parse an upload and report what an import would store. Writes nothing. |
| `POST /api/admin/ridership/imports` | Parse the same upload again and store its rows as one import (`ridership.import`). |
| `GET /api/admin/ridership/imports` | Every import, newest first. |
| `DELETE /api/admin/ridership/imports/{id}` | Delete an import and its rows (`ridership.delete`). |
| `GET /api/admin/ridership/imports/{id}/coverage` | Each route's coverage by one import. |

Tables: `ridership_imports` and `ridership_observations`. The audit entry holds the import's provenance row,
never its observations.

- Both POSTs take the CSV as the raw request body, capped before it is read. The provenance (`agency_id`,
  `source_kind`, `label`, `period_start`, `period_end`) comes as query parameters.
- A whole-file refusal, a period that runs backwards or past 366 days, or an unknown operator answers 422, and an
  oversized body 413. Each carries a machine `code` and the `columns` concerned, which the page shows in the
  reader's language.
- [ridership.md](ridership.md) has the CSV format, what is stored and the k ≥ 10 rule.

## Annotations

No page of its own. An admin clicks a day on Time's trend chart, or presses Enter or Space on it, to open that
day's notes. There they add, edit or delete one ([annotations.md](annotations.md)).

| Endpoint | What it does |
|---|---|
| `POST /api/admin/annotations` | Create a note for `agency_id`. |
| `PATCH /api/admin/annotations/{id}` | Replace a note's whole content. It stays with its agency. |
| `DELETE /api/admin/annotations/{id}` | Delete a note. |

A note's scope is `agency`, or `route` with the route code in `scope_id`. [annotations.md](annotations.md)
gives the field limits.

Tables: `annotations`. Each write is audited in its own transaction as `annotation.create`, `.update` or
`.delete`, with the row before and after.

- A write is a 422 unless the agency is live and the dates are in order.
- A route note's route must be the agency's: in its loaded timetable, or in `agg_route_daily` within the last
  `ROUTE_OBSERVED_DAYS` days. A retired route can therefore be noted. A PATCH that keeps its route is not checked
  again.
- Readers see every note through `GET /api/{agency_id}/annotations`, without signing in, so a note holds nothing
  internal-only.

## Snapshots

No page of its own. An admin takes a snapshot from the Export menu of the council report, the Routes table or a
route's page, or by printing the council report ([snapshots.md](snapshots.md)).

| Endpoint | What it does |
|---|---|
| `POST /api/admin/snapshots` | Compute the named screen's responses for the scope and store them. Returns the id and its `/s/{id}` page. |
| `GET /api/admin/snapshots` | Newest first, without the payloads. |
| `DELETE /api/admin/snapshots/{id}` | Remove one for good. |

Tables: `snapshots`. A create is audited as `snapshot.create` and a delete as `snapshot.delete`, each with the
screen, agency, scope and method version, never the stored figures.

## Report card issues

No page of its own. An admin issues or withdraws a month's route report cards from **Routes** → "Report cards"
([route-report-card.md](route-report-card.md)).

| Endpoint | What it does |
|---|---|
| `POST /api/admin/agencies/{agency_id}/report-card-issues` | Store a closed month's cards, definition and grading rules as they stand. Takes `month` and an optional `note`. Audited as `report_card.issue`, with the month, route count and grade counts. |
| `POST /api/admin/agencies/{agency_id}/report-card-issues/{issue_id}/withdraw` | Mark an issue withdrawn, with a required `reason`. The month can then be issued again. Audited as `report_card.withdraw`, with the reason. |

Tables: `report_card_issues` and `route_report_cards`. Nothing updates an issue's cards or deletes a row.

- An open month is a 422.
- Aggregates not yet built through the month's last day are a 409 `aggregates_behind`.
- A month already issued is a 409 `already_issued`.

## Ask ops

Route: `/admin/ask` (`AdminAskOpsPage`).

| Endpoint | What it does |
|---|---|
| `GET /api/admin/ask/queries` | Paged query log. Notebook card and follow-up rows appear only when the `route` filter asks for `card_signed_in`, `card_signed_out` or `followup`. |
| `GET /api/admin/ask/funnel` | Stage and success counts for the free-text router. Card dispatches and follow-ups are not part of it. |
| `GET /api/admin/ask/tools` | The notebook's usage per tool, over the trailing `DEFAULT_RANGE_DAYS` JST days. `from`, `to` and `agency_id` narrow it. |

Tables: `ask_query_log`, kept for 90 days (`pipeline/retention.py`).

- Per tool, the usage counts card dispatches signed in and signed out, follow-ups that used its result, failures,
  and the mean latency of each. A NULL tool covers card names no handler answers and follow-ups on an answer that
  used no tool.
- **Notebook rows carry no user id, conversation id, arguments or text.** Whether a card ran signed in is the only
  fact kept about its caller. A follow-up row keeps only its context tool, latency and numeric-guard verdict.

## Usage

Route: `/admin/usage` (`AdminUsagePage`).

| Endpoint | What it does |
|---|---|
| `GET /api/admin/usage` | Requests per route template per day, signed out and signed in, over the trailing `days` JST days (1–400, default 30). An optional `agency_id` narrows it. |

Tables: `anonymous_activity_daily` (signed out) and `user_activity_daily` (signed in, summed over every user).

- The response gives the window, per-route totals ordered by total requests, and per-day totals zero-filled over
  the window.
- A missing source table, on a deployment behind on migrations, contributes nothing rather than a 500.
- Readers never sign in, so `anonymous_activity_daily` is the only server-side count of how much the app is read
  (`docs/features/audience.md`). It holds route templates and counts, never a caller's identity.
- A signed-out caller can put any agency id in the path, so a failed signed-out request is counted under no
  agency. The `agency_id` filter therefore leaves out signed-out errors.

## Model evaluation

Route: `/model` (`ModelPage`). It sits outside `/admin`, behind the same `RequireAdmin`, and the admin
navigation links to it.

| Endpoint | What it does |
|---|---|
| `GET /api/ml/evaluations` | Every week the ML workbench evaluated, newest first, the newest week's detail, and the newest live scorecard. |

Tables: `ml_evaluations`, `ml_live_evaluations` and `agencies`. The `ml_forecast` flag says whether the forecast
is in use. The workbench and its scorecards are in [ml-forecast.md](ml-forecast.md).
