import io
import tarfile
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from clickhouse_connect.driver.exceptions import DataError, OperationalError
from psycopg2.extensions import TRANSACTION_STATUS_IDLE

from pipeline.clickhouse import insert_updates
from pipeline.ingest import IngestIncomplete, StaticTimetableMissing, ingest, parse_trip_id
from tests.fixtures.gtfs_rt import header_only_feed, stop_time_update, trip_update, trip_update_feed

_FAKE_ROW = (
    "20260401/ok.pb",
    "2026-04-01T11:37:00",
    "平日_11時37分_系統44372",
    "平日",
    "11:37",
    "44372",
    1,
    120,
)


def _ch_route_codes(ch_client, agency_id):
    result = ch_client.query(
        "SELECT route_code FROM updates WHERE agency_id = {agency_id:UInt16} ORDER BY route_code",
        parameters={"agency_id": agency_id},
    )
    return [r[0] for r in result.result_rows]


def test_parse_trip_id_weekday():
    result = parse_trip_id("平日_11時37分_系統44372")
    assert result is not None
    assert result["service"] == "平日"
    assert result["hour"] == "11"
    assert result["minute"] == "37"
    assert result["route"] == "44372"


def test_parse_trip_id_invalid():
    result = parse_trip_id("invalid")
    assert result is None


def test_ingest_creates_rows(pg_conn, ch_client, agency_id, tmp_path):
    """Ingest a fake tarball and verify rows land in ClickHouse's updates
    table with correct agency_id."""
    # 8-tuple shape: (file_name, captured_at, trip_id, service_type, scheduled_time,
    #                 route_code, stop_sequence, dep_delay)
    fake_row = (
        "20260401/TripUpdate_113700.pb",  # file_name
        "2026-04-01T11:37:00",  # captured_at
        "平日_11時37分_系統44372",  # trip_id
        "平日",  # service_type
        "11:37",  # scheduled_time
        "44372",  # route_code
        1,  # stop_sequence
        120,  # dep_delay (seconds)
    )
    with patch("pipeline.strategies.aomori_regex.parse_feed", return_value=[fake_row]):
        pb_data = b"\x00"
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            info = tarfile.TarInfo(name="20260401/TripUpdate_113700.pb")
            info.size = len(pb_data)
            tf.addfile(info, io.BytesIO(pb_data))
        tgz_path = tmp_path / "20260401.tar.gz"
        tgz_path.write_bytes(buf.getvalue())

        count = ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert count == 1
    result = ch_client.query(
        "SELECT route_code, dep_delay, agency_id FROM updates WHERE agency_id = {agency_id:UInt16}",
        parameters={"agency_id": agency_id},
    )
    rows = result.result_rows
    assert len(rows) == 1
    assert rows[0][0] == "44372"
    assert rows[0][1] == 120
    assert rows[0][2] == agency_id
    assert ch_client.query("SELECT count() FROM updates_live").result_rows == [(0,)]


def test_ingest_refuses_a_day_that_already_holds_promoted_rows(pg_conn, ch_client, agency_id, tmp_path):
    """A day in `updates` has one source. Promotion already stored 2026-04-01
    under the collector's names, so the archive's copy of that day is refused
    while another day in the same folder is ingested."""
    insert_updates(
        ch_client,
        agency_id,
        [
            (
                "oracle/20260401/TripUpdate_030000.pb",
                datetime(2026, 4, 1, 3, 0, tzinfo=timezone.utc),
                "T0",
                "平日",
                "12:00",
                "44372",
                1,
                60,
            )
        ],
    )
    for day in ("20260401", "20260402"):
        (tmp_path / day).mkdir()
        (tmp_path / day / "TripUpdate_113700.pb").write_bytes(b"\x00")

    def one_row(raw, ts, file_name, aid, conn):
        return [(file_name, ts, "平日_11時37分_系統44372", "平日", "11:37", "44372", 1, 120)]

    with patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=one_row):
        count = ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert count == 1
    names = {
        r[0]
        for r in ch_client.query(
            "SELECT file_name FROM updates WHERE agency_id = {a:UInt16}", parameters={"a": agency_id}
        ).result_rows
    }
    assert names == {"oracle/20260401/TripUpdate_030000.pb", "20260402/TripUpdate_113700.pb"}


