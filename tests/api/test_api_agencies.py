import asyncio
from datetime import date

import httpx
import pytest
from httpx import ASGITransport

from tests.conftest import TEST_ORIGIN, _test_pool
from tests.fixtures.users import seed_session


@pytest.fixture
async def app_client(apply_schema):
    from api.main import app

    pool = await _test_pool()
    app.state.pool = pool
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    await pool.close()


@pytest.mark.asyncio
async def test_health_endpoint(app_client):
    resp = await app_client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.fixture
async def agencies_client(apply_schema):
    import api.routers.agencies as _agencies_mod
    from api.main import app

    # Patch validate_feed_url so example.com / test URLs pass;
    # the real validator's SSRF logic is tested explicitly via file:// and 127.0.0.1.
    _orig = _agencies_mod.validate_feed_url
    _agencies_mod.validate_feed_url = lambda url: None

    pool = await _test_pool()
    app.state.pool = pool
    truncate_sql = (
        "TRUNCATE agencies, updates, static_stops, static_stop_times, "
        "static_trips, static_routes, static_calendar_dates, "
        "agg_route_stats, agg_route_hour, agg_route_daily, "
        "agg_daily_trend, rag_chunks, agg_meta, sessions, users CASCADE"
    )
    # Pre-truncate so each test starts from a known-empty state — otherwise
    # data left over from `make seed-agencies` (or a parallel session) would
    # break test_list_agencies_empty's `[] == response` assertion.
    async with pool.acquire() as conn:
        await conn.execute(truncate_sql)
        admin_sid = (await seed_session(conn, role="admin")).sid
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # creating agencies is admin-only (the feed_url is an SSRF sink), so every
        # test that creates one passes this admin session cookie.
        yield client, admin_sid
        async with pool.acquire() as conn:
            await conn.execute(truncate_sql)
    await pool.close()
    _agencies_mod.validate_feed_url = _orig  # restore


@pytest.fixture
async def agencies_client_real_validator(apply_schema):
    """Like agencies_client but does NOT mock validate_feed_url."""
    from api.main import app

    pool = await _test_pool()
    app.state.pool = pool
    truncate_sql = (
        "TRUNCATE agencies, updates, static_stops, static_stop_times, "
        "static_trips, static_routes, static_calendar_dates, "
        "agg_route_stats, agg_route_hour, agg_route_daily, "
        "agg_daily_trend, rag_chunks, agg_meta, sessions, users CASCADE"
    )
    async with pool.acquire() as conn:
        await conn.execute(truncate_sql)
        admin_sid = (await seed_session(conn, role="admin")).sid
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, admin_sid
        async with pool.acquire() as conn:
            await conn.execute(truncate_sql)
    await pool.close()


@pytest.mark.asyncio
async def test_list_agencies_empty(agencies_client):
    client, _ = agencies_client
    resp = await client.get("/api/agencies")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_create_agency(agencies_client):
    client, sid = agencies_client
    payload = {"agency_name": "Aomori Bus", "feed_url": "http://aomori.example.com"}
    resp = await client.post("/api/agencies", json=payload, headers={"Origin": TEST_ORIGIN}, cookies={"sid": sid})
    assert resp.status_code == 201
    data = resp.json()
    assert "agency_id" in data
    assert data["agency_name"] == "Aomori Bus"
    assert data["static_url"] is None
    # Same admin shape as PATCH / restore, which the SPA types as AdminAgency.
    assert {"ingest_strategy", "trip_id_pattern", "deleted_at"} <= data.keys()
    assert data["deleted_at"] is None


@pytest.mark.asyncio
async def test_create_agency_requires_admin(agencies_client):
    """No admin session → the route is locked (the feed_url is a server-side fetch sink)."""
    client, _ = agencies_client
    resp = await client.post(
        "/api/agencies",
        json={"agency_name": "nope", "feed_url": "http://x.example.com"},
        headers={"Origin": TEST_ORIGIN},
    )
    assert resp.status_code in (401, 403)
    listing = await client.get("/api/agencies")
    assert all(a["agency_name"] != "nope" for a in listing.json())


