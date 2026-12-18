# ── Stage 1: build the frontend ──────────────────────────────────────────────
FROM node:26-alpine AS frontend
WORKDIR /fe
COPY frontend/package.json frontend/package-lock.json* frontend/.npmrc* ./
RUN npm ci
COPY frontend/ ./
RUN npm run build
# Strip the build-time-only Vite manifest dir before it ships into the
# production static tree, where api/main.py's SPA fallback would otherwise
# serve it publicly. Shared with Makefile's `bake` target via
# scripts/strip_vite_manifest.sh — see that file for why — so the two build
# paths (container image vs. `make bake`) can't drift out of sync.
COPY scripts/strip_vite_manifest.sh /tmp/strip_vite_manifest.sh
RUN sh /tmp/strip_vite_manifest.sh dist

# ── Stage 2: build the native GTFS-RT decoder ────────────────────────────────
# The same base as the final stage, so the wheel links against the glibc it
# runs on. rustup-init is pinned by version and checksum, and
# native/rust-toolchain.toml pins the compiler, which rustup installs on the
# first cargo call, inside the wheel build.
FROM python:3.15-slim AS native
ARG RUSTUP_VERSION=1.29.4
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/*
ENV RUSTUP_HOME=/opt/rustup CARGO_HOME=/opt/cargo PATH=/opt/cargo/bin:$PATH
RUN set -eu; \
    case "$(dpkg --print-architecture)" in \
      amd64) target=x86_64-unknown-linux-gnu; \
             sha=dd881cd289f588cae10e098b675fe77e2dc66cba7246a2ef2381f33a0f363c13 ;; \
      arm64) target=aarch64-unknown-linux-gnu; \
             sha=62688ed6e38d7331725d3d7d6029811188350be85d74f07f6edf22929a8a9125 ;; \
      *) echo "no pinned rustup-init for $(dpkg --print-architecture)" >&2; exit 1 ;; \
    esac; \
    curl --proto '=https' --tlsv1.2 -fsSL -o /tmp/rustup-init \
      "https://static.rust-lang.org/rustup/archive/${RUSTUP_VERSION}/${target}/rustup-init"; \
    echo "${sha}  /tmp/rustup-init" | sha256sum -c -; \
    chmod +x /tmp/rustup-init; \
    /tmp/rustup-init -y --profile minimal --default-toolchain none --no-modify-path; \
    rm /tmp/rustup-init
COPY native/ /native/
RUN pip wheel --no-cache-dir --no-deps --wheel-dir /wheels /native/transit_native

# ── Stage 3: Python API + bundled static ─────────────────────────────────────
FROM python:3.15-slim
WORKDIR /app

RUN pip install --no-cache-dir poetry==2.5.1

COPY pyproject.toml poetry.lock ./
RUN poetry config virtualenvs.create false \
    && poetry install --only main --no-root --no-interaction

# After the dependencies, so a decoder change leaves their layer cached. The
# decoder is optional to the code (static_join falls back to Python), so
# CI's image smoke test is what keeps the image from shipping without it.
COPY --from=native /wheels/ /tmp/wheels/
RUN pip install --no-cache-dir --no-deps /tmp/wheels/*.whl && rm -rf /tmp/wheels

# Run as an unprivileged user: a container escape or dependency RCE then
# lands with no write access outside /app and no root inside it. The user is
# created before the COPYs so they can set ownership directly: a later
# `chown -R` would instead rewrite every copied path into a new layer, and
# because layer diffs are file-granular that duplicates the whole tree's bytes
# in the image for a metadata-only change. /app itself is chowned too, so the
# ingest strategies can still create their per-agency directories under it.
# /app/archive is where the standalone poller's volume mounts (compose.yml).
RUN adduser --system --group --no-create-home app \
    && chown app:app /app \
    && install -d -o app -g app /app/archive

COPY --chown=app:app . .
COPY --from=frontend --chown=app:app /fe/dist /app/api/static

USER app

EXPOSE 8000

# Poll the same liveness endpoint a load balancer would, on the same port
# uvicorn actually binds (respects $PORT, matching the CMD below) — so a
# hung/deadlocked process gets marked unhealthy instead of serving errors
# indefinitely.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "\
import os, sys, urllib.request; \
port = os.environ.get('PORT', '8000'); \
sys.exit(0 if urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=4).status == 200 else 1)"

# Railway's edge is the only network path to the container and the one proxy
# in front of it, so the client address is the X-Forwarded-For entry that edge
# appended: the rightmost (api/middleware/forwarded.py). A deployment behind
# more proxies sets FORWARDED_HOPS to their count. uvicorn's own proxy-header
# handling stays off, since trusting every peer makes it read the leftmost
# entry, which a client can write.
ENV FORWARDED_HOPS=1

# The commit this image was built from, which `schema-up` records as the
# release (pipeline/deploys.py). Declared last because a new value rebuilds
# every layer after it.
ARG GIT_SHA=
ENV GIT_SHA=${GIT_SHA}
CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log --no-proxy-headers"]
