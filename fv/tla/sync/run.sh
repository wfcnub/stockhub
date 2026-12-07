#!/usr/bin/env bash
# Runs the sync lock model with TLC and checks every outcome (see ../../README.md).
#
# The three current_*.cfg runs model the code as it is today and must VIOLATE their law: they
# are the documented expected failures of #53. fixed.cfg models the designed repair and must pass.
# This script succeeds only when all four outcomes are the expected ones, so CI stays green while
# the violations stay visible in its log. When #53 is fixed in the code, switch the model to the
# fixed protocol, delete the current_*.cfg runs below and expect "No error" from the rest.
#
# Needs Java 21 and TLA2TOOLS_JAR (CI sets both; not available on codenv).
set -u
cd "$(dirname "$0")" || exit 1
: "${TLA2TOOLS_JAR:?set TLA2TOOLS_JAR to the path of tla2tools.jar}"
meta="$(mktemp -d)"
trap 'rm -rf "$meta"' EXIT

fail=0
tlc() { java -cp "$TLA2TOOLS_JAR" tlc2.TLC -workers 1 -deadlock -metadir "$meta" -config "$1" SyncLock.tla 2>&1; }

expect_violation() { # cfg, law, finding
  local out
  out="$(tlc "$1")"
  if grep -qF "Invariant $2 is violated" <<<"$out"; then
    echo "EXPECTED VIOLATION ($3) $1: $2 is violated; counterexample of $(grep -c '^State ' <<<"$out") states:"
    grep -E '^State [0-9]+:' <<<"$out" | sed 's/^/    /'
  else
    echo "UNEXPECTED: $1 should violate $2 ($3)"; echo "$out"; fail=1
  fi
}

expect_clean() { # cfg
  local out
  out="$(tlc "$1")"
  if grep -qF "No error has been found" <<<"$out"; then
    echo "OK $1: no error ($(grep -E 'distinct states found' <<<"$out" | head -1 | sed 's/^ *//'))"
  else
    echo "UNEXPECTED: $1 should pass"; echo "$out"; fail=1
  fi
}

expect_violation current_running_failed.cfg RunningJobIsInProgress "#53: recovery fails a job whose worker just took the lock"
expect_violation current_spurious_busy.cfg NoSpuriousBusy "#53: recovery's lock probe makes a starting worker exit busy"
expect_violation current_terminal_overwritten.cfg TerminalStable "#53: recovery overwrites a completed job"
expect_clean fixed.cfg

if [ "$fail" -eq 0 ]; then
  echo "SYNC LOCK MODEL AS EXPECTED"
else
  exit 1
fi