def test_ingest_refuses_a_tarball_member_whose_header_lands_on_a_promoted_day(pg_conn, ch_client, agency_id, tmp_path):
    """A member named for 2026-04-01 but whose feed header timestamp falls on
    2026-04-02 JST is judged by the day its rows actually get (the header's
    day), not the name's day: refused when 2026-04-02 already holds promoted
    rows, ingested when only 2026-04-01 does."""
    header_instant = datetime(2026, 4, 1, 23, 0, 0, tzinfo=timezone.utc)  # 2026-04-02 08:00 JST
    pb_data = header_only_feed(int(header_instant.timestamp()))

    def _make_tarball():
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            info = tarfile.TarInfo(name="20260401/TripUpdate_230000.pb")
            info.size = len(pb_data)
            tf.addfile(info, io.BytesIO(pb_data))
        return buf.getvalue()

    def one_row(raw, ts, file_name, aid, conn):
        return [(file_name, ts, "平日_11時37分_系統44372", "平日", "11:37", "44372", 1, 120)]

    # 2026-04-02 already holds a promoted (live-sourced) row: the member's
    # header-derived day is refused even though its name says 2026-04-01.
    insert_updates(
        ch_client,
        agency_id,
        [
            (
                "oracle/20260402/TripUpdate_000000.pb",
                datetime(2026, 4, 1, 15, 0, tzinfo=timezone.utc),  # 2026-04-02 00:00 JST
                "T0",
                "平日",
                "12:00",
                "44372",
                1,
                60,
            )
        ],
    )
    (tmp_path / "20260401.tar.gz").write_bytes(_make_tarball())
    with patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=one_row):
        count = ingest(str(tmp_path), agency_id, pg_conn, ch_client)
    assert count == 0
    names = {
        r[0]
        for r in ch_client.query(
            "SELECT file_name FROM updates WHERE agency_id = {a:UInt16}", parameters={"a": agency_id}
        ).result_rows
    }
    assert names == {"oracle/20260402/TripUpdate_000000.pb"}

    # Only 2026-04-01 holds promoted rows: the same member is ingested,
    # because its rows land on 2026-04-02, not the refused day.
    ch_client.command("TRUNCATE TABLE updates")
    insert_updates(
        ch_client,
        agency_id,
        [
            (
                "oracle/20260401/TripUpdate_000000.pb",
                datetime(2026, 4, 1, 3, 0, tzinfo=timezone.utc),  # 2026-04-01 12:00 JST
                "T0",
                "平日",
                "12:00",
                "44372",
                1,
                60,
            )
        ],
    )
    (tmp_path / "20260401.tar.gz").write_bytes(_make_tarball())
    with patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=one_row):
        count = ingest(str(tmp_path), agency_id, pg_conn, ch_client)
    assert count == 1
    names = {
        r[0]
        for r in ch_client.query(
            "SELECT file_name FROM updates WHERE agency_id = {a:UInt16}", parameters={"a": agency_id}
        ).result_rows
    }
    assert names == {"oracle/20260401/TripUpdate_000000.pb", "20260401/TripUpdate_230000.pb"}


@pytest.mark.parametrize("layout", ["tarball", "loose"])
def test_ingest_stamps_archived_feeds_with_their_header_instant(layout, pg_conn, ch_client, agency_id, tmp_path):
    """The member is named by UTC wall clock (00:00:11 UTC on 2026-09-15), as
    rt-poller.sh writes it; its captured_at must be that instant, not the
    name read as JST nine hours earlier."""
    instant = datetime(2026, 9, 15, 0, 0, 11, tzinfo=timezone.utc)
    pb_data = header_only_feed(int(instant.timestamp()))
    if layout == "tarball":
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            info = tarfile.TarInfo(name="20260915/TripUpdate_000011.pb")
            info.size = len(pb_data)
            tf.addfile(info, io.BytesIO(pb_data))
        (tmp_path / "20260915.tar.gz").write_bytes(buf.getvalue())
    else:
        (tmp_path / "20260915").mkdir()
        (tmp_path / "20260915" / "TripUpdate_000011.pb").write_bytes(pb_data)
    stamps: list[str] = []

    def fake_parse_feed(raw, ts, file_name, agency_id, conn):
        stamps.append(ts)
        return []

    with patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=fake_parse_feed):
        ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert [datetime.fromisoformat(ts).astimezone(timezone.utc) for ts in stamps] == [instant]


def test_ingest_tarball_member_failure_does_not_wipe_an_earlier_good_members_insert(
    pg_conn, ch_client, agency_id, tmp_path
):
    """One malformed member inside a tarball costs only itself: the good
    member ahead of it still lands."""
    ok_data, bad_data = b"\x00", b"\x01"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in (("20260401/a_ok.pb", ok_data), ("20260401/z_bad.pb", bad_data)):
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    tgz_path = tmp_path / "20260401.tar.gz"
    tgz_path.write_bytes(buf.getvalue())

    def fake_parse_feed(raw, ts, file_name, agency_id, conn):
        if file_name.endswith("z_bad.pb"):
            raise ValueError("boom")
        return [_FAKE_ROW]

    with patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=fake_parse_feed):
        ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert _ch_route_codes(ch_client, agency_id) == ["44372"]  # a_ok.pb's row survives z_bad.pb's failure


