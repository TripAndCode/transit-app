# Admin control room

English | [日本語](admin-control-room.ja.md)

The `/admin/*` React routes (`RequireAdmin`-gated) and their `/api/admin/*`
backends. This file itself is served in-product by
`GET /api/admin/architecture/docs/admin-control-room` and listed by
`GET /api/admin/architecture/docs`, which read `docs/features/*.md` at
request time — no restart needed after this file changes. The listing holds the
English docs only: a `*.ja.md` translation is never listed on its own, and a
Japanese request for a doc is answered with its translation when one exists.
The language-switch line under the title is stripped before serving.

## Board

Route: `/admin` (index route under `/admin`), backed by `AdminBoardPage`,
which also renders the run timeline (`RunTimeline`) inline rather than as a
separate page.

Endpoint: `GET /api/admin/board`. Reads `agencies`, `agg_meta`, and
`agg_feed_health` for the collector tiles and freshness heatmap, plus
`pipeline_runs` for the day's run timeline (empty, not an error, when any of
these tables is absent or unreadable — each panel degrades on its own).
Heatmap rows carry their realtime feed's `upstream_host`
(`api.admin_board.upstream_host`) and arrive grouped by it; the page draws one
group per host, so agencies sharing a vendor host share one block, and a newest
day missing for every agency of a multi-agency host is stated once as that
host's.
Its staleness alerts come from `pipeline.health.aggregate_freshness`, the
check `GET /api/admin/ops` reads, so the board and Ops always name the same
agencies as behind; agencies never analyzed share one alert. The board holds
that answer for a few minutes per process, since staleness moves by whole
days and the page polls every few seconds; Ops reads it live.
The three ops collectors (`github`, `oracle_crawler`, `r2`, run
via `scripts/ops_status_page.py`) run off the request path in a worker
thread under a wall-clock budget; `github` reads a git
checkout at the path `OPS_STATUS_REPO` names (see `docs/operations.md` and
`.env.example`), not the database.

`POST /api/admin/runs` triggers a manual run and writes `pipeline_runs`
(see `api/admin_runs.py`).

An analyze run that rebuilds `agg_route_daily_dist`, the table the headline is
read from, in full because its method version or fingerprint moved (`make
analyze-all` after a `METHOD_VERSIONS` bump to it, or `FULL=1`) carries the
agency's headline before and after it: the council summary's on-time rate and
average delay, under the default on-time definition, over the service dates
the agency had built when the run began.
The run row keeps it (`pipeline_runs.rebuild_headline`); the bar's tooltip
shows it, and a list under the timeline names each such run of the day.
`pipeline/rebuild_headline.py` owns which runs count and why those dates.

Alert center: every admin page's header carries a bell (`AlertCenter`) over
the same board snapshot, with an unread count and a popover of its alerts
grouped by level. On `/admin` it adds no poll of its own (the board page
polls); elsewhere it polls the endpoint every minute. Acknowledging an alert
is shared by every admin on every device: `POST
/api/admin/board/alerts/{key}/ack` stores it for 7 days in `admin_alert_acks`
and audits it as `board_alert.ack`, and the board returns each alert's `key`
(`api.admin_board.alert_key`, over its level, code, params and link) with
whether it is `acked`. An alert whose figure changes (a lag that grows by a
day, a count that moves) gets a new key and reads as a new alert.

## Agencies health + diagnostics drawer

Route: `/admin/agencies`, backed by `AdminAgenciesPage`,
`AgencyDiagnosticsDrawer` and `AgencyRuns` (the stage cells, the step chain
and the run card).

Endpoints:
- `GET /api/admin/agencies` — every agency including soft-deleted, for the
  list.
