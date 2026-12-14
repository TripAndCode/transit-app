#!/usr/bin/env bash
# spool-cleanup.sh: reclaims local RT/static archives the moment R2 actually
# confirms (by listing + byte-size match) they were uploaded, leaves
# failed/partial uploads and the static latest.zip target in place, and
# reports a failure (never a further deletion) when what remains exceeds the
# explicit disk budget.
set -euo pipefail
cd "$(dirname "$0")"
source ./helpers.sh
setup_base
trap teardown_base EXIT

export OBJECT_STORE_ENDPOINT="https://example.r2.cloudflarestorage.com"
export OBJECT_STORE_BUCKET="test-bucket"
export OBJECT_STORE_ACCESS_KEY_ID="AKIDTEST"
export OBJECT_STORE_SECRET_ACCESS_KEY="secrettest"
export SPOOL_DISK_BUDGET_BYTES=1000000

# LS_<sanitized-prefix> env vars feed canned `aws s3 ls --recursive` output,
# matching test_verify_r2.sh's/test_prune_r2.sh's shim convention. When
# LOCK_PROBE names a lock file, each call also records whether another
# process could take that lock at that moment.
export AWS_LOG="$TEST_BASE/aws.log"
cat > "$SHIM_DIR/aws" <<'SHIM'
#!/usr/bin/env bash
echo "$@" >> "$AWS_LOG"
if [ -n "${LOCK_PROBE:-}" ]; then
    if flock -n "$LOCK_PROBE" true; then echo free; else echo held; fi >> "$COLLECTOR_BASE/lock-probe.log"
fi
if [ "$1" = s3 ] && [ "$2" = ls ]; then
    url="$3"
    prefix="${url#s3://*/}"
    var="LS_$(printf '%s' "$prefix" | tr -c 'A-Za-z0-9' '_')"
    printf '%s' "${!var:-}"
    exit 0
fi
exit 0
SHIM
chmod +x "$SHIM_DIR/aws"

now_ts() { date -u +%Y-%m-%d\ %H:%M:%S; }

run_cleanup() {
    : > "$AWS_LOG"
    set +e
    ../bin/spool-cleanup.sh > "$TEST_BASE/out.log" 2>&1
    rc=$?
    set -e
}

# --- required env ------------------------------------------------------
if OBJECT_STORE_ENDPOINT= OBJECT_STORE_BUCKET= OBJECT_STORE_ACCESS_KEY_ID= \
    OBJECT_STORE_SECRET_ACCESS_KEY= ../bin/spool-cleanup.sh 2>/dev/null; then
    fail "spool-cleanup.sh should fail when OBJECT_STORE_* is unset"
fi
pass "missing OBJECT_STORE_* fails closed"

if SPOOL_DISK_BUDGET_BYTES= ../bin/spool-cleanup.sh 2>/dev/null; then
    fail "spool-cleanup.sh should fail when SPOOL_DISK_BUDGET_BYTES is unset"
fi
pass "missing SPOOL_DISK_BUDGET_BYTES fails closed"

if SPOOL_DISK_BUDGET_BYTES=notanumber ../bin/spool-cleanup.sh 2>/dev/null; then
    fail "spool-cleanup.sh should reject a non-numeric SPOOL_DISK_BUDGET_BYTES"
fi
pass "non-numeric SPOOL_DISK_BUDGET_BYTES is rejected"

if SPOOL_DISK_BUDGET_BYTES=0 ../bin/spool-cleanup.sh 2>/dev/null; then
    fail "spool-cleanup.sh should reject a zero SPOOL_DISK_BUDGET_BYTES"
fi
pass "zero SPOOL_DISK_BUDGET_BYTES is rejected"

# --- fixtures ------------------------------------------------------------
# Discovery is driven entirely by what exists under data/*/rt and
# data/*/static (matching sync-r2.sh/prune.sh), not by any agencies roster --
# agency 99 below deliberately has no roster entry anywhere, to prove a
# decommissioned/orphaned agency directory still gets its bytes counted and
# reclaimed rather than silently skipped.
rt1="$COLLECTOR_BASE/data/1/rt"; rt8="$COLLECTOR_BASE/data/8/rt"
sdir8="$COLLECTOR_BASE/data/8/static"
rt99="$COLLECTOR_BASE/data/99/rt"
mkdir -p "$rt1" "$rt8" "$sdir8" "$rt99"

