"""FastAPI application bootstrap.

Wires routers, middleware, lifespan (asyncpg pool + a warning when no LLM provider
is configured), CORS, and an optional SPA static mount. In production the multistage Dockerfile copies
the built React frontend into ``api/static/``; this module then mounts the SPA
at ``/`` with an explicit JSON 404 for unknown ``/api/*`` paths so frontend
fetches keep getting structured errors instead of HTML index pages.
"""

import asyncio
import logging
import os
import os.path
from collections.abc import Awaitable
from contextlib import asynccontextmanager
from typing import Literal

import asyncpg
from clickhouse_connect.driver.exceptions import DatabaseError as ClickHouseDatabaseError
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.sessions import SessionMiddleware as StarletteSessionMiddleware

from api import activity, retention
from api.aggregate_errors import aggregate_not_ready_handler
from api.clickhouse import get_ch_client
from api.deps import PG_SESSION_SETTINGS
from api.logging_config import configure as configure_logging
from api.middleware.cancel_on_disconnect import CancelGETOnDisconnectMiddleware
from api.middleware.forwarded import ForwardedClientMiddleware, forwarded_hops
from api.middleware.locale import LocaleMiddleware
from api.middleware.ratelimit import limiter
from api.middleware.request_log import RequestLogMiddleware
from api.middleware.session import SessionMiddleware
from api.middleware.usage import UsageCountMiddleware
from api.query_timeout import clickhouse_error_handler
from api.range_not_retained import range_not_retained_handler, recheck_live_reads
from api.routers.admin import router as admin_router
from api.routers.admin_agencies import router as admin_agencies_router
from api.routers.admin_annotations import router as admin_annotations_router
from api.routers.admin_ask import router as admin_ask_router
from api.routers.admin_corridors import router as admin_corridors_router
from api.routers.admin_experiments import router as admin_experiments_router
from api.routers.admin_flags import router as admin_flags_router
from api.routers.admin_ridership import router as admin_ridership_router
from api.routers.admin_transfers import router as admin_transfers_router
from api.routers.agencies import router as agencies_router
from api.routers.annotations import router as annotations_router
from api.routers.ask import router as ask_router
from api.routers.auth import router as auth_router
from api.routers.auth import seed_local_admin
from api.routers.conversations import router as conversations_router
from api.routers.corridors import router as corridors_router
from api.routers.debug import router as debug_router
from api.routers.experiments import router as experiments_router
from api.routers.internal import collector_router
from api.routers.internal import router as internal_router
from api.routers.map import router as map_router
from api.routers.me import router as me_router
from api.routers.ml import router as ml_router
from api.routers.network import router as network_router
from api.routers.overview import router as overview_router
from api.routers.places import router as places_router
from api.routers.replay import router as replay_router
from api.routers.report_cards import admin_router as admin_report_cards_router
from api.routers.report_cards import router as report_cards_router
from api.routers.reports import router as reports_router
from api.routers.scope_annotations import router as scope_annotations_router
from api.routers.scope_summary import router as scope_summary_router
from api.routers.segments import router as segments_router
from api.routers.snapshots import admin_router as admin_snapshots_router
from api.routers.snapshots import router as snapshots_router
from api.routers.static import router as static_router
from api.routers.timetable_revisions import router as timetable_revisions_router
from api.routers.transfers import router as transfers_router
from api.security import cookie_secure
from api.sso import DEV_SIGNING_KEY as _DEV_SIGNING_KEY
from api.sso import SSO_ENV as _AUTH_ENV
from api.sso import configured_signing_key, local_admin_enabled, session_signing_key, sign_in_enabled
from api.sso import sso_status as auth_status
from pipeline.agg_registry import METHOD_VERSION
from pipeline.db import DEFAULT_DATABASE_URL
from pipeline.flags import aflag, flag
from pipeline.query.llm_client import llm_available
from pipeline.retained_reads import RangeNotRetained
from pipeline.runs import reap_abandoned_runs_best_effort

_log = logging.getLogger(__name__)

DATABASE_URL = os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")

# Path prefixes the SPA fallback must NOT swallow. An unknown URL under one
# of these prefixes returns a structured JSON 404 instead of the SPA's
# index.html, so frontend fetches surface real errors instead of choking on
# HTML bodies. The SPA owns everything else — including ``/agencies/:id/map``
# (a client-side route, not the agency CRUD which lives under ``/api/agencies``).
_API_PREFIXES = ("api/", "health", "docs", "redoc", "openapi.json", "internal/")


