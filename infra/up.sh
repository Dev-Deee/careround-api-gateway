#!/usr/bin/env bash
# One command from nine cloned repositories to a running CareRound. Safe to run again: it rebuilds and restarts what changed.
#   ./up.sh                             start; the API is on http://localhost:8080
#   LOG_DELIVERY_PAYLOAD=true ./up.sh   also print activation links to notification-service's log (trying out only)
# It never changes a value in a .env file, never prints one, never uses sudo and never deletes data.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export CAREROUND_ROOT="${CAREROUND_ROOT:-$(dirname "$(dirname "$here")")}"
compose=(docker compose --env-file "$here/.env" -f "$here/full/docker-compose.yml")
[[ -z "${CAREROUND_OVERRIDE:-}" ]] || compose+=(-f "$CAREROUND_OVERRIDE")

docker info >/dev/null 2>&1 || { echo "Cannot reach Docker as $(id -un)." >&2; exit 1; }
echo "Settings (.env files)"
python3 "$here/init-env.py"

echo "Building" # one at a time: nine Maven builds at once need too much memory
for s in auth-service user-service ward-service patient-service round-service care-task-service notification-service realtime-service api-gateway; do
  echo "  $s"; "${compose[@]}" build --quiet "$s"
done

echo "Starting"
"${compose[@]}" up -d --wait --wait-timeout 420 || { "${compose[@]}" ps -a; echo "Not everything is up: docker compose -p careround-full logs <service>" >&2; exit 1; }
echo "CareRound is up: http://localhost:${GATEWAY_PORT:-8080}. The first admin's login is SEED_ADMIN_EMAIL / SEED_ADMIN_PASSWORD in careround-auth-service/.env"