def test_ingest_loose_pb_continues_past_one_malformed_file(pg_conn, ch_client, agency_id, tmp_path):
    """One malformed loose .pb file must not abort ingestion of the rest -
    matching the tarball loop right above it in ingest(), which already
    isolates per-tarball failures via try/except+rollback+continue."""
    day_dir = tmp_path / "20260401"
    day_dir.mkdir()
    (day_dir / "bad.pb").write_bytes(b"\x00")
    (day_dir / "ok.pb").write_bytes(b"\x00")

    def fake_parse_feed(raw, ts, file_name, agency_id, conn):
        if file_name.endswith("bad.pb"):
            raise ValueError("boom")
        return [_FAKE_ROW]

    with patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=fake_parse_feed):
        count = ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert count == 1  # the good file's row still landed
    assert _ch_route_codes(ch_client, agency_id) == ["44372"]


def test_ingest_loose_pb_failure_does_not_wipe_an_earlier_good_files_insert(pg_conn, ch_client, agency_id, tmp_path):
    """A file that fails costs only itself: a_ok.pb sorts before z_bad.pb, and
    its buffered row still lands after z_bad.pb's failure."""
    day_dir = tmp_path / "20260401"
    day_dir.mkdir()
    (day_dir / "a_ok.pb").write_bytes(b"\x00")
    (day_dir / "z_bad.pb").write_bytes(b"\x00")

    def fake_parse_feed(raw, ts, file_name, agency_id, conn):
        if file_name.endswith("z_bad.pb"):
            raise ValueError("boom")
        return [_FAKE_ROW]

    with patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=fake_parse_feed):
        ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert _ch_route_codes(ch_client, agency_id) == ["44372"]  # a_ok.pb's row survives z_bad.pb's failure


def test_ingest_tarball_extractfile_failure_does_not_wipe_an_earlier_good_members_insert(
    pg_conn, ch_client, agency_id, tmp_path
):
    """tarfile.extractfile() can raise on a corrupt member (bad header/index)
    even when tarfile.open() and getmembers() succeeded. Like any other
    per-member failure it costs only that member: an earlier good member's
    row still lands."""
    ok_data, bad_data = b"\x00", b"\x01"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in (("20260401/a_ok.pb", ok_data), ("20260401/z_bad.pb", bad_data)):
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    tgz_path = tmp_path / "20260401.tar.gz"
    tgz_path.write_bytes(buf.getvalue())

    real_extractfile = tarfile.TarFile.extractfile

    def flaky_extractfile(self, member):
        if member.name.endswith("z_bad.pb"):
            raise tarfile.ReadError("corrupt member")
        return real_extractfile(self, member)

    with (
        patch("pipeline.strategies.aomori_regex.parse_feed", return_value=[_FAKE_ROW]),
        patch.object(tarfile.TarFile, "extractfile", flaky_extractfile),
    ):
        ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert _ch_route_codes(ch_client, agency_id) == ["44372"]  # a_ok.pb's row survives z_bad.pb's extractfile failure


@pytest.mark.parametrize("layout", ["tarball", "loose"])
def test_ingest_lookup_failure_leaves_later_files_lookups_usable(layout, pg_conn, ch_client, agency_id, tmp_path):
    """A strategy lookup that fails aborts the Postgres transaction. The
    per-file savepoint clears that, so a later file's lookup still runs and
    its row lands; without it, every later lookup on the connection fails
    with "current transaction is aborted". The run ends with no transaction
    left open."""
    names = ("20260401/a_bad.pb", "20260401/z_ok.pb")
    if layout == "tarball":
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            for name in names:
                info = tarfile.TarInfo(name=name)
                info.size = 1
                tf.addfile(info, io.BytesIO(b"\x00"))
        (tmp_path / "20260401.tar.gz").write_bytes(buf.getvalue())
    else:
        (tmp_path / "20260401").mkdir()
        for name in names:
            (tmp_path / name).write_bytes(b"\x00")

    def fake_parse_feed(raw, ts, file_name, agency_id, conn):
        with conn.cursor() as cur:
            cur.execute("SELECT 1 / 0" if file_name.endswith("a_bad.pb") else "SELECT 1")
        return [_FAKE_ROW]

    with patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=fake_parse_feed):
        count = ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert count == 1
    assert _ch_route_codes(ch_client, agency_id) == ["44372"]
    assert pg_conn.info.transaction_status == TRANSACTION_STATUS_IDLE