def _validate_cors_origins(origins: list[str], allow_credentials: bool) -> None:
    """Reject the spec-incompatible CORS combo: ``*`` + ``Allow-Credentials``.

    Browsers silently block credentialed responses whose ``Access-Control-
    Allow-Origin`` is ``*``. Failing at startup surfaces the misconfiguration
    with a clear error instead of silent breakage at request time.
    """
    if allow_credentials and "*" in origins:
        raise RuntimeError(
            "CORS_ORIGINS contains '*' but allow_credentials=True. "
            "The CORS spec forbids the combination — list explicit origins."
        )


# `openssl rand -hex 32` yields 64 characters; anything under 32 is a
# hand-typed value worth a warning, though refusing it would strand
# deployments that already run on one.
_MIN_SIGNING_KEY_LENGTH = 32


def _validate_session_signing_key(enabled: bool, signing_key: str | None) -> None:
    """Refuse to boot with any sign-in method on (OAuth or the break-glass local
    admin) unless SESSION_SIGNING_KEY is a real secret. A missing key falls back
    to the public dev key, which every cookie signer and keyed digest would then
    use, so anyone could compute them. Warns about a short key without refusing
    it. No-op when no sign-in method is on."""
    if not enabled:
        return
    if signing_key is None or signing_key == _DEV_SIGNING_KEY:
        raise RuntimeError(
            "SESSION_SIGNING_KEY is missing or the public dev default while a sign-in method "
            "(OAuth or DEFAULT_ADMIN_USERNAME/DEFAULT_ADMIN_PASSWORD) is enabled. "
            "Generate one with `openssl rand -hex 32` and set it."
        )
    if len(signing_key) < _MIN_SIGNING_KEY_LENGTH:
        _log.warning(
            "SESSION_SIGNING_KEY is shorter than %d characters; replace it with `openssl rand -hex 32`.",
            _MIN_SIGNING_KEY_LENGTH,
        )


def _openapi_docs_enabled() -> bool:
    """Whether ``/docs``, ``/redoc`` and ``/openapi.json`` should be exposed.

    Off unless ``OPENAPI_DOCS_ENABLED`` says otherwise, matching
    ``PERF_DEBUG_ENABLED``: a deployment that configures nothing publishes no
    schema. The HTTPS signal behind ``cookie_secure()`` cannot stand in for
    "is this production" here, because ``PUBLIC_BASE_URL`` is only set when
    SSO is configured — a live HTTPS deployment without SSO leaves it at its
    localhost default, which would read as local dev and expose the schema.

    Local dev gets the docs from ``.env.example``, which turns them on and is
    only ever copied into a developer's own ``.env``.
    """
    return os.environ.get("OPENAPI_DOCS_ENABLED", "").strip().lower() in ("1", "true", "yes")


def _require_docs_enabled() -> None:
    """404 the docs surface when disabled, matching ``debug._require_enabled``'s
    disabled-looks-nonexistent convention (never a 403 that would confirm the
    route exists).

    Checked as a per-route dependency rather than at app construction: unlike
    ``docs_url``/``redoc_url``/``openapi_url`` (fixed for the process's whole
    lifetime once passed to ``FastAPI(...)``), this runs on every request, so
    a ``feature_flags`` override on ``openapi_docs_enabled`` -- or an env
    change -- takes effect without a restart.
    """
    if not flag("openapi_docs_enabled", _openapi_docs_enabled()):
        raise HTTPException(status_code=404, detail="Not found")


