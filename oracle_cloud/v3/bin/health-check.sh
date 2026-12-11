#!/usr/bin/env bash
# Collector health check — pages on what is actually on disk, and sends the
# periodic all-clear.
#
# cron-wrap.sh pages only when a cron job exits nonzero, so a job that exits 0
# while collecting nothing, or a stalled RT poller, goes unnoticed there. This
# script instead re-derives, from what is actually on disk right now, whether
# each configured agency is still producing data and whether R2 still holds a
# confirmed-fresh mirror of it, and pings the alert endpoint with the specific
# reasons when it does not. Running it on a short cron interval also means the
# check itself going silent (VM down, cron broken) trips the endpoint's own
# period/grace alarm — a failure mode no in-script check can ever catch.
#
# Per configured agency in etc/agencies.tsv:
#   * RT still flowing   — the newest TripUpdate_*.pb sample is younger than
#                          interval * RT_STALE_FACTOR. Covers a poller that
#                          died, a unit that was never enabled for an agency
#                          that IS configured, and a feed_url that started
#                          refusing us: all three simply stop producing files.
#   * RT not empty       — that sample is at least MIN_RT_BYTES.
#   * static still fetched — static-fetch.sh's per-agency .static-last-ok
#                          marker is younger than STATIC_MAX_STALE_DAYS. The
#                          marker exists because latest.zip is rewritten only
#                          when upstream *content* changes, so its own mtime
#                          cannot distinguish "upstream is stable" (fine) from
#                          "we stopped fetching" (not fine).
#   * static not empty   — the latest.zip target is at least MIN_STATIC_BYTES;
#                          an upstream error page served as 200 is tiny, and
#                          curl -f cannot see that it is not a GTFS zip.
# Per VehiclePositions feed in etc/vehicle_positions.tsv (no such file, no
# check): the same two RT checks on its VehiclePosition_*.pb samples, against
# interval * VP_STALE_FACTOR, so a VP poller that dies does not silently leave
# a gap in its archive. A row is removed when its collection stops, and with
# it the check.
# Once globally:
#   * R2 mirror fresh    — sync-r2.sh's .sync-r2.last-ok marker exists and is
#                          younger than SYNC_R2_MAX_STALE_DAYS. Deliberately
#                          the same variable prune.sh gates its refusal on, so
#                          "nobody was told" and "pruning has stopped" can
#                          never drift apart into two different thresholds.
#
# Exit: 0 healthy, 1 at least one problem (alerted), 64 misconfigured.
set -uo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "$0")" && pwd)
# shellcheck source=alert-lib.sh
. "$SCRIPT_DIR/alert-lib.sh"
# shellcheck source=agencies-lib.sh
. "$SCRIPT_DIR/agencies-lib.sh"

BASE_DIR="${COLLECTOR_BASE:-/home/opc/collector}"
TSV="${AGENCIES_TSV:-$BASE_DIR/etc/agencies.tsv}"
VP_TSV="${VEHICLE_POSITIONS_TSV:-$BASE_DIR/etc/vehicle_positions.tsv}"
OK_MARKER="${SYNC_R2_OK_MARKER:-$BASE_DIR/.sync-r2.last-ok}"
SYNC_R2_MAX_STALE_DAYS="${SYNC_R2_MAX_STALE_DAYS-3}"
STATIC_MAX_STALE_DAYS="${STATIC_MAX_STALE_DAYS-3}"
# 20 intervals: long enough that a handful of consecutive failed fetches (the
# poller retries 4 times with backoff before giving up on one tick) is not an
# alert, short enough that a dead poller is caught inside half an hour even at
# the slowest configured 60s interval.
RT_STALE_FACTOR="${RT_STALE_FACTOR-20}"
# VehiclePositions poll at a third of the TripUpdate interval, so RT's 20
# intervals would page a 20s VP feed after under 7 minutes, where one failed
# fetch round (four attempts plus backoff) alone spans about a minute. 60
# intervals give a 20s VP feed the same 20-minute grace as a 60s RT feed.
VP_STALE_FACTOR="${VP_STALE_FACTOR-60}"
# A GTFS-RT FeedMessage with nothing but a header is still tens of bytes, so
# only a truly zero-byte sample is unambiguously broken. Overnight feeds do
# legitimately shrink to header-only, which is why a larger floor is opt-in
# rather than the default.
MIN_RT_BYTES="${MIN_RT_BYTES-1}"
MIN_STATIC_BYTES="${MIN_STATIC_BYTES-1024}"

