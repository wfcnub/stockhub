#!/usr/bin/env bash
# Runs the sync lock model with TLC and checks that all invariants pass (see ../../README.md).
#
# fixed.cfg models the repaired protocol (#53 fixed: read-only pg_locks check, compare-and-set
# recovery UPDATE, and worker re-reading job status after acquiring the lock).
#
# Needs Java 21 and TLA2TOOLS_JAR (CI sets both; not available on codenv).
set -u
cd "$(dirname "$0")" || exit 1
: "${TLA2TOOLS_JAR:?set TLA2TOOLS_JAR to the path of tla2tools.jar}"
meta="$(mktemp -d)"
trap 'rm -rf "$meta"' EXIT

fail=0
tlc() { java -cp "$TLA2TOOLS_JAR" tlc2.TLC -workers 1 -deadlock -metadir "$meta" -config "$1" SyncLock.tla 2>&1; }

expect_clean() { # cfg
  local out
  out="$(tlc "$1")"
  if grep -qF "No error has been found" <<<"$out"; then
    echo "OK $1: no error ($(grep -E 'distinct states found' <<<"$out" | head -1 | sed 's/^ *//'))"
  else
    echo "UNEXPECTED: $1 should pass"; echo "$out"; fail=1
  fi
}

expect_clean fixed.cfg

if [ "$fail" -eq 0 ]; then
  echo "SYNC LOCK MODEL AS EXPECTED"
else
  exit 1
fi