async def _close_startup_resources(app: FastAPI) -> None:
    """Close the ClickHouse client and the connection pool, tolerating either
    being absent or already failed. Shared by the startup-failure path and
    the normal shutdown so the two cannot drift."""
    client = getattr(app.state, "ch_client", None)
    if client is not None:
        try:
            await client.close()
        except Exception:
            _log.warning("ClickHouse client failed to close cleanly", exc_info=True)
    pool = getattr(app.state, "pool", None)
    if pool is not None:
        try:
            await pool.close()
        except Exception:
            _log.warning("Connection pool failed to close cleanly", exc_info=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Validate required env, open the asyncpg pool, and tear it down on exit.

    OAuth env is optional in aggregate: all four client vars present → SSO on;
    none present → SSO off (the OAuth routes return 503). A partial set is
    rejected as a misconfiguration since a half-wired OAuth flow would leak
    state cookies without ever completing. Any sign-in method, SSO or the
    local admin, also requires a real ``SESSION_SIGNING_KEY``.
    """
    from pipeline.flags import warm as warm_flags

    if not llm_available():
        _log.warning("No LLM provider key configured; LLM-backed Ask features are disabled")
    sso_enabled, missing = auth_status()
    if not sso_enabled and len(missing) != len(_AUTH_ENV):
        raise RuntimeError(
            f"Partial OAuth env: missing {', '.join(missing)}. "
            "Set all four OAuth client variables or none — half-wired OAuth is unsafe."
        )
    _validate_session_signing_key(sign_in_enabled(), configured_signing_key())
    # max_size=20 (asyncpg default 10): a cold overview request holds at most
    # OVERVIEW_FANOUT_LIMIT connections at once. It takes no request
    # connection; each fanned-out stage acquires its own under that bound, and
    # the few acquires before the fan-out run one at a time and are returned
    # first. The pool therefore fills only once 20 / OVERVIEW_FANOUT_LIMIT cold
    # overview requests overlap.
    app.state.pool = await asyncpg.create_pool(
        DATABASE_URL, server_settings=PG_SESSION_SETTINGS, min_size=10, max_size=20
    )

    # Everything below reuses app.state.pool, so any failure here must close
    # it before re-raising — this generator's own cleanup after `yield` never
    # runs unless `yield` is actually reached, otherwise the pool leaks.
    try:
        # Resolve the flags once here, off the request path. Every later
        # refresh happens on a background thread, so this is the one read
        # that would otherwise land on the event loop -- inside whichever
        # request happened to touch a flag first.
        await asyncio.to_thread(warm_flags)
        # Non-fatal: ClickHouse only backs a subset of routes (live and
        # per-day reads, narrowed-filter report fallbacks, and the admin
        # board/ops freshness probe, which degrades without it). Postgres-only
        # routes (auth, the rest of admin, PostGIS heatmap, any time_band="all"
        # report path reading agg_* tables) have
        # nothing to do with ClickHouse and must keep working even if it's down
        # or misconfigured. api.deps.get_ch hands routes a stand-in for a None
        # client that raises a clean 503 lazily, only if something actually
        # tries to use it.
        try:
            app.state.ch_client = await get_ch_client()
        except KeyError as exc:
            _log.warning(
                "ClickHouse client not started — missing required env var %s. "
                "ClickHouse-dependent routes will return 503; Postgres-only routes are unaffected.",
                exc,
            )
            app.state.ch_client = None
        except Exception:
            _log.warning(
                "ClickHouse client not started — connection failed. "
                "ClickHouse-dependent routes will return 503; Postgres-only routes are unaffected.",
                exc_info=True,
            )
            app.state.ch_client = None

        # Close any run row left `running` by a process that died mid-job:
        # this process is the first thing up after such a death, and a bar
        # with no end is indistinguishable from work still in flight. Runs
        # off the event loop and never raises -- a tidy-up must not be able
        # to stop the API from booting.
        reaped = await asyncio.to_thread(reap_abandoned_runs_best_effort, DATABASE_URL)
        if reaped:
            _log.warning("Closed %d pipeline run(s) abandoned by a previous process", reaped)

        # Break-glass local-admin account (independent of the OAuth env block
        # above) — no-ops unless DEFAULT_ADMIN_USERNAME/DEFAULT_ADMIN_PASSWORD
        # are both set. See api.routers.auth.seed_local_admin.
        await seed_local_admin(app.state.pool)

        activity.start(app)
        retention.start(app)
    except Exception:
        # Close what startup already opened, in the same order the shutdown
        # path below uses. The ClickHouse client is opened inside this same
        # try, so a failure after it leaks its HTTP session otherwise.
        # Cleanup failures are logged, never raised: the startup error is the
        # one worth reporting, and letting a close() failure replace it would
        # hide the actual cause.
        await _close_startup_resources(app)
        raise

    yield
    await retention.stop(app)
    await activity.stop(app)
    await _close_startup_resources(app)


_CORS_ORIGINS = [o.strip() for o in os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]

configure_logging()

# FastAPI's own docs_url/redoc_url/openapi_url are fixed at construction --
# no per-request hook to gate them dynamically. Disable the built-ins and
# register equivalent routes below (after the routers), each behind
# Depends(_require_docs_enabled), so the flag/env check happens per request.
app = FastAPI(
    title="Transit Delay API",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    dependencies=[Depends(recheck_live_reads, scope="function")],
)
app.state.limiter = limiter
# slowapi's handler is typed against its own exception class, not Starlette's
# broader (Request, Exception) signature — runtime contract is fine.
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]
# A read endpoint hitting an agg_* table that doesn't exist yet (deployment behind
# on migrations) degrades to a localized 503 instead of an opaque 500.
app.add_exception_handler(asyncpg.exceptions.UndefinedTableError, aggregate_not_ready_handler)  # type: ignore[arg-type]
# A ClickHouse read that runs out its time budget answers a localized 504 the
# client does not retry; any other ClickHouse error stays a 500.
app.add_exception_handler(ClickHouseDatabaseError, clickhouse_error_handler)  # type: ignore[arg-type]
# A live scan of `updates` over a range that starts before the agency's
# retention floor answers a localized 422 naming the floor.
app.add_exception_handler(RangeNotRetained, range_not_retained_handler)
# Starlette wraps middleware in reverse-add order — the LAST add_middleware
# call runs FIRST on each request. The add_middleware calls below, outermost
# (runs first on a request) to innermost (closest to the routers):
#   ForwardedClientMiddleware      (resolves the real client address)
#   RequestLogMiddleware           (request_id, timing, access log)
#   CORSMiddleware                 (cross-origin SSO headers)
#   StarletteSessionMiddleware     (Authlib needs request.session)
#   SessionMiddleware              (loads request.state.user from sid cookie)
#   UsageCountMiddleware           (counts each finished /api/ request, signed in or out)
#   LocaleMiddleware               (parses Accept-Language → request.state.locale)
#   CancelGETOnDisconnectMiddleware (cancels GET handler tasks when the client
#                                    disconnects, so aborted SPA fetches also
#                                    cancel the asyncpg query instead of letting
#                                    heavy scans run to completion; GET-only by
#                                    design — see api/middleware/cancel_on_disconnect.py)
#   GZipMiddleware                 (compresses responses for clients that accept gzip)
# That means require_user/require_admin see request.state.user before any
# router runs, which is what we want.
# Innermost, next to the routers, so it sees each response whole: the outer
# middlewares stream the body, and a streamed body is compressed whatever its
# size. Map and report payloads run to megabytes; small ones aren't worth the
# CPU, and Starlette leaves event streams alone. Level 6: most of level 9's
# saving, at a fraction of the event-loop time small bodies are compressed in.
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)
app.add_middleware(CancelGETOnDisconnectMiddleware)
app.add_middleware(LocaleMiddleware)
app.add_middleware(UsageCountMiddleware)
app.add_middleware(SessionMiddleware)
app.add_middleware(
    StarletteSessionMiddleware,
    secret_key=session_signing_key(),
    session_cookie="auth_tmp",
    max_age=600,
    # Secure when the deployment is HTTPS (PUBLIC_BASE_URL). TLS terminates at
    # Railway's edge — the browser↔edge hop is HTTPS, so a Secure cookie is sent;
    # the edge↔app hop being plain HTTP doesn't matter for the Secure flag.
    https_only=cookie_secure(),
    same_site="lax",
)
# Cross-origin SSO from the Vite dev server (:5173 → :8000) needs both
# the sid cookie sent (credentials: 'include' on the client) and the
# Access-Control-Allow-Credentials response header. Wildcard origins
# are incompatible with that combo — _validate_cors_origins enforces.
_validate_cors_origins(_CORS_ORIGINS, allow_credentials=True)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
    allow_headers=["Content-Type"],
)
# Sees the final status after every inner middleware ran. Assigns
# request_id, times the request, emits one INFO log to 'api.access' per
# request.
app.add_middleware(RequestLogMiddleware)
# Outside even the access log, so the log, the rate limiter and every audit
# row read the caller's address rather than the edge proxy's.
app.add_middleware(ForwardedClientMiddleware, hops=forwarded_hops())

app.include_router(admin_router)
app.include_router(admin_agencies_router)
app.include_router(admin_annotations_router)
app.include_router(admin_ask_router)
app.include_router(admin_flags_router)
app.include_router(admin_corridors_router)
app.include_router(admin_experiments_router)
app.include_router(admin_transfers_router)
app.include_router(admin_ridership_router)
app.include_router(admin_snapshots_router)
app.include_router(admin_report_cards_router)
app.include_router(agencies_router)
app.include_router(annotations_router)
app.include_router(ask_router)
app.include_router(auth_router)
app.include_router(conversations_router)
app.include_router(debug_router)
app.include_router(map_router)
app.include_router(ml_router)
app.include_router(me_router)
app.include_router(network_router)
app.include_router(overview_router)
app.include_router(places_router)
app.include_router(corridors_router)
app.include_router(experiments_router)
app.include_router(replay_router)
app.include_router(reports_router)
app.include_router(scope_annotations_router)
app.include_router(scope_summary_router)
app.include_router(snapshots_router)
app.include_router(static_router)
app.include_router(timetable_revisions_router)
app.include_router(transfers_router)
app.include_router(segments_router)
app.include_router(report_cards_router)
app.include_router(internal_router)
app.include_router(collector_router)


@app.get("/openapi.json", include_in_schema=False, dependencies=[Depends(_require_docs_enabled)])
async def _openapi_schema() -> JSONResponse:
    return JSONResponse(app.openapi())


@app.get("/docs", include_in_schema=False, dependencies=[Depends(_require_docs_enabled)])
async def _swagger_ui():
    return get_swagger_ui_html(openapi_url="/openapi.json", title=f"{app.title} - Swagger UI")


@app.get("/redoc", include_in_schema=False, dependencies=[Depends(_require_docs_enabled)])
async def _redoc_ui():
    return get_redoc_html(openapi_url="/openapi.json", title=f"{app.title} - ReDoc")


class HealthStatus(BaseModel):
    status: str


class ClientConfig(BaseModel):
    auth_enabled: bool
    local_admin_enabled: bool
    feedback_url: str | None
    llm_enabled: bool
    weather_enabled: bool
    method_version: str


# The SPA renders the feedback address as a link, so only these schemes leave the API
# (compared case-insensitively, as URI schemes are).
_FEEDBACK_SCHEMES = ("https://", "mailto:")


def feedback_url() -> str | None:
    """The deployment's feedback address (``FEEDBACK_URL``), or None when it names none the SPA should link to."""
    url = os.environ.get("FEEDBACK_URL", "").strip()
    return url if url.lower().startswith(_FEEDBACK_SCHEMES) else None


@app.get("/health", response_model=HealthStatus)
async def health():
    """Liveness probe. Returns ``{"status": "ok"}`` once the app is responding."""
    return {"status": "ok"}


# Each database gets this long to answer, so a hung one still lets the probe
# answer well inside an uptime monitor's own timeout.
READY_PROBE_TIMEOUT_SECONDS = 5.0


class ReadyStatus(BaseModel):
    status: Literal["ok", "unavailable"]
    postgres: Literal["ok", "down"]
    clickhouse: Literal["ok", "down"]


async def _answers(name: str, probe: Awaitable[object] | None) -> bool:
    if probe is None:
        return False
    try:
        await asyncio.wait_for(probe, READY_PROBE_TIMEOUT_SECONDS)
    except Exception:
        _log.warning("readiness: %s did not answer", name, exc_info=True)
        return False
    return True


@app.get("/health/ready", response_model=ReadyStatus, responses={503: {"model": ReadyStatus}})
async def ready(request: Request, response: Response) -> ReadyStatus:
    """Readiness, for an uptime monitor outside the machine: 200 when the app
    can query both databases, else 503 naming the one it cannot. `/health`
    answers whatever the databases do, and so does `/api/config`, whose flags
    keep their last value while Postgres is unreachable.

    A ClickHouse that was down when the app started stays down here until the
    app restarts, since the app opens its client only at startup.
    """
    ch = getattr(request.app.state, "ch_client", None)
    pg_ok, ch_ok = await asyncio.gather(
        _answers("Postgres", request.app.state.pool.fetchval("SELECT 1")),
        _answers("ClickHouse", ch.command("SELECT 1") if ch is not None else None),
    )
    if not (pg_ok and ch_ok):
        response.status_code = 503
    return ReadyStatus(
        status="ok" if pg_ok and ch_ok else "unavailable",
        postgres="ok" if pg_ok else "down",
        clickhouse="ok" if ch_ok else "down",
    )


# HEAD too: some uptime monitors probe with it, and a 405 would read as down.
# Its own route, left out of the schema, because one route for both methods
# gives them the same operationId.
app.head("/health/ready", response_model=ReadyStatus, include_in_schema=False)(ready)


@app.get("/api/config", response_model=ClientConfig)
async def config():
    """Public client config. Lets the SPA hide login UI when SSO is unconfigured,
    show/hide the break-glass local-admin password form, and link to the
    deployment's feedback address when it has one. ``llm_enabled`` is
    False when no LLM provider is usable or the operator's kill switch is off, so
    the SPA hides LLM-only affordances instead of offering ones that cannot answer.
    ``weather_enabled`` carries the one feature flag a screen must know before it
    fetches: with it off, Why mounts no weather panel and requests nothing.
    ``method_version`` names the method behind every figure, so a page can state it
    without fetching one. Only UI-gating flags and that version are published here."""
    enabled, _ = auth_status()
    return {
        "auth_enabled": enabled,
        "local_admin_enabled": local_admin_enabled(),
        "feedback_url": feedback_url(),
        "llm_enabled": llm_available() and await aflag("ask_llm_enabled"),
        "weather_enabled": await aflag("weather_ingest_enabled"),
        "method_version": METHOD_VERSION,
    }


def _maybe_mount_static(app: FastAPI) -> None:
    """Mount the built SPA at ``/`` if ``api/static/`` exists.

    Idempotent: prior ``assets`` and ``spa_fallback`` routes are stripped before
    re-adding, so this can be called repeatedly (e.g. from pytest fixtures
    monkeypatching ``STATIC_DIR``).

    The catch-all ``spa_fallback`` route serves ``index.html`` for any path that
    no router consumed, EXCEPT paths starting with API/health/doc prefixes —
    those return a JSON 404 so the frontend fetch layer can render a real error
    instead of trying to JSON-parse the SPA HTML. Vite's ``public/`` dir (e.g.
    the user-manual markdown + screenshots) is copied verbatim to the *root*
    of ``dist/`` at build time, not under ``assets/`` -- before falling back
    to ``index.html``, check whether the path resolves to a real file
    anywhere under ``STATIC_DIR`` and serve that instead, so those assets
    aren't silently swallowed into the SPA shell.
    """
    if not os.path.isdir(STATIC_DIR):
        return

    app.routes[:] = [r for r in app.routes if getattr(r, "name", None) not in ("spa_fallback", "assets")]

    assets_dir = os.path.join(STATIC_DIR, "assets")
    if os.path.isdir(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    index_path = os.path.join(STATIC_DIR, "index.html")
    static_root = os.path.realpath(STATIC_DIR)

    @app.get("/{full_path:path}", include_in_schema=False, name="spa_fallback")
    async def spa_fallback(full_path: str):
        """Serve a real file under ``STATIC_DIR`` if the path resolves to one;
        JSON 404 for unknown API paths; otherwise ``index.html`` for SPA routes."""
        if full_path.startswith(_API_PREFIXES):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        # Dot-prefixed segments (.vite/manifest.json, .env, .git/...) never
        # belong to the SPA's own public assets -- treat them as an SPA
        # route rather than a file lookup so a build-time artifact that
        # shouldn't have shipped (or any other dotfile that lands in
        # STATIC_DIR) is never served, regardless of what the build step
        # did or didn't clean up.
        # Trade-off: this blanket-blocks every dot-prefixed path segment, not
        # just .vite/ -- a future legitimate route
        # (e.g. /.well-known/...) would silently get this 200 SPA shell
        # instead of the real file or a real 404.
        if any(part.startswith(".") for part in full_path.split("/")):
            return FileResponse(index_path)
        # realpath collapses any ".." before the containment check, so a path
        # like "../../etc/passwd" can't escape static_root.
        candidate = os.path.realpath(os.path.join(STATIC_DIR, full_path))
        if os.path.commonpath([candidate, static_root]) == static_root and os.path.isfile(candidate):
            return FileResponse(candidate)
        return FileResponse(index_path)


_maybe_mount_static(app)
