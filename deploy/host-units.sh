#!/usr/bin/env bash
# Read-only drift check and repeatable installer for StockHub host scripts and systemd units (#361).
# Compares installed host files against the DEPLOYED TAG (never `master`), and installs Asian
# Wave 2 timers ONLY when explicitly requested via `--region <jp|hk|sg|my>` (with #142 onboarding).
#
# Usage:
#   deploy/host-units.sh check   [--tag vX.Y.Z] [--source-dir DIR] [--bin-dir DIR] [--systemd-dir DIR]
#   deploy/host-units.sh install [--tag vX.Y.Z] [--source-dir DIR] [--region jp|hk|sg|my]... [--no-reload]
set -euo pipefail

STOCKHUB_DIR="${STOCKHUB_DIR:-/opt/stockhub}"
BIN_DIR="${STOCKHUB_BIN_DIR:-$STOCKHUB_DIR/bin}"
SYSTEMD_DIR="${STOCKHUB_SYSTEMD_DIR:-/etc/systemd/system}"
RAW_URL="${DEPLOY_RAW_URL:-https://raw.githubusercontent.com/wfcnub/stockhub}"

CORE_SCRIPTS=(
  deploy.sh
  sync.sh
  backup.sh
  restore-test.sh
  backfill-signals.sh
  data-jobs.sh
  heavy-job.sh
  host-units.sh
  bin/job-record
)

CORE_UNITS=(
  stockhub-deploy.service
  stockhub-deploy.timer
  stockhub-sync@.service
  stockhub-sync-jci.timer
  stockhub-sync-us.timer
  stockhub-data-jobs.service
  stockhub-data-jobs.timer
  stockhub-backup.service
  stockhub-backup.timer
  stockhub-restore-test.service
  stockhub-restore-test.timer
  stockhub-backfill-signals.service
)

ASIA_REGIONS=(jp hk sg my)
LEGACY_UNITS=(stockhub-sync.service stockhub-sync.timer)

usage() {
  cat >&2 <<'USAGE'
usage:
  host-units.sh check   [--tag vX.Y.Z] [--source-dir DIR] [--bin-dir DIR] [--systemd-dir DIR]
  host-units.sh install [--tag vX.Y.Z] [--source-dir DIR] [--bin-dir DIR] [--systemd-dir DIR] [--region jp|hk|sg|my]... [--no-reload]
USAGE
  exit 2
}

[[ $# -ge 1 ]] || usage
CMD="$1"
shift
case "$CMD" in
  check|install) ;;
  -h|--help) usage ;;
  *) echo "ERROR: unknown subcommand '$CMD'" >&2; usage ;;
esac

