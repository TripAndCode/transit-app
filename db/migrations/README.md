# db/migrations

English | [日本語](README.ja.md)

The Postgres schema, as plain-SQL migrations. Read this before adding or rolling back one.

`gtfs_pipeline.py migrate up|down` applies them (`make migrate`; `make migrate-down` needs `CONFIRM=1` and takes `TARGET=<version>`). A deploy runs `schema-up`: migrate up, then re-apply `db/clickhouse/schema.sql`, since ClickHouse has no migration chain.

Each migration is a pair, `NNNN_name.up.sql` and `NNNN_name.down.sql`, with a zero-padded, increasing version. Up files apply in order, one transaction each.

## Numbering

A new migration takes the number one above the largest on disk. If two branches claim one number, renumber the later-merged pair before merging. Never renumber a merged one.

## Up/down pairing

Every up file needs a down file, even a no-op for something irreversible. To change what a merged migration did, add a new one: editing a merged file leaves migrated databases on the old definition and fresh ones on the new.

## The `-- DESTRUCTIVE` marker

A down file that loses data carries a header line starting with `-- DESTRUCTIVE`, then what is lost.

`migrate down` refuses a marked file without `--force-destructive`. One flag covers every marked file down to `--target`; without it nothing in the range runs.

`tests/unit/test_migration_destructive_markers.py` requires the marker on any down file that drops a table or column or deletes rows, except for tables analyze rebuilds in full. The classifier, `db.migrate.data_losing_tables`, knows only the statement shapes its docstring lists; other data loss needs the line by hand. `scripts/dev_upgrade.py` applies it to pending up files.

## On a database with a retention floor

Once the `updates` prune has recorded a drop:

- `migrate down` refuses any file the classifier flags, marked or not, without `--force-destructive`.
- `migrate up` applies nothing while a flagged pending up file is unnamed. The owner names it with `--allow-destructive-up` or `MIGRATE_ALLOW_DESTRUCTIVE_UP`.

See [the retention floor and the `updates` prune](../../docs/ops-monitoring-deploy.md#the-retention-floor-and-the-updates-prune).

## `CONCURRENTLY` is not available here

Every migration runs in a transaction, which `CREATE INDEX CONCURRENTLY` cannot. Keep a plain `CREATE INDEX IF NOT EXISTS` in the migration. For an index on an existing large table, add it to `scripts/prebuild_indexes_concurrently.sql`, which builds it `CONCURRENTLY` before the release so the migration skips it. Its header covers running it.

## Compatibility with releases that predate `0053`

`0062_hash_tokens_legacy_compat` keeps a release older than `0053_hash_tokens` working against the hashed `sessions` table: a trigger derives `sid_hash` from a raw `sid` insert, and `idx_sessions_sid` indexes the raw column. They are needed while such a release can still serve, including after a rollback.

Drop the trigger, its function and the index before the raw `sid` column, or in the same migration. The function reads `NEW.sid`, so dropping the column first breaks every insert into `sessions`.

## Follow-up: dropping the raw `sessions.sid` column

`0053_hash_tokens` left `sessions.sid` nullable so a rollback keeps older sessions working. New rows leave it NULL.

A migration can drop it once every row holding a raw value is past `expires_at`; a suspended user's sessions still count. `make check-hash-token-cleanup` reads `DATABASE_URL` and exits non-zero when the column exists but no resolvable row holds a raw value.
