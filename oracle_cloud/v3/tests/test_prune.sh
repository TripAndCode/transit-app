#!/usr/bin/env bash
# prune.sh: deletes RT tarballs older than RETENTION_DAYS; keeps young ones,
# live day dirs, and the latest.zip target regardless of age. Refuses to
# run at all unless sync-r2.sh's success marker is fresh.
set -euo pipefail
cd "$(dirname "$0")"
source ./helpers.sh
setup_base
trap teardown_base EXIT

rt="$COLLECTOR_BASE/data/1/rt"; sdir="$COLLECTOR_BASE/data/1/static"
mkdir -p "$rt/29990101" "$sdir"
printf 'old' > "$rt/20200101.tar.gz"
printf 'new' > "$rt/29990102.tar.gz"
printf 'oldzip' > "$sdir/gtfs_static_20200101.zip"
printf 'livezip' > "$sdir/gtfs_static_20200102.zip"
ln -sfn gtfs_static_20200102.zip "$sdir/latest.zip"
# Age the old files (mtime 400 days back).
old_ts=$(date -v-400d +%Y%m%d%H%M 2>/dev/null || date -d "400 days ago" +%Y%m%d%H%M)
touch -t "$old_ts" "$rt/20200101.tar.gz" "$sdir/gtfs_static_20200101.zip" "$sdir/gtfs_static_20200102.zip"

# No sync-r2.sh success marker yet -> refuses to run, deletes nothing.
if RETENTION_DAYS=90 STATIC_RETENTION_DAYS=365 ../bin/prune.sh 2>/dev/null; then
    fail "prune.sh should refuse to run without a sync-r2.sh success marker"
fi
[ -f "$rt/20200101.tar.gz" ] || fail "prune.sh deleted files despite missing marker"
pass "prune.sh refuses to run when the sync-r2.sh marker is missing"

# Stale marker (older than SYNC_R2_MAX_STALE_DAYS) -> also refuses.
touch -t "$old_ts" "$COLLECTOR_BASE/.sync-r2.last-ok"
if RETENTION_DAYS=90 STATIC_RETENTION_DAYS=365 ../bin/prune.sh 2>/dev/null; then
    fail "prune.sh should refuse to run when the marker is stale"
fi
[ -f "$rt/20200101.tar.gz" ] || fail "prune.sh deleted files despite a stale marker"
pass "prune.sh refuses to run when the sync-r2.sh marker is stale"

# Fresh marker -> proceeds exactly as before.
touch "$COLLECTOR_BASE/.sync-r2.last-ok"
RETENTION_DAYS=90 STATIC_RETENTION_DAYS=365 ../bin/prune.sh

[ -f "$rt/20200101.tar.gz" ] && fail "old RT tarball survived"
[ -f "$rt/29990102.tar.gz" ] || fail "young RT tarball deleted"
[ -d "$rt/29990101" ] || fail "live day dir deleted"
[ -f "$sdir/gtfs_static_20200101.zip" ] && fail "old static survived"
[ -f "$sdir/gtfs_static_20200102.zip" ] || fail "latest.zip target deleted despite age"
pass "prune respects retention + latest target once the marker is fresh"

# VehiclePositions tarballs follow the same RETENTION_DAYS as RT ones; the
# live vp day dir is never touched.
vp="$COLLECTOR_BASE/data/8/vp"
mkdir -p "$vp/29990101"
printf 'oldvp' > "$vp/20200101.tar.gz"
printf 'newvp' > "$vp/29990102.tar.gz"
touch -t "$old_ts" "$vp/20200101.tar.gz"
touch "$COLLECTOR_BASE/.sync-r2.last-ok"
RETENTION_DAYS=90 STATIC_RETENTION_DAYS=365 ../bin/prune.sh > /dev/null
[ -f "$vp/20200101.tar.gz" ] && fail "old VP tarball survived"
[ -f "$vp/29990102.tar.gz" ] || fail "young VP tarball deleted"
[ -d "$vp/29990101" ] || fail "live vp day dir deleted"
pass "prune applies RETENTION_DAYS to VehiclePositions tarballs too"