TAG=""
SOURCE_DIR=""
NO_RELOAD=0
REQUESTED_REGIONS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --tag)
      [[ $# -ge 2 ]] || usage
      TAG="$2"
      shift 2
      ;;
    --source-dir)
      [[ $# -ge 2 ]] || usage
      SOURCE_DIR="$2"
      shift 2
      ;;
    --bin-dir)
      [[ $# -ge 2 ]] || usage
      BIN_DIR="$2"
      shift 2
      ;;
    --systemd-dir)
      [[ $# -ge 2 ]] || usage
      SYSTEMD_DIR="$2"
      shift 2
      ;;
    --region)
      [[ $# -ge 2 ]] || usage
      case "$2" in
        jp|hk|sg|my) REQUESTED_REGIONS+=("$2") ;;
        *) echo "ERROR: unsupported --region '$2' (expected jp, hk, sg, or my)" >&2; exit 2 ;;
      esac
      shift 2
      ;;
    --no-reload)
      NO_RELOAD=1
      shift
      ;;
    *)
      echo "ERROR: unknown option '$1'" >&2
      usage
      ;;
  esac
done

if [[ -z "$SOURCE_DIR" ]]; then
  if [[ -z "$TAG" ]]; then
    if [[ ! -s "$STOCKHUB_DIR/deployed-tag" ]]; then
      echo "ERROR: $STOCKHUB_DIR/deployed-tag is missing or empty (pass --tag vX.Y.Z or --source-dir DIR)" >&2
      exit 1
    fi
    version="$(tr -d '[:space:]' < "$STOCKHUB_DIR/deployed-tag")"
    TAG="v${version#v}"
  else
    TAG="v${TAG#v}"
  fi
  if [[ ! "$TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "ERROR: tag must look like vX.Y.Z (never master), got '$TAG'" >&2
    exit 2
  fi
fi

WORK="$(mktemp -d)"
cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT

fetch_expected() {
  local name="$1"
  local dest="$WORK/${name##*/}"
  if [[ -n "$SOURCE_DIR" ]]; then
    [[ -f "$SOURCE_DIR/$name" ]] || { echo "ERROR: missing $SOURCE_DIR/$name" >&2; return 1; }
    cp -f "$SOURCE_DIR/$name" "$dest"
  else
    curl -fsSL "$RAW_URL/$TAG/deploy/$name" -o "$dest"
  fi
}

check_one() {
  local name="$1"
  local installed="$2"
  fetch_expected "$name"
  name="${name##*/}"
  if [[ ! -f "$installed" ]]; then
    echo "MISSING  $installed"
    return 1
  fi
  if cmp -s "$WORK/$name" "$installed"; then
    echo "OK       $installed"
    return 0
  else
    echo "DRIFT    $installed"
    return 1
  fi
}

if [[ "$CMD" == "check" ]]; then
  echo "host-units check (source=${SOURCE_DIR:-$TAG}, bin=$BIN_DIR, systemd=$SYSTEMD_DIR)"
  drift=0
  for s in "${CORE_SCRIPTS[@]}"; do
    check_one "$s" "$BIN_DIR/${s##*/}" || drift=$((drift + 1))
  done
  for u in "${CORE_UNITS[@]}"; do
    check_one "$u" "$SYSTEMD_DIR/$u" || drift=$((drift + 1))
  done
  for region in "${ASIA_REGIONS[@]}"; do
    u="stockhub-sync-${region}.timer"
    if [[ -f "$SYSTEMD_DIR/$u" ]]; then
      check_one "$u" "$SYSTEMD_DIR/$u" || drift=$((drift + 1))
    else
      echo "SKIP     $SYSTEMD_DIR/$u (not installed; opt-in with #142)"
    fi
  done
  for u in "${LEGACY_UNITS[@]}"; do
    if [[ -e "$SYSTEMD_DIR/$u" ]]; then
      echo "LEGACY   $SYSTEMD_DIR/$u (remove after switching to stockhub-sync@jci.service)"
      drift=$((drift + 1))
    fi
  done
  if [[ $drift -gt 0 ]]; then
    echo "host-units check: $drift issue(s) found"
    exit 1
  fi
  echo "host-units check: clean"
  exit 0
fi

# install
echo "host-units install (source=${SOURCE_DIR:-$TAG}, bin=$BIN_DIR, systemd=$SYSTEMD_DIR)"
mkdir -p "$BIN_DIR" "$SYSTEMD_DIR"

can_chown_stockhub=0
if [[ "$(id -u)" -eq 0 ]] && id stockhub >/dev/null 2>&1; then
  can_chown_stockhub=1
fi

install_file() {
  local name="$1"
  local dest="$2"
  local mode="$3"
  local owner_stockhub="$4"
  fetch_expected "$name"
  install -m "$mode" "$WORK/${name##*/}" "$dest"
  if [[ "$owner_stockhub" == "1" && "$can_chown_stockhub" == "1" ]]; then
    chown stockhub:stockhub "$dest"
  elif [[ "$owner_stockhub" == "0" && "$(id -u)" -eq 0 ]]; then
    chown root:root "$dest"
  fi
  echo "INSTALLED $dest ($mode)"
}

for s in "${CORE_SCRIPTS[@]}"; do
  install_file "$s" "$BIN_DIR/${s##*/}" 0750 1
done
for u in "${CORE_UNITS[@]}"; do
  install_file "$u" "$SYSTEMD_DIR/$u" 0644 0
done
for region in "${REQUESTED_REGIONS[@]}"; do
  u="stockhub-sync-${region}.timer"
  install_file "$u" "$SYSTEMD_DIR/$u" 0644 0
done

if [[ "$NO_RELOAD" != "1" ]] && command -v systemctl >/dev/null 2>&1; then
  systemctl daemon-reload
  echo "systemd daemon-reload ok"
fi
echo "host-units install: done"
