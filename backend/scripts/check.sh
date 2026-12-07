#!/usr/bin/env bash
# The backend gate: the same checks for agents, developers and CI (CI calls this script).
#
#   scripts/check.sh            lint + format + mypy + tests
#   scripts/check.sh lint       ruff check, ruff format --check, mypy only
#   scripts/check.sh test       pytest only
#
# PostgreSQL for the integration tests:
#   - TEST_DATABASE_URL set (CI, or `export TEST_DATABASE_URL=$(scripts/local-pg.sh url)`): used as is.
#   - otherwise the user-space server from scripts/local-pg.sh is used (LOCAL_PG=1). It is set up
#     on first use (downloads about 70 MB, no root); CHECK_NO_PG_SETUP=1 turns that off.
#   - The database tests may not be skipped silently: with REQUIRE_PG=1 (set here) a missing
#     database fails the run. CHECK_ALLOW_PG_SKIP=1 lifts that for a quick local run.
#
# Environment:
#   MYPY_BLOCKING   1 = a mypy error fails the gate. Default 0 until issue #40 makes mypy clean;
#                   mypy still runs and its result is printed.
#   CHECK_SKIP_SYNC 1 = do not run `uv sync --frozen` first.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$BACKEND_DIR"

MODE="${1:-all}"
case "$MODE" in all | lint | test) ;; *)
  echo "usage: scripts/check.sh [all|lint|test]" >&2
  exit 64
  ;;
esac

step() { printf '\n==> %s\n' "$*"; }

if [[ "${CHECK_SKIP_SYNC:-0}" != 1 ]]; then
  step "uv sync --frozen"
  uv sync --frozen
fi

failed=()

run_lint() {
  step "ruff check"
  uv run ruff check . || failed+=("ruff check")
  step "ruff format --check"
  uv run ruff format --check . || failed+=("ruff format")
  step "mypy app indicators"
  if uv run mypy app indicators; then
    :
  elif [[ "${MYPY_BLOCKING:-0}" == 1 ]]; then
    failed+=("mypy")
  else
    echo "mypy found errors; not blocking yet (MYPY_BLOCKING=0, see issue #40)"
  fi
}

run_tests() {
  step "pytest"
  if [[ -z "${TEST_DATABASE_URL:-}" ]]; then
    export LOCAL_PG=1
    if [[ ! -f "${LOCAL_PG_DIR:-$BACKEND_DIR/.local-pg}/data/PG_VERSION" ]]; then
      if [[ "${CHECK_NO_PG_SETUP:-0}" == 1 ]]; then
        echo "no local PostgreSQL and CHECK_NO_PG_SETUP=1: run scripts/local-pg.sh setup" >&2
      else
        scripts/local-pg.sh setup
      fi
    fi
  fi
  if [[ "${CHECK_ALLOW_PG_SKIP:-0}" != 1 ]]; then
    export REQUIRE_PG=1
  fi
  uv run pytest -q || failed+=("pytest")
}

[[ "$MODE" == all || "$MODE" == lint ]] && run_lint
[[ "$MODE" == all || "$MODE" == test ]] && run_tests

if ((${#failed[@]})); then
  printf '\nGATE FAILED: %s\n' "${failed[*]}" >&2
  exit 1
fi
printf '\nGATE OK (%s)\n' "$MODE"