def test_strict_ingest_raises_after_landing_every_good_file(pg_conn, ch_client, agency_id, tmp_path):
    """A skipped file still costs only itself under strict; the good one lands
    first, and the raise carries both counts so the caller can tell a partial
    ingest from a complete one."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name in ("20260401/a_ok.pb", "20260401/z_bad.pb"):
            info = tarfile.TarInfo(name=name)
            info.size = 1
            tf.addfile(info, io.BytesIO(b"\x00"))
    (tmp_path / "20260401.tar.gz").write_bytes(buf.getvalue())

    def parse(raw, ts, file_name, *a):
        if file_name.endswith("z_bad.pb"):
            raise ValueError("undecodable")
        return [_FAKE_ROW]

    with patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=parse):
        with pytest.raises(IngestIncomplete) as exc_info:
            ingest(str(tmp_path), agency_id, pg_conn, ch_client, strict=True)

    assert (exc_info.value.n_inserted, exc_info.value.n_errors) == (1, 1)
    assert _ch_route_codes(ch_client, agency_id) == ["44372"]


def test_ingest_dedup_skips_seen_files(pg_conn, ch_client, agency_id, tmp_path):
    """Running ingest twice on the same folder inserts 0 rows the second time."""
    fake_row = (
        "20260401/TripUpdate_113700.pb",
        "2026-04-01T11:37:00",
        "平日_11時37分_系統44372",
        "平日",
        "11:37",
        "44372",
        1,
        120,
    )
    with patch("pipeline.strategies.aomori_regex.parse_feed", return_value=[fake_row]):
        pb_data = b"\x00"
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            info = tarfile.TarInfo(name="20260401/TripUpdate_113700.pb")
            info.size = 1
            tf.addfile(info, io.BytesIO(pb_data))
        tgz_path = tmp_path / "20260401.tar.gz"
        tgz_path.write_bytes(buf.getvalue())

        first = ingest(str(tmp_path), agency_id, pg_conn, ch_client)
        second = ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert first == 1
    assert second == 0


def test_ingest_dedup_skips_a_member_stamped_before_its_tarballs_own_date(pg_conn, ch_client, agency_id, tmp_path):
    """The already-ingested skip-list is bounded by the dates the folder's
    NAMES carry, but a tarball member's own YYYYMMDD directory overrides its
    tarball's stem — so a member can be stamped before that bound. Left
    unwidened, the bounded list cannot see such a member's earlier rows and
    the second run re-inserts every one of them (`updates` has no unique
    constraint to absorb that).
    """
    fake_row = (
        "20260401/TripUpdate_113700.pb",
        "2026-04-01T11:37:00",
        "平日_11時37分_系統44372",
        "平日",
        "11:37",
        "44372",
        1,
        120,
    )
    with patch("pipeline.strategies.aomori_regex.parse_feed", return_value=[fake_row]):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            info = tarfile.TarInfo(name="20260401/TripUpdate_113700.pb")
            info.size = 1
            tf.addfile(info, io.BytesIO(b"\x00"))
        # Named nine days after the day its one member is stamped with.
        (tmp_path / "20260410.tar.gz").write_bytes(buf.getvalue())

        first = ingest(str(tmp_path), agency_id, pg_conn, ch_client)
        second = ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert first == 1
    assert second == 0


def test_ingest_agency_isolated(pg_conn, ch_client, tmp_path):
    """Two agencies ingesting same file_name don't interfere."""
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url) VALUES (%s, %s) RETURNING agency_id",
            ("Agency A", "http://a.example.com/feed.pb"),
        )
        aid_a = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url) VALUES (%s, %s) RETURNING agency_id",
            ("Agency B", "http://b.example.com/feed.pb"),
        )
        aid_b = cur.fetchone()[0]
    pg_conn.commit()

    fake_row_a = (
        "20260401/TripUpdate_113700.pb",
        "2026-04-01T11:37:00",
        "平日_11時37分_系統44372",
        "平日",
        "11:37",
        "44372",
        1,
        60,
    )
    fake_row_b = (
        "20260401/TripUpdate_113700.pb",
        "2026-04-01T11:37:00",
        "平日_11時37分_系統44372",
        "平日",
        "11:37",
        "44372",
        1,
        90,
    )
    pb_data = b"\x00"

    def make_tgz(path):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            info = tarfile.TarInfo(name="20260401/TripUpdate_113700.pb")
            info.size = 1
            tf.addfile(info, io.BytesIO(pb_data))
        path.write_bytes(buf.getvalue())

    dir_a = tmp_path / "a"
    dir_a.mkdir()
    dir_b = tmp_path / "b"
    dir_b.mkdir()
    make_tgz(dir_a / "20260401.tar.gz")
    make_tgz(dir_b / "20260401.tar.gz")

    with patch("pipeline.strategies.aomori_regex.parse_feed", return_value=[fake_row_a]):
        ingest(str(dir_a), aid_a, pg_conn, ch_client)
    with patch("pipeline.strategies.aomori_regex.parse_feed", return_value=[fake_row_b]):
        ingest(str(dir_b), aid_b, pg_conn, ch_client)

    result_a = ch_client.query(
        "SELECT dep_delay FROM updates WHERE agency_id = {agency_id:UInt16}", parameters={"agency_id": aid_a}
    )
    assert result_a.result_rows[0][0] == 60
    result_b = ch_client.query(
        "SELECT dep_delay FROM updates WHERE agency_id = {agency_id:UInt16}", parameters={"agency_id": aid_b}
    )
    assert result_b.result_rows[0][0] == 90


