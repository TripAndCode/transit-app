#!/usr/bin/env bash
# Enforce the rolling retention window on the collector's local spool. The
# horizons are the retention table in docs/ops-monitoring-deploy.md.
#   RT and VP tarballs: delete rt/ and vp/ *.tar.gz older than RETENTION_DAYS
#                 (default 90).
#   Static zips:  delete gtfs_static_*.zip older than STATIC_RETENTION_DAYS
#                 (default 365) EXCEPT the current latest.zip target.
# Live day dirs are never touched (only *.tar.gz files are matched).
#
# Refuses to run at all unless sync-r2.sh's success marker is fresh --
# deleting local data that was never confirmed mirrored to R2 would be
# permanent, unrecoverable loss. "sync-r2.sh mirrors everything before prune
# runs" is checked here, not just assumed.
#
# Never deletes while sync-r2.sh runs: it waits up to PRUNE_SYNC_WAIT_SECONDS
# (default 3600) for sync-r2.sh's lock and holds it until it exits, and
# refuses (exit 65) when the wait runs out.
#
# This is a coarse, time-based safety net, not the primary reclaim path:
# spool-cleanup.sh (runs daily, right after sync-r2.sh/verify-r2.sh) already
# removes each archive the moment R2 itself confirms that specific file is
# uploaded, well before RETENTION_DAYS elapses. A file surviving long enough
# for this script to consider it means spool-cleanup.sh could never confirm
# it in R2 -- this window exists to bound that case too, not to be the normal
# way local disk gets reclaimed.
set -euo pipefail

BASE_DIR="${COLLECTOR_BASE:-/home/opc/collector}"
RETENTION_DAYS="${RETENTION_DAYS-90}"
STATIC_RETENTION_DAYS="${STATIC_RETENTION_DAYS-365}"
OK_MARKER="${SYNC_R2_OK_MARKER:-$BASE_DIR/.sync-r2.last-ok}"
# Generous vs. sync-r2.sh's daily cadence -- catches a real multi-day outage
# (e.g. expired R2 credentials) well before RETENTION_DAYS could delete
# anything never actually mirrored, without false-alarming on one bad night.
MAX_STALE_DAYS="${SYNC_R2_MAX_STALE_DAYS-3}"
SYNC_LOCK="${SYNC_R2_LOCK:-$BASE_DIR/sync-r2.lock}"
PRUNE_SYNC_WAIT_SECONDS="${PRUNE_SYNC_WAIT_SECONDS-3600}"

# Reject non-numeric / empty retention windows before they reach find (per var).
case "$RETENTION_DAYS" in *[!0-9]*|'') echo "RETENTION_DAYS must be a positive integer" >&2; exit 64;; esac
case "$STATIC_RETENTION_DAYS" in *[!0-9]*|'') echo "STATIC_RETENTION_DAYS must be a positive integer" >&2; exit 64;; esac
case "$PRUNE_SYNC_WAIT_SECONDS" in *[!0-9]*|'') echo "PRUNE_SYNC_WAIT_SECONDS must be a non-negative integer" >&2; exit 64;; esac
PRUNE_SYNC_WAIT_SECONDS=$((10#$PRUNE_SYNC_WAIT_SECONDS))

# sync-r2.sh hands the AWS CLI links to the archives it mirrors, so an archive
# deleted mid-run fails that agency's sync and withholds the success marker.
# Unlike verify-r2.sh, which only reads and so merely waits for the lock, this
# script deletes: it holds the lock on fd 8 until it exits, so no sync can
# start between the wait and the last deletion. A sync-r2.sh run that fires
# meanwhile skips, and the next day's run mirrors what it would have. Waiting
# before the marker check below lets a sync that was still running count.
# Without flock (macOS dev/test boxes) it runs unlocked, like every script here.
if command -v flock >/dev/null 2>&1; then
    if ! { exec 8>"$SYNC_LOCK"; } 2>/dev/null || ! flock -w "$PRUNE_SYNC_WAIT_SECONDS" 8; then
        echo "prune.sh: REFUSING to run — sync-r2.sh still running, or its lock $SYNC_LOCK is" \
            "unusable: not acquired within ${PRUNE_SYNC_WAIT_SECONDS}s." >&2
        exit 65
    fi
else
    echo "prune.sh: WARNING flock not found — not waiting for an in-flight sync-r2.sh run" >&2
fi

if [ ! -f "$OK_MARKER" ]; then
    echo "prune.sh: REFUSING to run — $OK_MARKER is missing (sync-r2.sh has never completed" \
        "a fully-successful run). Local data has not been confirmed mirrored to R2." >&2
    exit 65
fi
if ! marker_epoch=$(date -r "$OK_MARKER" +%s 2>/dev/null || stat -f %m "$OK_MARKER" 2>/dev/null); then
    echo "prune.sh: REFUSING to run — could not read $OK_MARKER's mtime (neither" \
        "'date -r' nor 'stat -f' worked on this platform)." >&2
    exit 65
fi
stale_after=$(( MAX_STALE_DAYS * 86400 ))
if [ $(( $(date -u +%s) - marker_epoch )) -gt "$stale_after" ]; then
    echo "prune.sh: REFUSING to run — $OK_MARKER is more than $MAX_STALE_DAYS day(s) old." \
        "sync-r2.sh has not succeeded recently; check its cron.log output before" \
        "assuming local data is safe to delete." >&2
    exit 65
fi

for kind_dir in "$BASE_DIR"/data/*/rt "$BASE_DIR"/data/*/vp; do
    [ -d "$kind_dir" ] || continue
    find "$kind_dir" -maxdepth 1 -name '*.tar.gz' -type f -mtime "+$RETENTION_DAYS" -print -delete \
        | sed 's/^/pruned /'
done

for sdir in "$BASE_DIR"/data/*/static; do
    [ -d "$sdir" ] || continue
    keep=$(readlink "$sdir/latest.zip" 2>/dev/null || true)
    # Compare on basename so relative or absolute link targets both match.
    [ -n "$keep" ] && keep=$(basename "$keep")
    find "$sdir" -maxdepth 1 -name 'gtfs_static_*.zip' -type f -mtime "+$STATIC_RETENTION_DAYS" -print \
        | while read -r f; do
            [ "$(basename "$f")" = "$keep" ] && continue
            rm -f "$f"
            echo "pruned $f"
        done
done