@pytest.mark.asyncio
async def test_get_agency(agencies_client):
    client, sid = agencies_client
    payload = {"agency_name": "Test Agency", "feed_url": "http://test2.example.com"}
    create_resp = await client.post(
        "/api/agencies", json=payload, headers={"Origin": TEST_ORIGIN}, cookies={"sid": sid}
    )
    aid = create_resp.json()["agency_id"]
    resp = await client.get(f"/api/agencies/{aid}")
    assert resp.status_code == 200
    assert resp.json()["agency_id"] == aid


@pytest.mark.asyncio
async def test_get_agency_not_found(agencies_client):
    client, _ = agencies_client
    resp = await client.get("/api/agencies/99999")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_list_agencies_returns_multiple(agencies_client):
    client, sid = agencies_client
    for name, url in (("A", "http://a.example.com"), ("B", "http://b.example.com")):
        await client.post(
            "/api/agencies",
            json={"agency_name": name, "feed_url": url},
            headers={"Origin": TEST_ORIGIN},
            cookies={"sid": sid},
        )
    resp = await client.get("/api/agencies")
    assert resp.status_code == 200
    assert len(resp.json()) >= 2


@pytest.mark.asyncio
async def test_create_agency_rejects_cross_origin(agencies_client):
    """An admin with a cross-origin POST still fails csrf_guard (403)."""
    client, sid = agencies_client
    resp = await client.post(
        "/api/agencies",
        json={"agency_name": "evil", "feed_url": "http://evil.example.com/feed.pb"},
        headers={"Origin": "https://evil.example.com"},
        cookies={"sid": sid},
    )
    assert resp.status_code == 403
    listing = await client.get("/api/agencies")
    assert all(a["agency_name"] != "evil" for a in listing.json())


@pytest.mark.asyncio
async def test_create_agency_rejects_path_suffixed_origin(agencies_client):
    """Origin with a path is RFC-invalid and must not collapse to the trusted base."""
    client, sid = agencies_client
    resp = await client.post(
        "/api/agencies",
        json={"agency_name": "evil", "feed_url": "http://evil.example.com/feed.pb"},
        headers={"Origin": f"{TEST_ORIGIN}/.evil"},
        cookies={"sid": sid},
    )
    assert resp.status_code == 403