def test_ingest_batches_clickhouse_inserts_across_files(pg_conn, ch_client, agency_id, tmp_path):
    """ingest() must not call insert_updates once per source file - each
    call carries a fixed round-trip overhead that, multiplied over a
    backfill's many small files, dominates its wall-clock time. With 10 loose
    .pb files of 5 rows each (50 rows total, well under _BATCH_ROWS),
    insert_updates should be called once - at ingest()'s trailing flush -
    not 10 times, while every row still lands and the total inserted count
    matches the total row count across all files (no rows lost to batching)."""
    day_dir = tmp_path / "20260401"
    day_dir.mkdir()
    n_files = 10
    rows_per_file = 5
    for i in range(n_files):
        (day_dir / f"file_{i:02d}.pb").write_bytes(b"\x00")

    def fake_parse_feed(raw, ts, file_name, agency_id, conn):
        return [
            (file_name, "2026-04-01T11:37:00", f"trip_{file_name}_{k}", "平日", "11:37", "44372", k, 60)
            for k in range(rows_per_file)
        ]

    call_row_counts = []

    def counting_insert(client, aid, rows):
        # _flush() clears its `pending_rows` list right after this call
        # returns, and Mock.call_args stores a reference (not a copy) of
        # that same list object - so snapshotting len(rows) HERE, before the
        # caller can mutate it, is required to see each call's true size.
        call_row_counts.append(len(rows))
        return insert_updates(client, aid, rows)

    with (
        patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=fake_parse_feed),
        patch("pipeline.ingest.insert_updates", side_effect=counting_insert) as mock_insert,
    ):
        count = ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert count == n_files * rows_per_file
    assert mock_insert.call_count == 1  # NOT one call per file
    assert sum(call_row_counts) == n_files * rows_per_file  # no rows lost to batching

    result = ch_client.query(
        "SELECT count() FROM updates WHERE agency_id = {agency_id:UInt16}", parameters={"agency_id": agency_id}
    )
    assert result.result_rows[0][0] == n_files * rows_per_file


def test_ingest_does_not_double_process_same_file_key_within_one_run(pg_conn, ch_client, agency_id, tmp_path):
    """A file key that occurs twice within a single ingest() call - once as
    a tarball member, once as a loose .pb sharing the same date+name key -
    must only be ingested once, not twice.

    `done` (the set of already-ingested file keys) is computed once at the
    top of ingest() from ClickHouse and is only updated inside _flush(),
    which runs at most once per _BATCH_ROWS rows. With only one
    row per file here, no mid-run flush is triggered, so `done` never gets
    updated between the tarball loop and the loose-.pb loop. A loose-.pb
    dedup filter that checked only that still-stale `done` would not exclude
    the tarball's already-buffered file, and the shared key's row would land
    twice; the in-memory `seen` set, updated at buffer time rather than
    flush time, is what closes that gap."""
    day_dir = tmp_path / "20260401"
    day_dir.mkdir()
    # Loose .pb sharing the exact same "20260401/dup.pb" key as the tarball
    # member created below.
    (day_dir / "dup.pb").write_bytes(b"\x00")

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        info = tarfile.TarInfo(name="20260401/dup.pb")
        info.size = 1
        tf.addfile(info, io.BytesIO(b"\x00"))
    tgz_path = tmp_path / "20260401.tar.gz"
    tgz_path.write_bytes(buf.getvalue())

    def fake_parse_feed(raw, ts, file_name, agency_id, conn):
        return [(file_name, "2026-04-01T11:37:00", f"trip_{file_name}", "平日", "11:37", "44372", 1, 60)]

    with patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=fake_parse_feed):
        count = ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert count == 1  # the shared file key must only be ingested once, not twice
    assert _ch_route_codes(ch_client, agency_id) == ["44372"]


def test_ingest_flush_failure_leaves_all_batch_files_undone_for_retry(pg_conn, ch_client, agency_id, tmp_path):
    """The crash-safety property batching must preserve: a file's rows are
    only ever marked `done` in the same operation that successfully inserted
    them - now at batch granularity. If the flush's insert_updates call
    raises, NONE of the batch's files may be marked done, or their rows
    would be silently lost forever on a crash-and-retry. Simulate one
    failing flush (e.g. a dropped ClickHouse connection): confirm zero rows
    landed and zero were counted; then re-run ingest() (this time
    succeeding) and confirm every file's rows land exactly once - proving
    the whole failed batch was retried, not skipped nor double-inserted."""
    day_dir = tmp_path / "20260401"
    day_dir.mkdir()
    n_files = 3
    for i in range(n_files):
        (day_dir / f"file_{i}.pb").write_bytes(b"\x00")

    def fake_parse_feed(raw, ts, file_name, agency_id, conn):
        return [(file_name, "2026-04-01T11:37:00", f"trip_{file_name}", "平日", "11:37", "44372", 1, 60)]

    with (
        patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=fake_parse_feed),
        patch("pipeline.ingest.insert_updates", side_effect=RuntimeError("connection dropped")),
    ):
        first_count = ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert first_count == 0
    assert _ch_route_codes(ch_client, agency_id) == []

    with patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=fake_parse_feed):
        second_count = ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert second_count == n_files
    assert _ch_route_codes(ch_client, agency_id) == ["44372"] * n_files