for var in SYNC_R2_MAX_STALE_DAYS STATIC_MAX_STALE_DAYS RT_STALE_FACTOR \
    VP_STALE_FACTOR MIN_RT_BYTES MIN_STATIC_BYTES; do
    value="${!var}"
    case "$value" in
        ''|*[!0-9]*)
            echo "health-check: $var must be a non-negative integer, got '$value'" >&2
            exit 64
            ;;
    esac
done

problems=""
problem_count=0
problem() {
    problems="${problems}- $1"$'\n'
    problem_count=$((problem_count + 1))
    echo "health-check: PROBLEM $1" >&2
}

# mtime in epoch seconds. GNU date handles `-r FILE`; BSD/macOS `date -r` means
# something else entirely there, so fall back to its `stat -f %m`.
file_epoch() { date -r "$1" +%s 2>/dev/null || stat -f %m "$1" 2>/dev/null; }

# Age of a file in seconds, or "" when its mtime cannot be read at all.
file_age() {
    local ts
    ts=$(file_epoch "$1")
    case "$ts" in
        ''|*[!0-9]*) return 0 ;;
    esac
    echo $(( NOW - ts ))
}

file_size() { wc -c < "$1" 2>/dev/null | tr -d ' '; }

NOW=$(date -u +%s)
HOST=$(hostname 2>/dev/null || echo unknown-host)

if [ ! -f "$TSV" ]; then
    # Not a "problem" in the per-agency sense: with no roster there is nothing
    # to check at all, and reporting "0 agencies, all healthy" would be a lie
    # of exactly the kind this script exists to prevent.
    echo "health-check: agencies roster $TSV is missing" >&2
    alert_report fail "collector health check cannot run on $HOST: agencies roster $TSV is missing"
    exit 64
fi

# check_samples <kind> <label> <roster> <sample-prefix> <stale-factor> <id> <name> <interval>
# Reports a problem if data/<id>/<kind>/ is missing or holds no
# <sample-prefix>_*.pb, or if the newest one is older than
# interval * stale-factor seconds or smaller than MIN_RT_BYTES.
check_samples() {
    local kind="$1" label="$2" roster="$3" sample="$4" factor="$5" id="$6" name="$7" interval="$8"
    local sample_dir newest age max size
    sample_dir="$BASE_DIR/data/$id/$kind"
    newest=$(ls -1d "$sample_dir"/[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]/"$sample"_*.pb \
        2>/dev/null | sort | tail -1)
    if [ ! -d "$sample_dir" ]; then
        problem "a$id ($name): configured in $roster but has no $label directory ($sample_dir) — its poller has never run"
        return
    fi
    if [ -z "$newest" ]; then
        problem "a$id ($name): no $label samples on disk under $sample_dir — its poller has stopped writing"
        return
    fi
    # Day dirs are YYYYMMDD and samples <prefix>_HHMMSS.pb, both UTC and both
    # fixed-width, so the lexicographically last path is the newest.
    case "$interval" in
        ''|*[!0-9]*|0)
            problem "a$id ($name): invalid poll interval '$interval' in $roster — $label freshness cannot be checked"
            ;;
        *)
            age=$(file_age "$newest")
            max=$(( interval * factor ))
            if [ -z "$age" ]; then
                problem "a$id ($name): could not read the mtime of $newest"
            elif [ "$age" -gt "$max" ]; then
                problem "a$id ($name): newest $label sample is ${age}s old (limit ${max}s = ${interval}s interval x $factor)"
            fi
            ;;
    esac
    size=$(file_size "$newest")
    if [ -z "$size" ]; then
        problem "a$id ($name): could not read the size of $newest"
    elif [ "$size" -lt "$MIN_RT_BYTES" ]; then
        problem "a$id ($name): newest $label sample $(basename "$newest") is ${size} bytes (minimum $MIN_RT_BYTES) — the feed is answering with nothing"
    fi
}