- `POST /api/agencies` and `PATCH /api/agencies/{agency_id}` — the add and
  edit forms (admin-only, CSRF-checked, audited as `agency.created` and
  `agency.updated`). `alerts_url`, the agency's optional GTFS-RT Service
  Alerts feed, is fetched by the server, so it passes the same SSRF guard as
  `feed_url` (`pipeline.url_guard.validate_feed_url`) or the request is a 422;
  a blank one clears it. Only this admin shape carries it; the public agency
  list does not. What is read from it is in
  [annotations.md](annotations.md#service-alerts).
- `DELETE /api/agencies/{agency_id}` and `POST /api/agencies/{agency_id}/restore`
  — disable and restore (admin-only, CSRF-checked, audited as `agency.deleted`
  and `agency.restored`). Disabling is a soft delete that sets `deleted_at`;
  both are idempotent.
- `GET /api/admin/agencies/health` — fleet-wide health columns, plus each
  agency's timetable load day, whether a job is in flight for it, and its
  latest operator run step by step (`latest_run`). The page polls it every
  3s while an operator's run is in flight, every 30s while only another job
  (usually the cron sweep) holds an agency, and not at all otherwise.
- `GET /api/admin/agencies/{agency_id}/diagnostics` — the drawer's full
  bundle: freshness, RT field coverage, the monthly feed-quality scorecard,
  static version timeline, clamp history, weather station, and the two
  operator-edited policy tables.
- `PATCH /api/admin/agencies/{agency_id}/standards` and
  `PATCH /api/admin/agencies/{agency_id}/weights` — edit the policy tables.
  A standard's metric is `ewt_sec`, `vehicle_km_delivered_pct`,
  `on_time_pct` or `service_delivered_pct`; the last two take a percentage
  from 0 to 100.
- `POST /api/admin/agencies/{agency_id}/probe` — on-demand RT coverage
  probe.
- `POST /api/admin/agencies/{agency_id}/reanalyze` — single-agency ingest +
  analyze re-run.
- `POST /api/admin/agencies/{agency_id}/refresh-static` — reload the
  agency's timetable (static GTFS) through `refresh_static`, the function
  behind `gtfs_pipeline.py refresh-static`.
- `POST /api/admin/agencies/{agency_id}/update` — timetable reload, then
  ingest + analyze, as one background job that stops at its first failed
  step. The add form's 保存してセットアップ saves and then starts it.

The three run actions open an umbrella `pipeline_runs` row (`ingest`,
`static` or `update`) and file each step's row under it (`parent_run_id`).
A timetable step closes `ok` when it loaded a zip, `unchanged` when the
source had nothing newer, and `error` when the source could not be fetched
(an HTTP error, a network error, a URL that is not a valid http(s) URL or that
the guard rejected, an index page with no timetable link, a download that is
not a zip), with that reason on the run card; only `ok` moves the
load day. Each action answers 409 while any job is working on the agency, for
a disabled agency, and (the two timetable actions) for an agency with no
static URL or static strategy. The board's
`POST /api/admin/runs` takes the same guard when scoped to one agency.

"Nothing newer" means nothing newer than the zip that last loaded, as the
strategy's change manifest records it (`raw_archives_static/<agency_id>/_manifest.json`:
the loaded zip's sha256, and for `direct_url` the ETag/Last-Modified its
conditional GET sends).
That file can outlive the timetable tables, after a database restore or once
an agency's static rows are cleared, so a reload for an agency with no
timetable loaded sets the manifest aside and loads whatever the source serves.
If that still loads nothing, because the source sent no zip or the agency's
static URL or strategy was cleared after the press, the step closes `error`
rather than `unchanged`, and a chained update stops there.
The update runs the timetable step first because a `static_join` agency's
ingest step closes `error`, naming the timetable as the step to run, while the
agency has none loaded. The reanalyze action and an ingest run from the board
have no timetable step of their own, so for such an agency they record that
error.
For an agency that does have one, `gtfs_pipeline.py refresh-static --force`
(with `--agency-id <id>` for one agency, or without it for every configured
one) reloads it the same way. That is how a column the loader derives, such
as one a migration adds to the static tables, reaches a timetable whose
source has not changed. The page's buttons have no such option.

Tables read: `agencies`, `agg_meta`, `agg_route_daily`, `pipeline_runs`,
`rt_field_coverage_probes`, `agg_feed_health`, `feed_quality_monthly`, `static_trips`,
`static_calendar`, `static_calendar_dates`, `agg_static_version_summary`,
`agency_weather_stations`, `route_performance_standards`,
`ridership_weights`. The two editors write `route_performance_standards`
and `ridership_weights`; every write additionally records an
`admin_audit` entry.