# a1: one RT tarball already fully mirrored (verified -> should be removed).
printf 'RTDATA-1-UPLOADED' > "$rt1/20260901.tar.gz"
size_a1_uploaded=$(wc -c < "$rt1/20260901.tar.gz" | tr -d ' ')

# a1: one RT tarball never mirrored (missing from R2 -> must survive).
printf 'RTDATA-1-PENDING' > "$rt1/20260902.tar.gz"

# a8: one RT tarball mirrored but truncated in R2 (size mismatch -> survives).
printf 'RTDATA-8-CORRUPT' > "$rt8/20260901.tar.gz"

# a8: static — a non-latest zip already mirrored (should be removed), and the
# current latest.zip target, which must survive even though R2 also has a
# byte-identical copy of it (never delete the live pointer).
printf 'STATICZIP-OLD' > "$sdir8/gtfs_static_20260801.zip"
size_static_old=$(wc -c < "$sdir8/gtfs_static_20260801.zip" | tr -d ' ')
printf 'STATICZIP-CURRENT' > "$sdir8/gtfs_static_20260901.zip"
size_static_current=$(wc -c < "$sdir8/gtfs_static_20260901.zip" | tr -d ' ')
ln -sfn gtfs_static_20260901.zip "$sdir8/latest.zip"

# a99: an orphaned agency directory (no roster entry anywhere) with one RT
# tarball already fully mirrored -> discovery must still find and reclaim it.
printf 'RTDATA-99-UPLOADED' > "$rt99/20260901.tar.gz"
size_a99_uploaded=$(wc -c < "$rt99/20260901.tar.gz" | tr -d ' ')

fresh=$(now_ts)
export LS_rt_1_="$fresh $size_a1_uploaded rt/1/20260901.tar.gz"$'\n'
export LS_rt_8_="$fresh 3 rt/8/20260901.tar.gz"$'\n'
export LS_rt_99_="$fresh $size_a99_uploaded rt/99/20260901.tar.gz"$'\n'
export LS_static_8_="$fresh $size_static_old static/8/gtfs_static_20260801.zip
$fresh $size_static_current static/8/gtfs_static_20260901.zip
"

run_cleanup
[ "$rc" -eq 0 ] || fail "spool-cleanup should exit 0 under budget: $(cat "$TEST_BASE/out.log")"

[ -f "$rt1/20260901.tar.gz" ] && fail "a1: verified-uploaded RT tarball survived cleanup"
[ -f "$rt1/20260902.tar.gz" ] || fail "a1: never-uploaded RT tarball was deleted"
[ -f "$rt8/20260901.tar.gz" ] || fail "a8: size-mismatched RT tarball was deleted"
[ -f "$sdir8/gtfs_static_20260801.zip" ] && fail "a8: verified-uploaded old static zip survived cleanup"
[ -f "$sdir8/gtfs_static_20260901.zip" ] || fail "a8: current latest.zip target was deleted"
grep -q "kept — R2 object size" "$TEST_BASE/out.log" || fail "size-mismatch reason missing from output"
grep -q "kept — not yet found in R2" "$TEST_BASE/out.log" || fail "not-yet-uploaded reason missing from output"
pass "removes only R2-verified archives, keeps pending/corrupt uploads and the live static target"

[ -f "$rt99/20260901.tar.gz" ] && fail "a99: orphaned (roster-less) agency's verified-uploaded RT tarball survived cleanup"
pass "an agency directory absent from any roster is still discovered and reclaimed"

# --- idempotency ---------------------------------------------------------
run_cleanup
[ "$rc" -eq 0 ] || fail "a second run should still exit 0: $(cat "$TEST_BASE/out.log")"
[ -f "$rt1/20260902.tar.gz" ] || fail "second run should not touch the still-pending tarball"
pass "a second run is idempotent (nothing left to reclaim errors, nothing extra removed)"