def _ch_landed(ch_client, agency_id):
    """Sorted (file_name, stop_sequence) pairs actually persisted - pins the
    exact rows that landed, not just a count, so slice-boundary arithmetic
    (pending_counts) and the zero-row-file branch are both exercised."""
    result = ch_client.query(
        "SELECT file_name, stop_sequence FROM updates WHERE agency_id = {agency_id:UInt16} "
        "ORDER BY file_name, stop_sequence",
        parameters={"agency_id": agency_id},
    )
    return sorted((r[0], r[1]) for r in result.result_rows)


def _make_multi_row_files(tmp_path, agency_id, counts_by_file):
    """Write one empty .pb per key in counts_by_file (values = row count) and
    return a fake_parse_feed that yields that many rows per file, each with a
    distinct stop_sequence (1..n) - so a slice-boundary bug (off-by-one in
    pending_counts) shows up as wrong/missing (file_name, stop_sequence)
    pairs rather than just a wrong total count."""
    day_dir = tmp_path / "20260401"
    day_dir.mkdir(exist_ok=True)
    for name in counts_by_file:
        (day_dir / name).write_bytes(b"\x00")

    def fake_parse_feed(raw, ts, file_name, agency_id, conn):
        pb_name = file_name.split("/")[-1]
        n = counts_by_file[pb_name]
        return [
            (file_name, "2026-04-01T11:37:00", f"trip_{file_name}_{k}", "平日", "11:37", "44372", k, 60)
            for k in range(1, n + 1)
        ]

    return fake_parse_feed


def test_ingest_flush_batch_dataerror_retries_per_file_isolating_the_bad_file(pg_conn, ch_client, agency_id, tmp_path):
    """A DataError from insert_updates() on the WHOLE batch (e.g. one file's
    row has a None in a non-Nullable ClickHouse column, such as route_code
    LowCardinality(String) or stop_sequence UInt16 - clickhouse_connect's
    columnar type check rejects the whole insert call, not just the bad
    row) must not discard every file in the batch - only the actually
    offending file. _flush() must retry file-by-file on a DataError:
    good files' rows land and are marked `done`; the bad file's rows are
    dropped for THIS run (counted as an error, logged by name) but must NOT
    be marked `done`, so the next ingest() run retries just that file -
    not the good files, which must not be re-inserted.

    Files carry DIFFERENT row counts (2 / 0 / 3 / 1), including a zero-row
    file, to pin the pending_counts slice-boundary arithmetic and the
    zero-row-file branch - not just a same-size-files count check."""
    counts = {"a_ok.pb": 2, "m_zero.pb": 0, "q_ok2.pb": 3, "z_bad.pb": 1}
    fake_parse_feed = _make_multi_row_files(tmp_path, agency_id, counts)

    real_insert = insert_updates

    def flaky_insert(client, aid, rows):
        file_names = {r[0] for r in rows}
        if len(file_names) > 1:
            # The whole-batch call: simulates clickhouse_connect rejecting
            # the entire columnar insert because ONE row in it has a None in
            # a non-Nullable column.
            raise DataError("Code: 44. DB::Exception: None in non-Nullable column for the whole batch")
        if any("bad" in fn for fn in file_names):
            # Per-file retry call for the actually-bad file.
            raise DataError("Code: 44. DB::Exception: None in non-Nullable column (route_code)")
        return real_insert(client, aid, rows)

    with (
        patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=fake_parse_feed),
        patch("pipeline.ingest.insert_updates", side_effect=flaky_insert),
    ):
        first_count = ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    # (a) + (c): the good files' rows (including the zero-row file, trivially)
    # survive the bad file's failure - exact (file_name, stop_sequence) set,
    # not just a count.
    assert first_count == 5  # 2 (a_ok) + 0 (m_zero) + 3 (q_ok2)
    assert _ch_landed(ch_client, agency_id) == [
        ("20260401/a_ok.pb", 1),
        ("20260401/a_ok.pb", 2),
        ("20260401/q_ok2.pb", 1),
        ("20260401/q_ok2.pb", 2),
        ("20260401/q_ok2.pb", 3),
    ]

    # (b): re-running ingest() must retry ONLY the bad file - the good files
    # are already `done` and must not be re-inserted (which would duplicate
    # their rows).
    with patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=fake_parse_feed):
        second_count = ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert second_count == 1  # only z_bad.pb's row, retried and now succeeding
    assert _ch_landed(ch_client, agency_id) == [
        ("20260401/a_ok.pb", 1),
        ("20260401/a_ok.pb", 2),
        ("20260401/q_ok2.pb", 1),
        ("20260401/q_ok2.pb", 2),
        ("20260401/q_ok2.pb", 3),
        ("20260401/z_bad.pb", 1),
    ]


