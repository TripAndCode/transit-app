# db/migrations

English | [日本語](README.ja.md)

The Postgres schema, as plain-SQL migrations. Read this before you add a migration or roll one back.

`db/migrate.py` applies them through `gtfs_pipeline.py migrate up|down`, which `make migrate` and `make migrate-down` wrap. `make migrate-down` refuses to run without `CONFIRM=1`, and takes `TARGET=<version>`. A deploy runs `gtfs_pipeline.py schema-up`, which migrates up and then applies the ClickHouse schema. ClickHouse has no migration chain: `db/clickhouse/schema.sql` is re-applied idempotently.

Each migration is a pair of files, `NNNN_name.up.sql` and `NNNN_name.down.sql`. `NNNN` is a zero-padded, strictly increasing four-digit version. The runner applies pending `.up.sql` files in filename order, one transaction per migration, and records each applied version in `schema_migrations`.

## Numbering

A new migration takes the next free number: one higher than the largest `NNNN` on disk. Two branches can claim the same number independently. Resolve that before merge: give the later-merged pair the next number that is actually free, so that no two migrations share one.

Never renumber a migration that has merged. The runner and every deployed database key off the number that shipped.

## Up/down pairing

Every `.up.sql` needs a `.down.sql` that undoes it. This holds even when the down side loses data (see `-- DESTRUCTIVE` below), or is a no-op placeholder for something truly irreversible. `migrate down` finds a version's down file by glob, and a missing one raises `FileNotFoundError` rather than silently doing nothing.

To change what a merged migration did, add a new migration instead of editing the old file. An applied migration never runs again. Editing a merged file leaves migrated databases on the old definition while fresh ones get the new one, and nothing reports the difference.

## The `-- DESTRUCTIVE` marker

A down migration that cannot be undone without losing data says so in its header. Dropping a column or table outright, or deleting rows that nothing can rebuild, are examples. One of its header comment lines starts with `-- DESTRUCTIVE`, followed by what is lost. The line itself must start with the marker once leading whitespace is stripped; a comment that only mentions the word does not count.

`db.migrate.migrate_down` refuses a marked down migration unless called with `force_destructive=True`. The CLI flag is `gtfs_pipeline.py migrate down --force-destructive`. The gate keeps an accidental or scripted rollback from discarding data as a side effect. One flag covers every marked migration down to `--target`; without it, nothing in the range runs.

`tests/unit/test_migration_destructive_markers.py` enforces the marker on every down file. A down file that drops a table or column, or deletes rows, must carry it, unless the table is one analyze rebuilds in full (`db.migrate.rebuildable_agg_tables`). The classifier, `db.migrate.data_losing_tables`, recognises only the statement shapes its docstring lists. Data loss through any other shape needs the line by hand.

`scripts/dev_upgrade.py` applies the same classifier to pending up files.

## On a database with a retention floor

The marker is judged as if there were no floor, because a migration file is written once for every database. A database where the `updates` prune has recorded a drop refuses more than the marker covers:

- `migrate down` refuses any down file that `data_losing_tables` flags, marked or not, without `--force-destructive`.
- `migrate up` applies nothing while a pending up file it flags has not been named by the owner, with `--allow-destructive-up` or `MIGRATE_ALLOW_DESTRUCTIVE_UP`.

`docs/ops-monitoring-deploy.md`, "The retention floor and the `updates` prune", says which migrations count and how the owner names one.

## `CONCURRENTLY` is not available here

`CREATE INDEX CONCURRENTLY` and `DROP INDEX CONCURRENTLY` cannot run inside a transaction block, and the runner wraps every migration in one. A migration that uses `CONCURRENTLY` fails at apply time with a "cannot run inside a transaction block" error.

An index that must be built on a large table without locking out writes is built outside `migrate up`, by a one-off script:

- The migration keeps a plain `CREATE INDEX IF NOT EXISTS`, which builds the index on a fresh database.
- On a database that already holds the data, `scripts/prebuild_indexes_concurrently.sql` builds the same name and definition `CONCURRENTLY` before the release is promoted. The migration then finds the index and skips the build.

An index belongs in that script, under a guard on its migration's version, when the migration builds it on a table that already exists. The script's header covers running it and recovering from a failed build. `tests/unit/test_prebuild_indexes_script.py` holds each statement to its migration's.

## Compatibility with releases that predate `0053`

`0062_hash_tokens_legacy_compat` keeps a release older than `0053_hash_tokens` working against the hashed `sessions` table:

- a trigger derives `sid_hash` for a row inserted with only the raw `sid`;
- `idx_sessions_sid` indexes the raw column that such a release looks rows up by.

They are needed for as long as such a release can serve against the database: during the deploy that applies `0053`, and after any rollback of the app to such a release.

Drop the trigger, its function and the index before the raw `sid` column, or in the same migration. The function reads `NEW.sid`, so dropping the column while the trigger exists makes every insert into `sessions` fail. Dropping them also ends any rollback of the app to a release older than `0053`, which could no longer sign anyone in.

## Follow-up: dropping the raw `sessions.sid` column

`0053_hash_tokens` added the `sid_hash` primary key but left the raw `sessions.sid` column in place, nullable. It holds the session ids of the rows that predate it, so that rolling `0053` back keeps those sessions working. The application never reads or writes the raw column, and new rows leave it NULL.

A follow-up migration can drop the column once the session middleware can no longer resolve any row that holds a raw value, that is, once every such session is past its `expires_at`. A suspended user's sessions still count, because lifting the suspension revives them.

`make check-hash-token-cleanup` runs `scripts/check_hash_token_cleanup.py`, a read-only check against the `DATABASE_URL` it is given. It exits non-zero once the raw column still exists but no resolvable row holds a raw value: the drop migration can then be written. That migration must also drop what `0062_hash_tokens_legacy_compat` installed on the raw column, before the column or with it (see "Compatibility with releases that predate `0053`" above). The report names whichever of those objects still exist.
