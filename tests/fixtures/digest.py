"""A day of digest aggregates and a ClickHouse stand-in, for the digest's
build and its delivery."""

from datetime import date

DAY = date(2026, 4, 2)


class EmptyChClient:
    """Stub ClickHouse client: every query behaves like an agency with no
    `updates` rows at all (max_captured_at → None), matching this file's old
    Postgres-only fixtures which never seeded the live `updates` table
    either — so is_stale stays False, same as before the ClickHouse port.

    `result_rows = []`: `pipeline.clickhouse.max_captured_at` queries
    `ORDER BY captured_at DESC LIMIT 1`, which returns an EMPTY result set
    with no matching rows, and `newest_filed_date_before` reads an empty
    result as no completed day too."""

    def query(self, *_args, **_kwargs):
        class _Result:
            result_rows = []

        return _Result()


def seed_digest_day(pg_conn, agency_id, day: date = DAY, *, archive_rows: int = 3400, live_rows: int = 0):
    """One degraded route (anomaly) + one normal route, with baselines + feed-health.
    The day's observations came from the archive unless *live_rows* outnumber
    *archive_rows*, as when the poller has analyzed the day from its live
    polls and not yet from the archive."""
    with pg_conn.cursor() as cur:
        for route, avg_sec in (("44372", 480), ("12", 120)):
            cur.execute(
                "INSERT INTO agg_route_daily (agency_id, date, route_code, service_type, "
                "avg_delay_sec, worst_delay_sec, trips_observed, samples, last_seen_at, sum_delay_sec) "
                "VALUES (%s, %s, %s, '平日', %s, %s, 10, 50, %s, %s)",
                (agency_id, day, route, avg_sec, avg_sec * 2, "2026-04-02T11:37:00+09:00", avg_sec * 50),
            )
        for route, avg_min, p90_min in (("44372", 3.0, 5.0), ("12", 2.0, 4.0)):
            cur.execute(
                "INSERT INTO agg_route_stats (agency_id, route_code, service_type, "
                "avg_min, p50_min, p90_min, late_5min_plus, on_time_pct, late5_pct, samples, sum_delay_sec) "
                "VALUES (%s, %s, '平日', %s, %s, %s, 0, 90.0, 1.0, 500, %s)",
                (agency_id, route, avg_min, avg_min, p90_min, round(avg_min * 60 * 500)),
            )
        cur.execute(
            "INSERT INTO agg_feed_health (agency_id, date, raw_samples, clamp_count, archive_rows, live_rows) "
            "VALUES (%s, %s, 3400, 12, %s, %s)",
            (agency_id, day, archive_rows, live_rows),
        )
    pg_conn.commit()