### Feed-quality scorecard

The drawer's 月次フィード品質 section reads `feed_quality_monthly`, which
analyze keeps per agency and month (`pipeline/feed_quality.py`;
`DELAY_ANALYSIS.md` defines each figure). It shows the newest month in full,
with its days and the day its trips and stop events are counted through, then
the last six months' trips reported,
stop events, median message age, implausible share and grade, newest first. A
missing figure prints as a dash with its reason, never as 0. Trips reported
and the implausible share are the agencies board's own figures over the same
days.

The newest month's figures include the share of polls whose message was more
than 65 s old when captured. Above them sits the month's A–F grade, with each
criterion it misses and the figure that criterion was judged on (for field
coverage, each field that fell short, from `grade_failing_fields`), and, for a
month without a grade, each criterion whose figure is missing and why. The
diagnostics endpoint computes the grade from the stored figures as it reads them
(`pipeline/feed_quality_grade.py`); the thresholds are in `docs/methodology.md`.
No other endpoint carries the grade: `tests/unit/test_agency_feed_quality.py`
fails if any other route's declared `response_model` schema has a grade, or if
that route stops requiring an admin.

Below the other figures, the newest month states the daily GTFS-RT validator's
counts: the days validated of the month's window, the days the validator could
not run, and each rule that fired with its occurrences, polls and days. A month
with no validated day reads not validated, never no findings. The counts are
recorded, never graded. They come from `rt_validation_daily`, which the ML
store ingest fills (`docs/features/ml-forecast.md`).

After them come poll success, the feed's outage minutes with the longest, and
the collector's outage minutes, labelled as ours so an operator is not read as
answerable for our downtime; the six-month trend carries all three. None is
graded. `docs/methodology.md` defines them (`pipeline/poll_outages.py`).

### RT field-coverage verdicts

The drawer's RT field diagnostics show the agency's verdicts in
`rt_field_coverage_probes`. Service delivered, dwell and running time,
schedule-realism padding and headway quality read their RT-optional fields
only for an agency with a complete, unexpired, confirmed verdict, and an
expired verdict reads like a missing one. Three paths write a verdict, all
through `record_field_coverage_probe` with the same thresholds:

- the drawer's probe button (`POST .../probe`);
- `scripts/probe_rt_field_coverage.py --record`, run by hand;
- the daily renewal in `pipeline/rt_coverage_reprobe.py`.

The renewal probes every active `static_join` agency whose verdict is
missing, partial, expired, or within 14 days of expiring, or refuted by a
probe at least 20 hours old. It runs as the last pass of an unscoped `POST
/internal/cron/ingest` sweep (after the lock is released, like the weather
pass) and as `gtfs_pipeline.py reprobe_rt_coverage` (`make
reprobe-rt-coverage`). It only probes inside each agency's local service
window (07:00–20:00), and it records nothing from a poll with fewer than 20
stop_time_updates: a poll that small often carries arrivals on half its
updates, which would read as refuting `arr_delay`. A verdict it writes is
trusted for 180 days. When nothing is due or the window is closed it does
nothing and writes no run row, so a deployment needs one trigger in service
hours. Late morning suits every agency's feed.

Each agency it probes gets a `probe` row in `pipeline_runs`, drawn as its own
lane on the board; its rows count is the poll's stop_time_updates. The module
docstring of `pipeline/rt_coverage_reprobe.py` is the canonical list of how
that row closes: `ok` when a verdict was written; `skipped` when the poll was
too thin or the feed was repointed mid-probe; `error` when the feed could not
be fetched, was not a GTFS-RT feed, or the verdict could not be written. An
error page or an empty or truncated body counts as not a feed
(`is_feed_message` in `pipeline/strategies/_pb.py` tells one from a feed with
nothing running). One agency's failure never stops the next agency or the
sweep.

A refutation is rechecked once a day however often the trigger fires. Any
other attempt that wrote nothing (a thin poll, a broken feed) is retried after
a gap: an agency whose latest `probe` row started less than 3 hours ago is
passed over, whatever that row's status. A trigger that fires all day
therefore retries a struggling feed a few times across the service window,
and a feed too thin at 07:00 is tried again later the same day. A once-a-day
trigger never meets the gap. A database still without migration 0082 has no
`probe` rows, so there is no gap there; the run rows themselves are lost
until it is migrated, and the verdicts are still written.

