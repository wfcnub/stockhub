#!/usr/bin/env bash
# StockHub pull-based deploy: find the newest release tag, pull its images, wait briefly for
# heavy-job.lock (#361), restart, health-check, and roll back on failure.
# Lock order (#361): .deploy.lock first, then heavy-job.lock via `flock -o` (lock fds are closed
# before exec so child processes can never inherit them or leave locks held after a kill).
# Runs on the deployment guest from stockhub-deploy.timer (see deploy/README.md).
# Needs: docker (+ compose plugin), git, curl, flock. Reads /opt/stockhub/.env; never prints it.
set -euo pipefail

DIR="${STOCKHUB_DIR:-/opt/stockhub}"
REPO_URL="${DEPLOY_REPO_URL:-https://github.com/wfcnub/stockhub}"
RAW_URL="${DEPLOY_RAW_URL:-https://raw.githubusercontent.com/wfcnub/stockhub}"
IMAGE_PREFIX="${DEPLOY_IMAGE_PREFIX:-ghcr.io/wfcnub/stockhub}"
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-180}"
HEAVY_LOCK_FILE="${STOCKHUB_LOCK_FILE:-/var/lib/stockhub/heavy-job.lock}"
HEAVY_LOCK_TIMEOUT="${DEPLOY_HEAVY_LOCK_TIMEOUT:-30}"

compose() {
  docker compose -f "$DIR/docker-compose.prod.yml" --env-file "$DIR/.env" --env-file "$DIR/release.env" "$@"
}

apply_locked() {
  local version="$1"
  local current="${2:-}"

  cd "$DIR"

  # Guard: must only run while heavy-job.lock is held by the parent `flock -o`.
  if flock -n "$HEAVY_LOCK_FILE" true 2>/dev/null; then
    echo "ERROR: apply_locked invoked without holding $HEAVY_LOCK_FILE" >&2
    exit 1
  fi

  # The backend mounts this directory read-only (#360); create it as stockhub so Docker never makes it as root.
  mkdir -p "${STOCKHUB_JOBS_DIR:-$(dirname "$HEAVY_LOCK_FILE")/jobs}"

  cp -f docker-compose.prod.yml docker-compose.prod.yml.prev 2>/dev/null || true
  cp -f release.env release.env.prev 2>/dev/null || true
  if [[ -f docker-compose.prod.yml.new ]]; then
    mv -f docker-compose.prod.yml.new docker-compose.prod.yml
  fi
  echo "STOCKHUB_TAG=$version" > release.env

  rollback() {
    echo "deploy of $version FAILED"
    if [[ -n "$current" && -f docker-compose.prod.yml.prev && -f release.env.prev ]]; then
      echo "rolling back to $current"
      cp -f docker-compose.prod.yml.prev docker-compose.prod.yml
      cp -f release.env.prev release.env
      compose up -d --remove-orphans || true
    fi
    exit 1
  }

  compose up -d --wait db || rollback

  # Apply schema migrations with the new image before it serves traffic (idempotent)
  compose run --rm --no-deps backend alembic upgrade head || rollback

  compose up -d --remove-orphans || rollback

  local deadline ok svc cid status
  deadline=$(( $(date +%s) + HEALTH_TIMEOUT ))
  while :; do
    ok=1
    for svc in db backend frontend; do
      cid="$(compose ps -q "$svc")"
      status="$( [[ -n "$cid" ]] && docker inspect --format '{{.State.Health.Status}}' "$cid" 2>/dev/null || echo none )"
      [[ "$status" == "healthy" ]] || ok=0
    done
    (( ok )) && break
    (( $(date +%s) > deadline )) && rollback
    sleep 5
  done

  echo "$version" > "$DIR/deployed-tag"
  docker image prune -f >/dev/null || true
  echo "deployed $version"
}

if [[ "${1:-}" == "--apply-locked" ]]; then
  shift
  [[ $# -ge 1 ]] || { echo "ERROR: --apply-locked requires <version> [current]" >&2; exit 2; }
  apply_locked "$1" "${2:-}"
  exit 0
fi

SELF="$(readlink -f "$0")" # absolute, because flock re-runs this script after the cd below
cd "$DIR"
exec 9>"$DIR/.deploy.lock"
flock -n 9 || { echo "another deploy is running"; exit 0; }

# Which tag? A pin file wins (hold or manual rollback); otherwise the highest vX.Y.Z tag.
if [[ -s "$DIR/pin" ]]; then
  tag="$(tr -d '[:space:]' < "$DIR/pin")"
else
  tag="$(git ls-remote --tags --refs "$REPO_URL" 'v*' 9>&- | sed 's#.*refs/tags/##' \
         | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -n1 || true)"
fi
[[ -n "$tag" ]] || { echo "no release tag found yet"; exit 0; }
version="${tag#v}"

current="$(cat "$DIR/deployed-tag" 2>/dev/null || true)"
if [[ "$current" == "$version" ]]; then echo "already on $version"; exit 0; fi

# Image checks, pulls, and compose fetch run BEFORE taking heavy-job.lock so we do not block
# running jobs while waiting on the network.
if [[ "${DEPLOY_SKIP_REGISTRY:-0}" != "1" ]]; then
  # Images are built by the release workflow after the tag is pushed: wait for both.
  # Only a missing tag means "wait"; anything else (auth, network, registry error) fails the unit.
  for name in backend frontend; do
    if ! out="$(docker manifest inspect "$IMAGE_PREFIX-$name:$version" 2>&1 >/dev/null 9>&-)"; then
      if grep -qiE 'no such manifest|manifest unknown|not found' <<<"$out"; then
        echo "image $IMAGE_PREFIX-$name:$version not published yet; will retry"
        exit 0
      fi
      echo "cannot check image $IMAGE_PREFIX-$name:$version: $out" >&2
      exit 1
    fi
  done

  echo "deploying $version (was ${current:-none})"
  curl -fsSL "$RAW_URL/$tag/docker-compose.prod.yml" -o "$DIR/docker-compose.prod.yml.new" 9>&-
  # Pull every service image, not only ours: `postgres:18-alpine` is a moving tag, so this is how the
  # database gets its patch releases. The shell's STOCKHUB_TAG wins over the env file.
  STOCKHUB_TAG="$version" docker compose -f "$DIR/docker-compose.prod.yml.new" --env-file "$DIR/.env" pull 9>&-
else
  echo "deploying $version (was ${current:-none})"
fi

# Acquire heavy-job.lock SECOND (strict order: .deploy.lock -> heavy-job.lock).
# `flock -o` closes the heavy-job.lock fd before exec; `9>&-` closes .deploy.lock for children.
# Exit code 75 means heavy-job.lock was busy -> defer cleanly (exit 0) until the next timer tick.
mkdir -p "$(dirname "$HEAVY_LOCK_FILE")"
set +e
flock -o -E 75 -w "$HEAVY_LOCK_TIMEOUT" "$HEAVY_LOCK_FILE" "$SELF" --apply-locked "$version" "${current:-}" 9>&-
rc=$?
set -e

if [[ $rc -eq 75 ]]; then
  rm -f "$DIR/docker-compose.prod.yml.new"
  echo "heavy-job.lock is held by another job; deferring deploy of $version to next tick"
  exit 0
fi

exit "$rc"