# --- disk budget -----------------------------------------------------------
# Force the remaining (never-uploaded / mismatched) local bytes over a tiny
# budget: cleanup must report failure but must NOT delete anything further.
run_budget() {
    : > "$AWS_LOG"
    set +e
    SPOOL_DISK_BUDGET_BYTES=1 ../bin/spool-cleanup.sh > "$TEST_BASE/out.log" 2>&1
    rc=$?
    set -e
}
run_budget
[ "$rc" -eq 1 ] || fail "exceeding the disk budget should exit 1, got $rc: $(cat "$TEST_BASE/out.log")"
grep -q "PROBLEM local spool is" "$TEST_BASE/out.log" || fail "budget-exceeded reason missing from output"
[ -f "$rt1/20260902.tar.gz" ] || fail "budget overage must not cause deletion of an unverified file"
[ -f "$rt8/20260901.tar.gz" ] || fail "budget overage must not cause deletion of a mismatched file"
pass "exceeding the disk budget fails loudly without deleting unverified archives"

# --- VehiclePositions archives ----------------------------------------------
# A vp/ day is reclaimed only once vp/<id>/ in R2 holds it. Its RT tarball for
# the same day has the same basename, so an rt/<id>/ object must never count
# as its upload.
VP_BASE=$(mktemp -d)
vp8="$VP_BASE/data/8/vp"; rt8b="$VP_BASE/data/8/rt"
mkdir -p "$vp8" "$rt8b"
printf 'VPDATA-A' > "$vp8/20260901.tar.gz"
printf 'VPDATA-B' > "$vp8/20260902.tar.gz"
printf 'RTDATA-B' > "$rt8b/20260902.tar.gz"
vp_size=$(wc -c < "$vp8/20260901.tar.gz" | tr -d ' ')
export LS_vp_8_="$fresh $vp_size vp/8/20260901.tar.gz"$'\n'
export LS_rt_8_="$fresh $vp_size rt/8/20260902.tar.gz"$'\n'
: > "$AWS_LOG"
set +e
COLLECTOR_BASE="$VP_BASE" ../bin/spool-cleanup.sh > "$TEST_BASE/out.log" 2>&1
rc=$?
set -e
[ "$rc" -eq 0 ] || fail "spool-cleanup with a vp/ dir should exit 0: $(cat "$TEST_BASE/out.log")"
grep -q "s3://test-bucket/vp/8/" "$AWS_LOG" || fail "vp/8/ was never listed: $(cat "$AWS_LOG")"
[ -f "$vp8/20260901.tar.gz" ] && fail "a VP day R2 holds under vp/8/ survived cleanup"
[ -f "$vp8/20260902.tar.gz" ] || fail "a VP day was deleted on the strength of its RT namesake in rt/8/"
[ -f "$rt8b/20260902.tar.gz" ] && fail "the RT day R2 holds under rt/8/ survived cleanup"
pass "VP days are reclaimed against vp/<id>/, never against rt/<id>/"

# What stays local under vp/ counts toward the disk budget.
set +e
COLLECTOR_BASE="$VP_BASE" SPOOL_DISK_BUDGET_BYTES=1 ../bin/spool-cleanup.sh > "$TEST_BASE/out.log" 2>&1
rc=$?
set -e
[ "$rc" -eq 1 ] || fail "a pending VP day over the budget should exit 1, got $rc: $(cat "$TEST_BASE/out.log")"
[ -f "$vp8/20260902.tar.gz" ] || fail "budget overage deleted an unverified VP day"
rm -rf "$VP_BASE"
pass "pending VP days count toward the spool budget"

# A non-numeric wait for sync-r2.sh's lock is rejected before anything else.
rc=0; SPOOL_CLEANUP_SYNC_WAIT_SECONDS=soon ../bin/spool-cleanup.sh > /dev/null 2>&1 || rc=$?
[ "$rc" -eq 64 ] || fail "a non-numeric SPOOL_CLEANUP_SYNC_WAIT_SECONDS should exit 64, got $rc"
pass "a non-numeric SPOOL_CLEANUP_SYNC_WAIT_SECONDS is rejected"