@pytest.mark.parametrize(
    "bad_origin",
    [
        f"{TEST_ORIGIN}?evil=1",  # query in Origin
        "http://user:pass@test",  # userinfo in Origin
    ],
)
@pytest.mark.asyncio
async def test_create_agency_rejects_malformed_origin(agencies_client, bad_origin):
    """Origin headers carrying query / userinfo are RFC-invalid → 403."""
    client, sid = agencies_client
    resp = await client.post(
        "/api/agencies",
        json={"agency_name": "x", "feed_url": "https://x/y"},
        headers={"Origin": bad_origin},
        cookies={"sid": sid},
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_create_agency_accepts_uppercase_scheme(agencies_client):
    """Schemes are case-insensitive per RFC 3986; uppercase Origin normalises."""
    client, sid = agencies_client
    resp = await client.post(
        "/api/agencies",
        json={"agency_name": "Caps", "feed_url": "https://caps/feed"},
        headers={"Origin": TEST_ORIGIN.upper()},
        cookies={"sid": sid},
    )
    assert resp.status_code == 201


@pytest.mark.asyncio
async def test_patch_agency_name(agencies_client):
    client, sid = agencies_client
    create_resp = await client.post(
        "/api/agencies",
        json={"agency_name": "Original", "feed_url": "http://x.example.com"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    aid = create_resp.json()["agency_id"]
    resp = await client.patch(
        f"/api/agencies/{aid}",
        json={"agency_name": "Updated"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert resp.status_code == 200
    assert resp.json()["agency_name"] == "Updated"


@pytest.mark.asyncio
async def test_patch_agency_empty_body_returns_unchanged_row(agencies_client):
    """No fields set -> no UPDATE runs at all, so the response must reflect
    the row exactly as it already was (the RETURNING-based write path is
    skipped entirely for an empty patch)."""
    client, sid = agencies_client
    create_resp = await client.post(
        "/api/agencies",
        json={"agency_name": "NoOpPatch", "feed_url": "http://noop.example.com"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    aid = create_resp.json()["agency_id"]
    resp = await client.patch(
        f"/api/agencies/{aid}",
        json={},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert resp.status_code == 200
    assert resp.json()["agency_name"] == "NoOpPatch"
    assert resp.json()["feed_url"] == "http://noop.example.com"


@pytest.mark.asyncio
async def test_soft_delete_and_restore(agencies_client):
    client, sid = agencies_client
    create_resp = await client.post(
        "/api/agencies",
        json={"agency_name": "DeleteMe", "feed_url": "http://d.example.com"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    aid = create_resp.json()["agency_id"]

    # Soft-delete
    del_resp = await client.delete(
        f"/api/agencies/{aid}",
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert del_resp.status_code == 204

    # Not in public list
    list_resp = await client.get("/api/agencies")
    assert not any(a["agency_id"] == aid for a in list_resp.json())

    # Still in admin list
    admin_resp = await client.get("/api/admin/agencies", cookies={"sid": sid})
    assert admin_resp.status_code == 200
    assert any(a["agency_id"] == aid and a["deleted_at"] is not None for a in admin_resp.json())

    # Restore
    restore_resp = await client.post(
        f"/api/agencies/{aid}/restore",
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert restore_resp.status_code == 200
    assert restore_resp.json()["deleted_at"] is None

    # Back in public list
    list_resp2 = await client.get("/api/agencies")
    assert any(a["agency_id"] == aid for a in list_resp2.json())


@pytest.mark.asyncio
async def test_patch_feed_url_rejects_file_scheme(agencies_client_real_validator):
    client, sid = agencies_client_real_validator
    create_resp = await client.post(
        "/api/agencies",
        json={"agency_name": "FeedTest", "feed_url": "http://example.com"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert create_resp.status_code == 201, create_resp.text
    aid = create_resp.json()["agency_id"]
    resp = await client.patch(
        f"/api/agencies/{aid}",
        json={"feed_url": "file:///etc/passwd"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_patch_feed_url_rejects_loopback(agencies_client_real_validator):
    client, sid = agencies_client_real_validator
    create_resp = await client.post(
        "/api/agencies",
        json={"agency_name": "LoopTest", "feed_url": "http://example.com"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert create_resp.status_code == 201, create_resp.text
    aid = create_resp.json()["agency_id"]
    resp = await client.patch(
        f"/api/agencies/{aid}",
        json={"feed_url": "http://127.0.0.1/feed"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_patch_unknown_ingest_strategy(agencies_client):
    client, sid = agencies_client
    create_resp = await client.post(
        "/api/agencies",
        json={"agency_name": "StratTest", "feed_url": "http://s.example.com"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    aid = create_resp.json()["agency_id"]
    resp = await client.patch(
        f"/api/agencies/{aid}",
        json={"ingest_strategy": "nonexistent_strategy"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_and_patch_carry_the_static_strategy(agencies_client):
    """A timetable reload needs a strategy as well as a URL: an agency created
    without one could never load its timetable from the admin page."""
    client, sid = agencies_client
    created = await client.post(
        "/api/agencies",
        json={
            "agency_name": "Static Strategy",
            "feed_url": "http://ss.example.com",
            "static_url": "http://ss.example.com/gtfs.zip",
            "static_strategy": "direct_url",
        },
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert created.status_code == 201
    assert created.json()["static_strategy"] == "direct_url"
    aid = created.json()["agency_id"]

    patched = await client.patch(
        f"/api/agencies/{aid}",
        json={"static_strategy": "aomori_index_scrape"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert patched.status_code == 200
    assert patched.json()["static_strategy"] == "aomori_index_scrape"

    listed = await client.get("/api/admin/agencies", cookies={"sid": sid})
    assert next(a for a in listed.json() if a["agency_id"] == aid)["static_strategy"] == "aomori_index_scrape"
    public = await client.get(f"/api/agencies/{aid}")
    assert "static_strategy" not in public.json()


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["nonexistent", "static_join"])
async def test_a_static_strategy_that_cannot_fetch_a_timetable_is_rejected(agencies_client, strategy):
    """`static_join` is an ingest strategy: it has no `fetch`, so a reload
    through it would fail on every run rather than at the form."""
    client, sid = agencies_client
    resp = await client.post(
        "/api/agencies",
        json={"agency_name": "Bad Static", "feed_url": "http://bs.example.com", "static_strategy": strategy},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_an_edit_resubmitting_a_stored_strategy_outside_the_allow_list_still_saves(agencies_client):
    """The edit form sends every field back; a strategy stored before the
    allow-list existed must not make the agency uneditable."""
    from api.main import app

    client, sid = agencies_client
    created = await client.post(
        "/api/agencies",
        json={"agency_name": "Legacy Static", "feed_url": "http://ls.example.com"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    aid = created.json()["agency_id"]
    async with app.state.pool.acquire() as conn:
        await conn.execute("UPDATE agencies SET static_strategy = 'legacy_scraper' WHERE agency_id = $1", aid)

    resp = await client.patch(
        f"/api/agencies/{aid}",
        json={"agency_name": "Legacy Static 2", "static_strategy": "legacy_scraper"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert resp.status_code == 200
    assert resp.json()["agency_name"] == "Legacy Static 2"

    changed = await client.patch(
        f"/api/agencies/{aid}",
        json={"static_strategy": "another_unknown"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert changed.status_code == 422


async def _audit_count(agency_id: int, kind: str) -> int:
    from api.main import app

    async with app.state.pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT count(*) AS n FROM login_events WHERE kind=$1 AND meta->>'agency_id' = $2",
            kind,
            str(agency_id),
        )
    return row["n"]


@pytest.mark.asyncio
async def test_soft_delete_idempotent(agencies_client):
    client, sid = agencies_client
    create_resp = await client.post(
        "/api/agencies",
        json={"agency_name": "Idem", "feed_url": "http://i.example.com"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    aid = create_resp.json()["agency_id"]
    await client.delete(f"/api/agencies/{aid}", headers={"Origin": TEST_ORIGIN}, cookies={"sid": sid})
    resp2 = await client.delete(f"/api/agencies/{aid}", headers={"Origin": TEST_ORIGIN}, cookies={"sid": sid})
    assert resp2.status_code == 204  # idempotent
    # The guard (tag == "UPDATE 1") must stop the second delete from writing
    # a duplicate audit row — this is the behavior the idempotency is for.
    assert await _audit_count(aid, "agency_deleted") == 1


@pytest.mark.asyncio
async def test_only_one_concurrent_restore_matches_the_deleted_row(agencies_client):
    """Exactly one of two overlapping restores may observe the transition.

    Driven at the connection level, not through two HTTP calls: those do not
    reliably interleave, so an HTTP-level version of this test passes even
    against the racy implementation and proves nothing. Here both statements
    are in flight before either commits, which is the situation the audit
    write has to be correct under. The guard living inside the UPDATE is what
    makes it so -- deciding from a preceding SELECT would let both callers
    see a deleted row and both record a restore.
    """
    client, sid = agencies_client
    create_resp = await client.post(
        "/api/agencies",
        json={"agency_name": "RestoreRace", "feed_url": "http://rr.example.com"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    aid = create_resp.json()["agency_id"]
    await client.delete(f"/api/agencies/{aid}", headers={"Origin": TEST_ORIGIN}, cookies={"sid": sid})

    sql = "UPDATE agencies SET deleted_at = NULL WHERE agency_id=$1 AND deleted_at IS NOT NULL RETURNING agency_id"
    pool = await _test_pool()
    async with pool.acquire() as c1, pool.acquire() as c2:

        async def attempt(conn):
            async with conn.transaction():
                return await conn.fetchrow(sql, aid)

        results = await asyncio.gather(attempt(c1), attempt(c2))

    assert sum(r is not None for r in results) == 1, (
        "both transactions matched the deleted row; the audit event would be written twice"
    )


@pytest.mark.asyncio
async def test_restore_idempotent(agencies_client):
    client, sid = agencies_client
    create_resp = await client.post(
        "/api/agencies",
        json={"agency_name": "RestoreIdem", "feed_url": "http://ri.example.com"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    aid = create_resp.json()["agency_id"]
    await client.delete(f"/api/agencies/{aid}", headers={"Origin": TEST_ORIGIN}, cookies={"sid": sid})

    resp1 = await client.post(f"/api/agencies/{aid}/restore", headers={"Origin": TEST_ORIGIN}, cookies={"sid": sid})
    resp2 = await client.post(f"/api/agencies/{aid}/restore", headers={"Origin": TEST_ORIGIN}, cookies={"sid": sid})
    assert resp1.status_code == 200
    assert resp2.status_code == 200  # restoring an already-active agency is a no-op, not an error
    assert resp2.json()["deleted_at"] is None
    # Re-restoring an already-active agency must not write a second audit row.
    assert await _audit_count(aid, "agency_restored") == 1


@pytest.mark.asyncio
async def test_create_agency_rejects_internal_ip(agencies_client_real_validator):
    client, sid = agencies_client_real_validator
    resp = await client.post(
        "/api/agencies",
        json={"agency_name": "SSRF", "feed_url": "http://192.168.1.1/feed"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_list_agencies_includes_latest_data_date(agencies_client):
    client, sid = agencies_client
    create_resp = await client.post(
        "/api/agencies",
        json={"agency_name": "HasData", "feed_url": "http://hasdata.example.com"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    aid = create_resp.json()["agency_id"]
    from api.main import app

    async with app.state.pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO agg_route_daily "
            "(agency_id, date, route_code, service_type, avg_delay_sec, "
            "worst_delay_sec, trips_observed, samples, last_seen_at, sum_delay_sec) "
            "VALUES ($1, $2, 'R1', '平日', 120, 180, 5, 50, now(), 6000)",
            aid,
            date(2026, 6, 15),
        )
    resp = await client.get("/api/agencies")
    assert resp.status_code == 200
    by_id = {a["agency_id"]: a for a in resp.json()}
    assert by_id[aid]["latest_data_date"] == "2026-06-15"


@pytest.mark.asyncio
async def test_list_agencies_latest_data_date_null_when_no_data(agencies_client):
    client, sid = agencies_client
    create_resp = await client.post(
        "/api/agencies",
        json={"agency_name": "NoData", "feed_url": "http://nodata.example.com"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    aid = create_resp.json()["agency_id"]
    resp = await client.get("/api/agencies")
    assert resp.status_code == 200
    by_id = {a["agency_id"]: a for a in resp.json()}
    assert by_id[aid]["latest_data_date"] is None


@pytest.mark.asyncio
async def test_get_agency_includes_latest_data_date(agencies_client):
    client, sid = agencies_client
    create_resp = await client.post(
        "/api/agencies",
        json={"agency_name": "SingleFetch", "feed_url": "http://single.example.com"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    aid = create_resp.json()["agency_id"]
    from api.main import app

    async with app.state.pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO agg_route_daily "
            "(agency_id, date, route_code, service_type, avg_delay_sec, "
            "worst_delay_sec, trips_observed, samples, last_seen_at, sum_delay_sec) "
            "VALUES ($1, $2, 'R1', '平日', 60, 90, 3, 20, now(), 1200)",
            aid,
            date(2026, 5, 1),
        )
    resp = await client.get(f"/api/agencies/{aid}")
    assert resp.status_code == 200
    assert resp.json()["latest_data_date"] == "2026-05-01"


async def _probe_count(agency_id: int) -> int:
    from api.main import app

    async with app.state.pool.acquire() as conn:
        return await conn.fetchval("SELECT count(*) FROM rt_field_coverage_probes WHERE agency_id = $1", agency_id)


async def _create_probed_agency(client, sid, name: str, feed_url: str) -> int:
    """Create an agency and record a full affirmative coverage verdict for it."""
    from api.main import app
    from tests.conftest import confirm_rt_field_coverage

    create_resp = await client.post(
        "/api/agencies",
        json={"agency_name": name, "feed_url": feed_url},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert create_resp.status_code == 201, create_resp.text
    aid = create_resp.json()["agency_id"]
    async with app.state.pool.acquire() as conn:
        await confirm_rt_field_coverage(conn, aid)
    return aid


@pytest.mark.asyncio
async def test_patch_feed_url_discards_the_coverage_verdict(agencies_client):
    """Repointing an agency at a different feed must not let the new feed
    inherit the old one's verified RT field coverage: the verdict describes
    the probed feed, so it has to be re-earned by a probe run."""
    client, sid = agencies_client
    aid = await _create_probed_agency(client, sid, "Repoint", "http://old.example.com/tu.bin")
    assert await _probe_count(aid) == 4

    resp = await client.patch(
        f"/api/agencies/{aid}",
        json={"feed_url": "http://new.example.com/tu.bin"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert resp.status_code == 200
    assert resp.json()["feed_url"] == "http://new.example.com/tu.bin"
    assert await _probe_count(aid) == 0


@pytest.mark.asyncio
async def test_patch_resubmitting_the_same_feed_url_keeps_the_verdict(agencies_client):
    """A write that resubmits the current URL is not a repoint, so it must
    not cost the agency coverage it has already been probed for."""
    client, sid = agencies_client
    aid = await _create_probed_agency(client, sid, "SameURL", "http://same.example.com/tu.bin")

    resp = await client.patch(
        f"/api/agencies/{aid}",
        json={"agency_name": "SameURL renamed", "feed_url": "http://same.example.com/tu.bin"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert resp.status_code == 200
    assert await _probe_count(aid) == 4


@pytest.mark.asyncio
async def test_patch_other_fields_keeps_the_verdict(agencies_client):
    """Coverage follows the feed, so an edit that leaves feed_url alone
    (here ingest_strategy, the gate's other half) leaves the verdict too."""
    client, sid = agencies_client
    aid = await _create_probed_agency(client, sid, "OtherFields", "http://other.example.com/tu.bin")

    resp = await client.patch(
        f"/api/agencies/{aid}",
        json={"ingest_strategy": "static_join"},
        headers={"Origin": TEST_ORIGIN},
        cookies={"sid": sid},
    )
    assert resp.status_code == 200
    assert await _probe_count(aid) == 4


@pytest.mark.asyncio
async def test_every_agency_mutation_records_the_actors_ip_and_browser(agencies_client):
    from api.main import app

    client, sid = agencies_client
    kw = {"headers": {"Origin": TEST_ORIGIN, "User-Agent": "admin-console/1"}, "cookies": {"sid": sid}}
    payload = {"agency_name": "Audited", "feed_url": "http://a.example.com"}
    created = await client.post("/api/agencies", json=payload, **kw)
    aid = created.json()["agency_id"]
    assert (await client.patch(f"/api/agencies/{aid}", json={"agency_name": "Audited 2"}, **kw)).status_code == 200
    assert (await client.delete(f"/api/agencies/{aid}", **kw)).status_code == 204
    assert (await client.post(f"/api/agencies/{aid}/restore", **kw)).status_code == 200

    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT action, host(ip) AS ip FROM admin_audit WHERE target_type = 'agency' AND target_id = $1",
            str(aid),
        )
        events = await conn.fetch(
            "SELECT kind, host(ip) AS ip, user_agent FROM login_events WHERE meta->>'agency_id' = $1 ORDER BY event_id",
            str(aid),
        )
    # ASGITransport reports the client as 127.0.0.1.
    assert {r["action"]: r["ip"] for r in rows} == {
        action: "127.0.0.1" for action in ("agency.created", "agency.updated", "agency.deleted", "agency.restored")
    }
    assert [(e["kind"], e["ip"], e["user_agent"]) for e in events] == [
        (kind, "127.0.0.1", "admin-console/1")
        for kind in ("agency_created", "agency_updated", "agency_deleted", "agency_restored")
    ]


@pytest.mark.asyncio
async def test_the_catalogue_states_each_agencys_capability_tier(agencies_client):
    """The picker and every agency page read the tier from the catalogue, so
    the list and the single read both carry it, derived from the agency's
    ingest strategy and its RT coverage probe verdicts."""
    from api.main import app
    from tests.conftest import confirm_rt_field_coverage

    client, _sid = agencies_client
    async with app.state.pool.acquire() as conn:
        ids = {}
        for name, strategy in (("Joined", "static_join"), ("Regex", "aomori_regex"), ("Refuted", "static_join")):
            ids[name] = await conn.fetchval(
                "INSERT INTO agencies (agency_name, feed_url, ingest_strategy) VALUES ($1, $2, $3) RETURNING agency_id",
                name,
                f"http://{name.lower()}.example.com/rt",
                strategy,
            )
        await confirm_rt_field_coverage(conn, ids["Joined"], ids["Regex"])
        await confirm_rt_field_coverage(conn, ids["Refuted"], confirmed=False)

    listed = {a["agency_id"]: a["capability_tier"] for a in (await client.get("/api/agencies")).json()}
    assert listed == {ids["Joined"]: "full", ids["Regex"]: "basic", ids["Refuted"]: "basic"}
    for name, tier in (("Joined", "full"), ("Regex", "basic")):
        assert (await client.get(f"/api/agencies/{ids[name]}")).json()["capability_tier"] == tier


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "alerts_url", ["file:///etc/passwd", "http://127.0.0.1/alerts.bin", "http://169.254.169.254/latest/meta-data"]
)
async def test_an_alerts_url_the_ssrf_guard_refuses_is_never_stored(agencies_client_real_validator, alerts_url):
    client, sid = agencies_client_real_validator
    kw = {"headers": {"Origin": TEST_ORIGIN}, "cookies": {"sid": sid}}
    created = await client.post(
        "/api/agencies",
        json={"agency_name": "Alerts", "feed_url": "http://example.com", "alerts_url": alerts_url},
        **kw,
    )
    assert created.status_code == 422
    created = await client.post("/api/agencies", json={"agency_name": "Alerts", "feed_url": "http://example.com"}, **kw)
    assert created.status_code == 201, created.text
    aid = created.json()["agency_id"]
    resp = await client.patch(f"/api/agencies/{aid}", json={"alerts_url": alerts_url}, **kw)
    assert resp.status_code == 422
    assert "alerts_url" in resp.json()["detail"]
    listing = await client.get("/api/admin/agencies", cookies={"sid": sid})
    assert [a["alerts_url"] for a in listing.json()] == [None]


@pytest.mark.asyncio
async def test_an_admin_sets_and_clears_the_alerts_url_audited_and_only_admins_see_it(agencies_client):
    from api.main import app

    client, sid = agencies_client
    kw = {"headers": {"Origin": TEST_ORIGIN}, "cookies": {"sid": sid}}
    created = await client.post("/api/agencies", json={"agency_name": "A", "feed_url": "http://a.example.com"}, **kw)
    aid = created.json()["agency_id"]
    url = "https://alerts.example.com/realtime/8/alerts.bin"
    resp = await client.patch(f"/api/agencies/{aid}", json={"alerts_url": f"  {url} "}, **kw)
    assert resp.status_code == 200
    assert resp.json()["alerts_url"] == url
    assert [a["alerts_url"] for a in (await client.get("/api/admin/agencies", cookies={"sid": sid})).json()] == [url]
    assert all("alerts_url" not in a for a in (await client.get("/api/agencies")).json())
    assert "alerts_url" not in (await client.get(f"/api/agencies/{aid}")).json()
    cleared = await client.patch(f"/api/agencies/{aid}", json={"alerts_url": ""}, **kw)
    assert cleared.json()["alerts_url"] is None
    async with app.state.pool.acquire() as conn:
        audits = await conn.fetch(
            "SELECT before->>'alerts_url' AS b, after->>'alerts_url' AS a FROM admin_audit "
            "WHERE action = 'agency.updated' AND target_id = $1 ORDER BY id",
            str(aid),
        )
    assert [(r["b"], r["a"]) for r in audits] == [(None, url), (url, None)]


@pytest.mark.asyncio
async def test_setting_an_alerts_url_needs_an_admin_and_a_same_site_origin(agencies_client):
    client, sid = agencies_client
    kw = {"headers": {"Origin": TEST_ORIGIN}, "cookies": {"sid": sid}}
    aid = (
        await client.post("/api/agencies", json={"agency_name": "A", "feed_url": "http://a.example.com"}, **kw)
    ).json()["agency_id"]
    body = {"alerts_url": "https://alerts.example.com/a.bin"}
    anonymous = await client.patch(f"/api/agencies/{aid}", json=body, headers={"Origin": TEST_ORIGIN})
    assert anonymous.status_code in (401, 403)
    cross_site = await client.patch(
        f"/api/agencies/{aid}", json=body, headers={"Origin": "https://evil.example"}, cookies={"sid": sid}
    )
    assert cross_site.status_code == 403
    assert (await client.get("/api/admin/agencies", cookies={"sid": sid})).json()[0]["alerts_url"] is None