## Users bulk/drawer

Route: `/admin/users` (list) and `/admin/users/:uid` (drawer overlaid via a
nested route, not a standalone page), backed by `AdminUsersPage` and
`AdminUserDetailPage`.

Endpoints:
- `GET /api/admin/users` — filtered, paged list.
- `GET /api/admin/users/{uid}` — one user's detail (drawer).
- `PATCH /api/admin/users/bulk` — role/suspend/approve a set of users at
  once.
- `PATCH /api/admin/users/{uid}` and `DELETE /api/admin/users/{uid}` —
  single-user edit and delete.
- `GET /api/admin/users/{uid}/sessions` and
  `DELETE /api/admin/users/{uid}/sessions/{sid_prefix}` — list and revoke
  active sessions, identified by a display-safe hash prefix.

Tables read/written: `users`, `sessions` (revoked on suspend and delete,
and one at a time), `oauth_identities`, `ask_conversations` (deleted on
delete). Every mutation records an `admin_audit` entry.

Sign-in is for administrators only, and there is no invite. An admin is an
address listed in `ADMIN_EMAILS`, created or promoted at its first OAuth
sign-in, or the break-glass local account (`DEFAULT_ADMIN_USERNAME` /
`DEFAULT_ADMIN_PASSWORD`). An existing account made admin here can sign in
too. Any other OAuth identity is refused with `not_admin` before anything is
written.

`DELETE /api/admin/users/{uid}` is a soft-delete. It anonymizes the row,
sets `users.deleted_at`, and deletes the user's `ask_conversations` (their
Notebook investigations), cascading to `ask_conversation_messages`. A deleted
user is terminal. A single or bulk PATCH that includes one, or a second DELETE,
each get a 409.
The list and drawer label the row Deleted and offer no Resume control.

The drawer's "Usage (last 30 days)" section reads
`GET /api/admin/users/{uid}/activity?days=30` (`days` 1–365): per route
template and agency, the requests and errors summed from
`user_activity_daily`. `UsageCountMiddleware` (`api/middleware/usage.py`)
counts every finished `/api/` request that matched a route, except the
sign-in flow, `/api/config`, the who-am-I read (`GET`/`HEAD` `/api/me`) and a
method the matched route doesn't serve (a 405); a session user lands here
(`api/activity.py`, flushed every 30 s). It stores route templates and days
only — never raw paths, query text, or finer timestamps.

## Ops

Route: `/admin/ops`, backed by `AdminOpsPage`.

Endpoint: `GET /api/admin/ops` — a read-only health snapshot with three
sub-checks, each degrading on its own (the response is still 200, and the
page shows that check as unknown rather than as healthy):
- migration status (`pipeline.health.migration_status`): the on-disk
  migration files against `schema_migrations`, as the latest applied
  version and how many are pending;
