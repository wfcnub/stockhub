#!/usr/bin/env bash
# Run ONE ad-hoc heavy command under the shared heavy-job.lock (#226, #361).
#
#   deploy/heavy-job.sh <command> [args...]
#
# Use this instead of a hand-written `flock ... 9>lock` wrapper (walkforward runs, one-off
# `python -m app.signals ...`, memory samplers). `flock -o` closes the lock descriptor before the
# command starts, so the lock is held by this process only: a background child (a sampler,
# `nohup ...&`) can never inherit it and keep /var/lib/stockhub/heavy-job.lock after the job ends.
#
# Environment: STOCKHUB_LOCK_FILE (default /var/lib/stockhub/heavy-job.lock),
# STOCKHUB_LOCK_TIMEOUT seconds to wait for the lock (default 1200, > stockhub-deploy.service's
# 15min TimeoutStartSec so a waiting job outlasts any deploy). Exit 1 on timeout.
set -euo pipefail

if [[ $# -eq 0 ]]; then
  echo "usage: heavy-job.sh <command> [args...]" >&2
  exit 2
fi

LOCK_FILE="${STOCKHUB_LOCK_FILE:-/var/lib/stockhub/heavy-job.lock}"
LOCK_TIMEOUT="${STOCKHUB_LOCK_TIMEOUT:-1200}"

mkdir -p "$(dirname "$LOCK_FILE")"
exec flock -o -w "$LOCK_TIMEOUT" "$LOCK_FILE" "$@"