# A non-numeric wait for sync-r2.sh's lock is rejected before anything else.
rc=0; PRUNE_SYNC_WAIT_SECONDS=soon ../bin/prune.sh 2>/dev/null || rc=$?
[ "$rc" -eq 64 ] || fail "a non-numeric PRUNE_SYNC_WAIT_SECONDS should exit 64, got $rc"
pass "a non-numeric PRUNE_SYNC_WAIT_SECONDS is rejected"

# sync-r2.sh hands the AWS CLI links to the archives it mirrors, so a tarball
# deleted while it runs fails that agency's sync and withholds the marker.
# prune.sh therefore waits for sync-r2.sh's lock and holds it while deleting.
# Where `flock` is absent (e.g. macOS) the scripts run unlocked and the tests
# above cover that path; this block skips cleanly.
if command -v flock >/dev/null 2>&1; then
    export OBJECT_STORE_ENDPOINT="https://example.r2.cloudflarestorage.com"
    export OBJECT_STORE_BUCKET="test-bucket"
    export OBJECT_STORE_ACCESS_KEY_ID="AKIDTEST"
    export OBJECT_STORE_SECRET_ACCESS_KEY="secrettest"
    # Fake aws for sync-r2.sh: announces the sync has started, takes
    # AWS_SYNC_SLEEP seconds per `s3 sync`, then fails the way the real CLI
    # does when a file it was handed is gone by the time it reads it.
    cat > "$SHIM_DIR/aws" <<'SHIM'
#!/usr/bin/env bash
if [ "$1" = s3 ] && [ "$2" = sync ]; then
    touch "$COLLECTOR_BASE/sync-started"
    sleep "${AWS_SYNC_SLEEP:-0}"
    gone=$(find "$3" -type l ! -exec test -e {} \; -print | head -1)
    if [ -n "$gone" ]; then
        echo "warning: Skipping file $gone. File does not exist." >&2
        exit 2
    fi
fi
exit 0
SHIM
    chmod +x "$SHIM_DIR/aws"
    # Fake sed: when LOCK_PROBE names a lock file, records whether another
    # process could take it at the moment prune.sh's deletion pipeline runs.
    real_sed=$(command -v sed)
    cat > "$SHIM_DIR/sed" <<SHIM
#!/usr/bin/env bash
if [ -n "\${LOCK_PROBE:-}" ]; then
    if flock -n "\$LOCK_PROBE" true; then echo free; else echo held; fi >> "\$COLLECTOR_BASE/lock-probe.log"