agencies=0
# `|| [ -n "$row" ]` processes a final row lacking a trailing newline, matching
# static-fetch.sh's reader.
while IFS= read -r row || [ -n "${row:-}" ]; do
    agency_row_is_data "$row" || continue
    split_agency_row "$row"
    agencies=$((agencies + 1))
    id="$agency_id"
    name="$agency_name"
    interval="$agency_interval"
    static="$agency_static_url"

    check_samples rt RT agencies.tsv TripUpdate "$RT_STALE_FACTOR" "$id" "$name" "$interval"

    # An empty static_url is a real configuration (agency 1's static GTFS is
    # collected off-VM, see docs/ops-monitoring-deploy.md, "Aomori static"),
    # not a missing one: checking it here would alert forever on something
    # this VM is not supposed to be doing.
    [ -n "${static:-}" ] || continue

    sdir="$BASE_DIR/data/$id/static"
    static_marker="$sdir/.static-last-ok"
    if [ ! -f "$static_marker" ]; then
        problem "a$id ($name): static GTFS fetch has never succeeded (no $static_marker)"
    else
        static_age=$(file_age "$static_marker")
        static_max=$(( STATIC_MAX_STALE_DAYS * 86400 ))
        if [ -z "$static_age" ]; then
            problem "a$id ($name): could not read the mtime of $static_marker"
        elif [ "$static_age" -gt "$static_max" ]; then
            problem "a$id ($name): last successful static GTFS fetch was $(( static_age / 86400 ))d ago (limit ${STATIC_MAX_STALE_DAYS}d) — static-fetch.sh is failing against $static"
        fi
    fi

    # -e follows the symlink, so a dangling latest.zip reads as missing here,
    # which is exactly the right verdict: prune or a stray rm took the target.
    if [ ! -e "$sdir/latest.zip" ]; then
        problem "a$id ($name): no current static GTFS ($sdir/latest.zip is missing or dangling)"
    else
        static_size=$(file_size "$sdir/latest.zip")
        if [ -z "$static_size" ]; then
            problem "a$id ($name): could not read the size of $sdir/latest.zip"
        elif [ "$static_size" -lt "$MIN_STATIC_BYTES" ]; then
            problem "a$id ($name): current static GTFS is only ${static_size} bytes (minimum $MIN_STATIC_BYTES) — upstream probably served an error page"
        fi
    fi
done < "$TSV"

if [ "$agencies" -eq 0 ]; then
    problem "no agencies are configured in $TSV — the collector is running but collecting nothing"
fi

vp_feeds=0
if [ -f "$VP_TSV" ]; then
    while IFS= read -r row || [ -n "${row:-}" ]; do
        agency_row_is_data "$row" || continue
        split_vp_row "$row"
        vp_feeds=$((vp_feeds + 1))
        check_samples vp VP vehicle_positions.tsv VehiclePosition "$VP_STALE_FACTOR" \
            "$vp_id" "$vp_name" "$vp_interval"
    done < "$VP_TSV"
fi

if [ ! -f "$OK_MARKER" ]; then
    problem "R2 sync has never completed a fully-successful run (no $OK_MARKER) — prune.sh is refusing to run and local disk will keep growing"
else
    marker_age=$(file_age "$OK_MARKER")
    marker_max=$(( SYNC_R2_MAX_STALE_DAYS * 86400 ))
    if [ -z "$marker_age" ]; then
        problem "could not read the mtime of $OK_MARKER"
    elif [ "$marker_age" -gt "$marker_max" ]; then
        problem "R2 sync last fully succeeded $(( marker_age / 86400 ))d ago (limit ${SYNC_R2_MAX_STALE_DAYS}d) — nothing collected since then is confirmed mirrored, and prune.sh has stopped running"
    fi
fi

if [ "$problem_count" -gt 0 ]; then
    alert_report fail "$(printf 'collector health: %s problem(s) on %s\n\n%s' \
        "$problem_count" "$HOST" "$problems")"
    exit 1
fi

vp_note=""
[ "$vp_feeds" -eq 0 ] || vp_note=" + $vp_feeds VehiclePositions feed(s)"
echo "health-check: OK — $agencies agencies$vp_note, RT + static + R2 sync all fresh"
if ! alert_report ok "collector health OK on $HOST: $agencies agencies$vp_note, RT + static + R2 sync all fresh"; then
    # The collector is fine but the all-clear did not land. Exiting nonzero
    # keeps that visible in cron.log; the endpoint's own period/grace alarm is
    # what actually catches a run of these.
    exit 1
fi