# sync-r2.sh hands the AWS CLI links to the archives it mirrors, so an
# archive removed while it runs fails that agency's sync and withholds the
# marker. spool-cleanup.sh therefore waits for sync-r2.sh's lock and holds it
# while it lists and deletes. Where `flock` is absent (e.g. macOS) the script
# runs unlocked and the tests above cover that path; this block skips cleanly.
if command -v flock >/dev/null 2>&1; then
    printf 'RTDATA-1-LATE' > "$rt1/20260910.tar.gz"
    size_late=$(wc -c < "$rt1/20260910.tar.gz" | tr -d ' ')
    export LS_rt_1_="$fresh $size_late rt/1/20260910.tar.gz"$'\n'

    # A sync in flight: nothing is listed or removed until it releases the
    # lock, and the archive it confirmed is reclaimed afterwards.
    hold_lock "$COLLECTOR_BASE/sync-r2.lock" 2
    : > "$AWS_LOG"
    SPOOL_CLEANUP_SYNC_WAIT_SECONDS=30 ../bin/spool-cleanup.sh > "$TEST_BASE/out.log" 2>&1 &
    cleanup_pid=$!
    sleep 0.5
    [ -f "$rt1/20260910.tar.gz" ] || fail "spool-cleanup.sh removed an archive while sync-r2.sh held its lock"
    [ -s "$AWS_LOG" ] && fail "spool-cleanup.sh listed R2 while sync-r2.sh held its lock"
    wait "$holder_pid"
    rc=0; wait "$cleanup_pid" || rc=$?
    [ "$rc" -eq 0 ] || fail "spool-cleanup.sh should succeed once the sync is done, got rc=$rc: $(cat "$TEST_BASE/out.log")"
    [ -f "$rt1/20260910.tar.gz" ] && fail "the R2-confirmed archive survived once the sync was done"
    pass "spool-cleanup.sh waits for an in-flight sync-r2.sh, then reclaims"

    # The lock is held through the listing and deletion, not just waited on,
    # so a sync starting mid-run cannot pick up a file that is about to go.
    rm -f "$COLLECTOR_BASE/lock-probe.log"
    LOCK_PROBE="$COLLECTOR_BASE/sync-r2.lock" run_cleanup
    [ "$rc" -eq 0 ] || fail "spool-cleanup.sh should exit 0 here, got rc=$rc: $(cat "$TEST_BASE/out.log")"
    [ -s "$COLLECTOR_BASE/lock-probe.log" ] || fail "the lock probe never ran (test setup issue)"
    grep -q free "$COLLECTOR_BASE/lock-probe.log" \
        && fail "sync-r2.sh's lock was free while spool-cleanup.sh ran: $(cat "$COLLECTOR_BASE/lock-probe.log")"
    pass "spool-cleanup.sh holds sync-r2.sh's lock while it lists and deletes"

    # A sync still running when the wait runs out is a problem: nothing is
    # listed or removed. A non-default SYNC_R2_LOCK proves the script waits
    # on the same lock file sync-r2.sh uses.
    printf 'RTDATA-1-LATE' > "$rt1/20260910.tar.gz"
    export SYNC_R2_LOCK="$TEST_BASE/custom-sync.lock"
    hold_lock "$SYNC_R2_LOCK" 4
    SPOOL_CLEANUP_SYNC_WAIT_SECONDS=1 run_cleanup
    wait "$holder_pid"
    unset SYNC_R2_LOCK
    [ "$rc" -eq 1 ] || fail "a sync still running past the wait should exit 1, got $rc: $(cat "$TEST_BASE/out.log")"
    grep -q "PROBLEM sync-r2.sh still running" "$TEST_BASE/out.log" \
        || fail "timeout reason absent: $(cat "$TEST_BASE/out.log")"
    [ -s "$AWS_LOG" ] && fail "R2 was listed while sync-r2.sh still held its lock"
    [ -f "$rt1/20260910.tar.gz" ] || fail "spool-cleanup.sh removed an archive while sync-r2.sh still held its lock"
    pass "a sync-r2.sh still running past the wait fails spool-cleanup.sh without listing or removing"

    # A lock file that cannot be opened fails the run the same way.
    SYNC_R2_LOCK="$TEST_BASE/no-such-dir/sync.lock" run_cleanup
    [ "$rc" -eq 1 ] || fail "an unusable sync-r2.sh lock should exit 1, got $rc: $(cat "$TEST_BASE/out.log")"
    [ -s "$AWS_LOG" ] && fail "R2 was listed without sync-r2.sh's lock"
    [ -f "$rt1/20260910.tar.gz" ] || fail "spool-cleanup.sh removed an archive without sync-r2.sh's lock"
    pass "an unusable sync-r2.sh lock fails spool-cleanup.sh without listing or removing"
else
    echo "SKIP: flock not installed on this platform, sync-r2 lock behavior not exercised"
fi