fi
exec "$real_sed" "\$@"
SHIM
    chmod +x "$SHIM_DIR/sed"

    # A sync in flight when prune.sh starts: prune.sh must not delete the old
    # tarball until the sync is done, so the sync passes and refreshes the
    # marker, and the tarball is pruned afterwards.
    printf 'old' > "$rt/20200101.tar.gz"
    touch -t "$old_ts" "$rt/20200101.tar.gz"
    : > "$COLLECTOR_BASE/.sync-r2.last-ok"
    marker_before=$(cat "$COLLECTOR_BASE/.sync-r2.last-ok")
    rm -f "$COLLECTOR_BASE/sync-started"
    AWS_SYNC_SLEEP=1 ../bin/sync-r2.sh > "$TEST_BASE/sync.log" 2>&1 &
    sync_pid=$!
    for _ in $(seq 1 100); do
        [ -f "$COLLECTOR_BASE/sync-started" ] && break
        sleep 0.05
    done
    [ -f "$COLLECTOR_BASE/sync-started" ] || fail "sync-r2.sh never reached its first sync (test setup issue)"
    prune_rc=0
    PRUNE_SYNC_WAIT_SECONDS=30 RETENTION_DAYS=90 STATIC_RETENTION_DAYS=365 \
        ../bin/prune.sh > "$TEST_BASE/prune.log" 2>&1 || prune_rc=$?
    sync_rc=0; wait "$sync_pid" || sync_rc=$?
    [ "$sync_rc" -eq 0 ] \
        || fail "prune.sh deleted under an in-flight sync-r2.sh, which failed with rc=$sync_rc: $(cat "$TEST_BASE/sync.log")"
    [ "$(cat "$COLLECTOR_BASE/.sync-r2.last-ok")" != "$marker_before" ] \
        || fail "the in-flight sync-r2.sh did not refresh its marker"
    [ "$prune_rc" -eq 0 ] || fail "prune.sh should succeed once the sync is done, got rc=$prune_rc: $(cat "$TEST_BASE/prune.log")"
    [ -f "$rt/20200101.tar.gz" ] && fail "the old tarball survived prune.sh once the sync was done"
    pass "prune.sh waits for an in-flight sync-r2.sh, then prunes"

    # The lock is held through the deletion, not just waited on, so a sync
    # starting mid-deletion cannot pick up a file that is about to go.
    printf 'old' > "$rt/20200101.tar.gz"
    touch -t "$old_ts" "$rt/20200101.tar.gz"
    rm -f "$COLLECTOR_BASE/lock-probe.log"
    LOCK_PROBE="$COLLECTOR_BASE/sync-r2.lock" RETENTION_DAYS=90 STATIC_RETENTION_DAYS=365 \
        ../bin/prune.sh > /dev/null
    [ -s "$COLLECTOR_BASE/lock-probe.log" ] || fail "the lock probe never ran (test setup issue)"
    grep -q free "$COLLECTOR_BASE/lock-probe.log" \
        && fail "sync-r2.sh's lock was free while prune.sh was deleting: $(cat "$COLLECTOR_BASE/lock-probe.log")"
    pass "prune.sh holds sync-r2.sh's lock while it deletes"

    # A sync still running when the wait runs out: prune.sh refuses, deletes
    # nothing, and says why. A non-default SYNC_R2_LOCK proves it waits on
    # the same lock file sync-r2.sh uses.
    printf 'old' > "$rt/20200101.tar.gz"
    touch -t "$old_ts" "$rt/20200101.tar.gz"
    export SYNC_R2_LOCK="$TEST_BASE/custom-sync.lock"
    hold_lock "$SYNC_R2_LOCK" 4
    prune_rc=0
    PRUNE_SYNC_WAIT_SECONDS=1 RETENTION_DAYS=90 STATIC_RETENTION_DAYS=365 \
        ../bin/prune.sh > "$TEST_BASE/prune.log" 2>&1 || prune_rc=$?
    wait "$holder_pid"
    unset SYNC_R2_LOCK
    [ "$prune_rc" -eq 65 ] || fail "a sync still running past the wait should exit 65, got $prune_rc: $(cat "$TEST_BASE/prune.log")"
    grep -q "sync-r2.sh still running" "$TEST_BASE/prune.log" \
        || fail "timeout reason absent: $(cat "$TEST_BASE/prune.log")"
    [ -f "$rt/20200101.tar.gz" ] || fail "prune.sh deleted while sync-r2.sh still held its lock"
    pass "a sync-r2.sh still running past the wait makes prune.sh refuse without deleting"

    # A lock file that cannot be opened is refused the same way.
    prune_rc=0
    SYNC_R2_LOCK="$TEST_BASE/no-such-dir/sync.lock" RETENTION_DAYS=90 STATIC_RETENTION_DAYS=365 \
        ../bin/prune.sh > "$TEST_BASE/prune.log" 2>&1 || prune_rc=$?
    [ "$prune_rc" -eq 65 ] || fail "an unusable sync-r2.sh lock should exit 65, got $prune_rc: $(cat "$TEST_BASE/prune.log")"
    [ -f "$rt/20200101.tar.gz" ] || fail "prune.sh deleted without sync-r2.sh's lock"
    pass "an unusable sync-r2.sh lock makes prune.sh refuse without deleting"
else
    echo "SKIP: flock not installed on this platform, sync-r2 lock behavior not exercised"
fi