def test_ingest_flush_non_dataerror_falls_back_to_whole_batch_discard_no_per_file_retry(
    pg_conn, ch_client, agency_id, tmp_path
):
    """A non-DataError failure (connection drop, timeout, server-side error -
    modeled here with clickhouse_connect's OperationalError) must NOT enter
    the per-file retry path: unlike a DataError, the client can't prove the
    batch never reached the server, so retrying file-by-file could either
    hammer an already-struggling server with hundreds of doomed inserts, or
    duplicate rows that actually committed despite the client raising.
    Confirm the whole-batch-discard behavior: insert_updates is called
    exactly ONCE (no per-file retry calls at all, even for files that would
    have succeeded), zero rows land, and every file - including the ones
    that were never actually bad - is retried on the next run."""
    counts = {"a_ok.pb": 2, "m_zero.pb": 0, "q_ok2.pb": 3, "z_ok3.pb": 1}
    fake_parse_feed = _make_multi_row_files(tmp_path, agency_id, counts)

    with (
        patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=fake_parse_feed),
        patch("pipeline.ingest.insert_updates", side_effect=OperationalError("connection dropped")) as mock_insert,
    ):
        first_count = ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert first_count == 0
    assert _ch_landed(ch_client, agency_id) == []
    assert mock_insert.call_count == 1  # the whole batch, NOT retried per file

    # Second run (no failure injected): every file - including the three
    # that would have succeeded under a per-file retry - is retried and
    # lands exactly once, proving none of them were silently duplicated or
    # skipped by the first run's discarded attempt.
    with patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=fake_parse_feed):
        second_count = ingest(str(tmp_path), agency_id, pg_conn, ch_client)

    assert second_count == 6  # 2 + 0 + 3 + 1
    assert _ch_landed(ch_client, agency_id) == [
        ("20260401/a_ok.pb", 1),
        ("20260401/a_ok.pb", 2),
        ("20260401/q_ok2.pb", 1),
        ("20260401/q_ok2.pb", 2),
        ("20260401/q_ok2.pb", 3),
        ("20260401/z_ok3.pb", 1),
    ]


@pytest.mark.parametrize("layout", ["tarball", "loose"])
def test_ingest_leaves_a_member_on_an_unclosed_jst_day_for_a_later_run(pg_conn, ch_client, agency_id, tmp_path, layout):
    """An archive named for a UTC day ends 09:00 JST the next day, so its last
    members can land on a JST day that has not closed yet. Archive ingest
    writes closed days only: such a member is skipped without being marked
    done, and the same folder ingests it once its day has closed."""
    header_instant = datetime(2026, 4, 1, 23, 0, 0, tzinfo=timezone.utc)  # 2026-04-02 08:00 JST
    pb_data = header_only_feed(int(header_instant.timestamp()))
    if layout == "tarball":
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            info = tarfile.TarInfo(name="20260401/TripUpdate_230000.pb")
            info.size = len(pb_data)
            tf.addfile(info, io.BytesIO(pb_data))
        (tmp_path / "20260401.tar.gz").write_bytes(buf.getvalue())
    else:
        (tmp_path / "20260401").mkdir()
        (tmp_path / "20260401" / "TripUpdate_230000.pb").write_bytes(pb_data)

    def one_row(raw, ts, file_name, aid, conn):
        return [(file_name, ts, "平日_11時37分_系統44372", "平日", "11:37", "44372", 1, 120)]

    same_day = datetime(2026, 4, 2, 1, 0, tzinfo=timezone.utc)  # 2026-04-02 10:00 JST
    next_day = datetime(2026, 4, 2, 15, 30, tzinfo=timezone.utc)  # 2026-04-03 00:30 JST
    with patch("pipeline.strategies.aomori_regex.parse_feed", side_effect=one_row):
        assert ingest(str(tmp_path), agency_id, pg_conn, ch_client, now=same_day) == 0
        assert _ch_route_codes(ch_client, agency_id) == []
        assert ingest(str(tmp_path), agency_id, pg_conn, ch_client, now=next_day) == 1
    names = {
        r[0]
        for r in ch_client.query(
            "SELECT file_name FROM updates WHERE agency_id = {a:UInt16}", parameters={"a": agency_id}
        ).result_rows
    }
    assert names == {"20260401/TripUpdate_230000.pb"}