- aggregate freshness (`pipeline.health.aggregate_freshness`, read live —
  the board's staleness alerts come from the same check): per active agency,
  its last analyze time (`agg_meta`), the newest completed day in ClickHouse
  `updates`, how many days its newest `agg_route_daily` date trails that day
  and whether that makes it stale, and its recent clamp rate
  (`agg_feed_health`);
- the last deploy (`pipeline.deploys.latest_deploy`): the newest row of
  `deploys`, which `gtfs_pipeline.py schema-up` writes once it has brought a
  release's schema up. A row names the commit the image was built from
  (`GIT_SHA`, else `RAILWAY_GIT_COMMIT_SHA`; NULL when neither holds a commit
  hash) and the migrations that run applied. A rerun that applies nothing for
  the same commit adds no row, so a restart doesn't count as a release.
  `deploys_ok` separates "none recorded yet" (null, true) from a failed
  lookup (null, false). `make migrate`, which `scripts/dev_upgrade.py` runs,
  records nothing; only `schema-up` does.

The page shows a status strip for the migration and freshness checks, a line
under it for the last deploy (when its schema step ran, its commit linked to GitHub's
compare view against `main`, which lists what has merged since, and how many
migrations it applied), and a per-agency table (agency, last analyzed,
freshness, data through, implausible %).

## Architecture

Route: `/admin/architecture`, backed by `AdminArchitecturePage`.

The page shows a Mermaid data-flow diagram of `AGENTS.md`'s "Architecture
pointers", kept in sync with that section by hand (nothing derives it), and
an index of `docs/features/*.md` with the selected doc rendered beside it.

Endpoints:
- `GET /api/admin/architecture/docs` — every `docs/features/*.md` file's slug
  and `# Title`, sorted by filename; files holding only HTML comments or
  whitespace are left out.
- `GET /api/admin/architecture/docs/{slug}` — one doc's raw Markdown; a
  malformed slug, one that would resolve outside that directory, a missing
  file and a comment-only file each answer 404.

Both read the filesystem on every request and touch no database.

## Audit log

Route: `/admin/audit`, backed by `AdminAuditPage`.

Endpoint: `GET /api/admin/audit` — a single cursor-paged, filterable
timeline merging `admin_audit` (every admin mutation across this whole
surface, written through `api.admin_audit.record_admin_action`) with the
login/login-failure rows of `login_events` (mapped to `login.ok`/
`login.fail`). Admin mutations are recorded directly into `admin_audit`; the
other `login_events` kinds (a user's own logout, account creation, and a role
granted by seeding or `ADMIN_EMAILS`) are not part of this timeline.

## Feature flags

Route: `/admin/flags`, backed by `AdminFlagsPage`.

Endpoints:
- `GET /api/admin/flags` — every registered flag, resolved (value, source,
  env default, override provenance).
- `PATCH /api/admin/flags/{key}` — set or replace this flag's DB override;
  `reason` is mandatory.
- `DELETE /api/admin/flags/{key}` — clear this flag's DB override, returning
  it to its env resolution (the page's way back to the deployment's own
  setting). Idempotent: a flag with no override row succeeds unchanged. An
  unregistered key answers 404 on both writes.

Tables: reads and writes `feature_flags` (one row per overridden key,
upserted on PATCH and deleted on clear — no history, only the latest
reason/actor/timestamp per key). Every PATCH records an `admin_audit` entry
(`flag.set`), and a clear that removed a row records `flag.cleared`. Both
invalidate the flag cache immediately. See `pipeline/flags.py` for the
registry, precedence, and cache TTL, and `docs/operations.md`'s kill-switch section
for the full key list.

No flag closes the reader pages: they work signed out. Each admin route
carries its own `require_admin` dependency, and
`tests/unit/test_admin_route_guard.py` keeps every `/api/admin/*` route behind
it.

## Transfer pairs

Route: `/admin/transfers`, backed by `AdminTransfersPage`.

Endpoints:
- `GET /api/admin/transfer-pairs` — every pair, inactive ones included.
- `POST /api/admin/transfer-pairs` — create a pair; refused with 409 past
  `MAX_TRANSFER_PAIRS`.
- `PATCH /api/admin/transfer-pairs/{id}` — replace a pair's whole definition.
- `DELETE /api/admin/transfer-pairs/{id}` — delete a pair.

A pair names, for each side, an agency, a route code, an optional direction and
that operator's own stop ids, plus the walk between them and the day types it
is read on. A write is refused with 422 unless both agencies are live and the
loaded timetables have both routes and every stop id. Nothing matches a place
across operators.

Tables: reads and writes `transfer_pairs`. Every write records an `admin_audit`
entry in its own transaction (`transfer_pair.create`, `.update`, `.delete`,
with the row before and after). The Transfers board under Compare reads the
active pairs through `/api/{agency_id}/transfer-pairs`
(`api/routers/transfers.py`, `pipeline/reports/transfers.py`).

## Corridors

Route: `/admin/corridors`, backed by `AdminCorridorsPage`.

Endpoints:
- `GET /api/admin/corridors` — every corridor, inactive ones included, with its
  points as read now.
- `POST /api/admin/corridors` — create a corridor; refused with 409 past
  `MAX_CORRIDORS`.
- `PATCH /api/admin/corridors/{id}` — replace a corridor's whole definition.
- `DELETE /api/admin/corridors/{id}` — delete a corridor.

A corridor names two to thirty distinct places in order, found by the page's
place search. A write is refused with 422 when a place has no stop now, naming
it. The form edits a corridor's places as they read now, so a place a rebuild
moved is saved under its new id ([corridors.md](corridors.md)).

Tables: reads and writes `corridors` and `corridor_points`. Every write records
an `admin_audit` entry in its own transaction (`corridor.create`, `.update`,
`.delete`, with the row before and after). The corridor screen reads the active
corridors through `/api/corridors` (`api/routers/corridors.py`,
`pipeline/reports/corridors.py`).

## Pilot evaluations

Route: `/admin/experiments`, backed by `AdminExperimentsPage`.

Endpoints:
- `GET /api/admin/experiments` — every experiment, inactive ones included,
  with its routes.
- `POST /api/admin/experiments` — create an experiment; refused with 409 past
  `MAX_EXPERIMENTS`.
- `PATCH /api/admin/experiments/{id}` — replace an experiment's whole
  definition.
- `DELETE /api/admin/experiments/{id}` — delete an experiment.

An experiment names a period of at most 365 days (`api.range.MAX_RANGE_DAYS`), a pre-period of 7 to 366
days, an optional post-period, one to twenty routes with at least one treated,
and an optional hub place. A write is refused with 422 for an unknown operator
or a hub place with no stop, naming it ([experiments.md](experiments.md)). An
edit that names the hub as last written keeps the stops kept then, so it
stands after a rebuild of the places moved the place's id; `refresh_hub`,
which the form sends when the hub is picked from the search, reads them again.
The list and every write's response show the place holding those stops now,
and the form flags a hub none of whose stops is in a place.

Tables: reads and writes `experiments`, `experiment_routes` and
`experiment_hub_stops`. Every write records an `admin_audit` entry in its own
transaction (`experiment.create`, `.update`, `.delete`, with the row and its
routes before and after). A soft-deleted operator's routes stay listed so an
admin can remove them, but a write naming one is refused.

## Ridership data

Route: `/admin/ridership`, backed by `AdminRidershipPage`.

Endpoints:
- `POST /api/admin/ridership/preview` — parse an upload and report what an
  import would store; writes nothing.
- `POST /api/admin/ridership/imports` — parse the same upload again and store
  its rows as one import.
- `GET /api/admin/ridership/imports` — every import, newest first.
- `DELETE /api/admin/ridership/imports/{id}` — delete an import and its rows.
- `GET /api/admin/ridership/imports/{id}/coverage` — each route's coverage by
  one import.

Both POSTs take the CSV as the raw `text/csv` body, capped before it is read, and
the provenance (`agency_id`, `source_kind`, `label`, `period_start`,
`period_end`) as query parameters. A whole-file refusal, a period that runs
backwards or past 366 days, or an unknown operator answers 422 (413 for size)
with a machine `code` and the `columns` concerned, which the page renders in the
reader's language. [ridership.md](ridership.md) has the CSV format, what
is stored and the k ≥ 10 rule.

Tables: reads and writes `ridership_imports` and `ridership_observations`.
An import and a delete each record an `admin_audit` entry in their own
transaction (`ridership.import`, `ridership.delete`, with the import's
provenance row and never its observations).

## Annotations

No page of its own: an admin clicks a day on Time's trend chart, or presses
Enter or Space on it, to open that day's notes (`AnnotationNotePanel`), then adds,
edits or deletes one there ([annotations.md](annotations.md)).

Endpoints:
- `POST /api/admin/annotations` — create a note for `agency_id`.
- `PATCH /api/admin/annotations/{id}` — replace a note's whole content; it stays
  with its agency.
- `DELETE /api/admin/annotations/{id}` — delete a note.

A note names its scope (`agency`, or `route` with the route's code in
`scope_id`), its first and last service dates, a title of at most 120
characters and a body of at most 2,000. A write is refused with 422 unless the
agency is live, the dates are in order and, for a route note, the route is the
agency's: in its loaded timetable or in its observations of the last
`ROUTE_OBSERVED_DAYS` (400) days (`agg_route_daily`), so a retired route can be
noted. A replacement that keeps its route is not
checked again. Readers see every note anonymously through
`GET /api/{agency_id}/annotations`, so a note holds nothing internal-only.

Tables: reads and writes `annotations`. Every write records an `admin_audit`
entry in its own transaction (`annotation.create`, `.update`, `.delete`, with
the row before and after).

## Snapshots

No page of its own: an admin takes a snapshot from the Export menu of the
council report, the Routes table or a route's page, or by printing the council
report, and lists or deletes them through the API ([snapshots.md](snapshots.md)).

Endpoints:
- `POST /api/admin/snapshots` — compute the named screen's responses for the
  given scope and store them; answers the id and its `/s/{id}` page.
- `GET /api/admin/snapshots` — newest first, without the payloads.
- `DELETE /api/admin/snapshots/{id}` — remove one for good.

Tables: reads and writes `snapshots`. A create records `snapshot.create` and a
delete `snapshot.delete` in `admin_audit`, each with the screen, agency,
scope and method version, never the stored figures.

## Report card issues

No page of its own: an admin issues or withdraws a month's route report cards
from **Routes** → "Report cards" ([route-report-card.md](route-report-card.md)).

Endpoints (under `/api/admin/agencies/{agency_id}/report-card-issues`):
- `POST` with `month` and an optional `note` — store the closed month's cards,
  definition and grading rules as they stand. Refuses an open month (422),
  aggregates not yet built through the month's last day (409
  `aggregates_behind`), and a month already issued (409 `already_issued`).
