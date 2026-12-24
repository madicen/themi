#!/usr/bin/env bash
# Run a command with a memory limit, one at a time on this computer:
#   tools/limited_run.sh 6G python -m pytest ...
#
# For a computer a full test run could fill (2026-12-23: one took the desktop down with it).
# Used only where ~/.config/themi/make.mk asks for it (docs/DEVELOPMENT.md); CI and other
# computers run the tests without it. The command and everything it starts share the limit,
# and over it all of them are stopped, nothing else.
set -uo pipefail

[ $# -ge 2 ] || { echo "usage: tools/limited_run.sh 6G command..." >&2; exit 2; }
limit="$1"
shift

# The command keeps the lock open too, so it's free only once the command has really ended.
exec 9>"${THEMI_TEST_LOCK:-${XDG_RUNTIME_DIR:-/tmp}/themi-tests.lock}"
if ! flock -n 9; then
    echo "Another test run is going on this computer: waiting for it to finish." >&2
    flock 9
fi

systemd-run --user --scope --quiet --collect \
    -p MemoryMax="$limit" -p MemorySwapMax=512M -p OOMPolicy=kill -- "$@"
status=$?
if [ "$status" -eq 137 ]; then
    echo "The run was killed, most likely for using more than its $limit of memory" \
        "(tools/limited_run.sh). Try fewer workers: make ... TEST_WORKERS=2" >&2
fi
exit "$status"
