#!/usr/bin/env bash
# Shared test helpers: temp COLLECTOR_BASE + a PATH-shimmed fake curl.
set -euo pipefail

setup_base() {
    TEST_BASE=$(mktemp -d)
    export COLLECTOR_BASE="$TEST_BASE"
    mkdir -p "$TEST_BASE/etc" "$TEST_BASE/bin"
    SHIM_DIR=$(mktemp -d)
    export PATH="$SHIM_DIR:$PATH"
    export CURL_LOG="$TEST_BASE/curl.log"
    # Fake curl: records args; honors `--output FILE` by writing canned bytes.
    # CURL_FAIL=1 simulates network failure (exit 22 like curl -f).
    cat > "$SHIM_DIR/curl" <<'SHIM'
#!/usr/bin/env bash
echo "$@" >> "$CURL_LOG"
[ "${CURL_FAIL:-0}" = "1" ] && exit 22
out=""
prev=""
for a in "$@"; do
    [ "$prev" = "--output" ] && out="$a"
    prev="$a"
done
if [ -n "$out" ]; then
    printf 'PBDATA-%s' "${CURL_BODY:-default}" > "$out"
fi
# CURL_SLEEP: stay alive after writing --output file, leaving a mid-write .part.
[ -n "${CURL_SLEEP:-}" ] && sleep "$CURL_SLEEP"
exit 0
SHIM
    chmod +x "$SHIM_DIR/curl"
}

# hold_lock <lock-file> <seconds>
# Stands in for an in-flight sync-r2.sh: a background process holds
# <lock-file> for <seconds>. Sets holder_pid and returns once the lock is held.
hold_lock() {
    local lock="$1" seconds="$2"
    rm -f "$TEST_BASE/lock-held"
    (
        exec 9>"$lock"
        flock 9
        touch "$TEST_BASE/lock-held"
        sleep "$seconds"
    ) &
    holder_pid=$!
    for _ in $(seq 1 100); do
        [ -f "$TEST_BASE/lock-held" ] && return 0
        sleep 0.05
    done
    fail "background lock holder never acquired $lock (test setup issue)"
}

teardown_base() {
    rm -rf "$TEST_BASE" "$SHIM_DIR"
}

fail() { echo "FAIL: $*" >&2; exit 1; }
pass() { echo "PASS: $*"; }