- `POST /{issue_id}/withdraw` with a required `reason` — mark the issue
  withdrawn; the month can then be issued again.

Tables: writes `report_card_issues` and `route_report_cards`, never updating
an issue's cards or deleting a row. An issue records `report_card.issue` in
`admin_audit` with the month, route count and grade counts; a withdrawal
records `report_card.withdraw` with its reason.

## Ask ops

Route: `/admin/ask`, backed by `AdminAskOpsPage`.

Endpoints:
- `GET /api/admin/ask/queries` — paged query log. Notebook card and follow-up
  rows are left out unless the `route` filter asks for `card_signed_in`,
  `card_signed_out` or `followup`, as the funnel leaves them out.
- `GET /api/admin/ask/funnel` — stage/success counts for the router; notebook
  card dispatches and follow-ups are not part of it.
- `GET /api/admin/ask/tools` — the notebook's usage signal: per tool, the card
  dispatches signed in and signed out, the follow-ups that used its result as
  context, the failures among them, the mean latency of its card dispatches and
  the mean latency of its follow-ups, over the trailing `DEFAULT_RANGE_DAYS`
  JST days (`from`/`to`/`agency_id` narrow it). The page titles its table with
  the window the response reports and shows it above the query log. A NULL tool
  covers card names no handler answers to and follow-ups on an answer that came
  from no tool.