def test_a_static_join_agency_with_no_timetable_is_refused_until_one_is_loaded(pg_conn, ch_client, tmp_path):
    """Ingesting before the timetable stores every row with no schedule and
    marks its file done, so loading the timetable afterwards repairs nothing.
    The refusal leaves the file unread; the same folder ingests it, joined to
    the schedule, once the timetable is in."""
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url, ingest_strategy) "
            "VALUES ('static_join_needs_timetable', 'http://needs-timetable.example.com/feed.pb', 'static_join') "
            "RETURNING agency_id"
        )
        aid = cur.fetchone()[0]
    pg_conn.commit()
    (tmp_path / "20260401").mkdir()
    (tmp_path / "20260401" / "TripUpdate_113700.pb").write_bytes(
        trip_update_feed(trip_update("T1", stop_time_update(1, departure_delay=30), route_id="R1"))
    )

    with pytest.raises(StaticTimetableMissing):
        ingest(str(tmp_path), aid, pg_conn, ch_client)
    stored = "SELECT file_name, service_type, scheduled_time FROM updates WHERE agency_id = {a:UInt16}"
    assert ch_client.query(stored, parameters={"a": aid}).result_rows == []

    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO static_stops (agency_id, stop_id, stop_name) VALUES (%s, 'S1', 'Stop 1')", (aid,))
        cur.execute(
            "INSERT INTO static_trips (agency_id, trip_id, route_id, service_id) VALUES (%s, 'T1', 'R1', 'WKDY')",
            (aid,),
        )
        cur.execute(
            "INSERT INTO static_stop_times (agency_id, trip_id, stop_sequence, stop_id, departure_time) "
            "VALUES (%s, 'T1', 1, 'S1', '08:00:00')",
            (aid,),
        )
    pg_conn.commit()

    assert ingest(str(tmp_path), aid, pg_conn, ch_client) == 1
    assert ch_client.query(stored, parameters={"a": aid}).result_rows == [
        ("20260401/TripUpdate_113700.pb", "WKDY", "08:00:00")
    ]


def test_an_archive_run_joins_every_file_through_one_timetable_cache(pg_conn, ch_client, tmp_path):
    """Each file of the run, tarball member or loose, is joined through the
    same cache, so the timetable is read once per trip, not once per file."""
    from pipeline.strategies import static_join

    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url, ingest_strategy) "
            "VALUES ('static_join_run_cache', 'http://run-cache.example.com/feed.pb', 'static_join') "
            "RETURNING agency_id"
        )
        aid = cur.fetchone()[0]
        cur.execute("INSERT INTO static_stops (agency_id, stop_id, stop_name) VALUES (%s, 'S1', 'Stop 1')", (aid,))
        cur.execute(
            "INSERT INTO static_trips (agency_id, trip_id, route_id, service_id) VALUES (%s, 'T1', 'R1', 'WKDY')",
            (aid,),
        )
        cur.execute(
            "INSERT INTO static_stop_times (agency_id, trip_id, stop_sequence, stop_id, departure_time) "
            "VALUES (%s, 'T1', 1, 'S1', '08:00:00'), (%s, 'T1', 2, 'S2', '08:10:00')",
            (aid, aid),
        )
    pg_conn.commit()
    poll = trip_update_feed(trip_update("T1", stop_time_update(1, departure_delay=30), stop_time_update(2)))
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name in ("20260401/TripUpdate_075500.pb", "20260401/TripUpdate_075530.pb"):
            info = tarfile.TarInfo(name=name)
            info.size = len(poll)
            tf.addfile(info, io.BytesIO(poll))
    (tmp_path / "20260401.tar.gz").write_bytes(buf.getvalue())
    (tmp_path / "20260402").mkdir()
    (tmp_path / "20260402" / "TripUpdate_075500.pb").write_bytes(poll)

    caches = []
    real_parse = static_join.parse_feed

    def parse(*args, **kwargs):
        caches.append(kwargs.get("cache"))
        return real_parse(*args, **kwargs)

    with patch("pipeline.strategies.static_join.parse_feed", side_effect=parse):
        assert ingest(str(tmp_path), aid, pg_conn, ch_client) == 6

    assert len(caches) == 3
    assert isinstance(caches[0], static_join.TimetableCache)
    assert all(cache is caches[0] for cache in caches)
    stored = ch_client.query(
        "SELECT file_name, stop_sequence, service_type, scheduled_time FROM updates "
        "WHERE agency_id = {a:UInt16} ORDER BY file_name, stop_sequence",
        parameters={"a": aid},
    ).result_rows
    assert stored == [
        (name, seq, "WKDY", sched)
        for name in ("20260401/TripUpdate_075500.pb", "20260401/TripUpdate_075530.pb", "20260402/TripUpdate_075500.pb")
        for seq, sched in ((1, "08:00:00"), (2, "08:10:00"))
    ]