Tables: reads `ask_query_log`. Notebook rows carry no user id, conversation id,
arguments or text; whether a card ran signed in or out is the only fact kept
about its caller, and a follow-up row carries only its context tool, latency and
numeric-guard verdict. They fall under the table's 90-day
retention (`pipeline/retention.py`).

## Usage

Route: `/admin/usage`, backed by `AdminUsagePage`.

Endpoint: `GET /api/admin/usage` (`days` 1–400, default 30; optional
`agency_id`, 1 to the int4 maximum) — requests per route template per day over the trailing `days`
JST days ending today, split by whether the caller was signed out or signed
in. The response gives the window (`from`/`to`), the per-route
totals (`route`, `method`, `signed_out`, `signed_in`, `errors`,
ordered by total requests descending), and the per-day totals, zero-filled for
every day in the window. Either source table missing (a deployment behind on
migrations) degrades to an empty contribution rather than a 500.

Tables: `signed_out` reads `anonymous_activity_daily`; `signed_in` reads
`user_activity_daily`, summed over every user. This is the
reader signal from `docs/features/audience.md`: readers never sign in, so
`anonymous_activity_daily` is the only server-side count of how much the
notebook itself is used, and it holds no caller identity at all, only route
templates and counts. A signed-out caller can put any agency id in the path,
so a signed-out request that failed is counted under no agency; the `agency_id`
filter therefore leaves out signed-out errors.
