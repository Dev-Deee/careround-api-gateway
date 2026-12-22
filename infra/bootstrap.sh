#!/usr/bin/env bash
# Starts Postgres, Kafka and Redis and creates the services' databases if they are missing. Safe to run again.
# It never creates or prints credentials, never uses sudo, and never drops or deletes anything.
#   ./bootstrap.sh          check, start, create databases
#   ./bootstrap.sh --check  only check the .env files (does not touch Docker)
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="${CAREROUND_ROOT:-$(dirname "$(dirname "$here")")}" # the folder holding the careround-* repos
databases=(careround_auth_db careround_user_db careround_ward_db careround_patient_db
           careround_round_db careround_care_task_db careround_notification_db)
services=(auth-service user-service ward-service patient-service round-service care-task-service
          notification-service realtime-service api-gateway)
problems=0

problem() { echo "  MISSING  $1" >&2; problems=$((problems + 1)); }

# Every name in the example must be set and not empty in the .env. Names only: values are never read into output.
check_env() {
  local dir="$1" label="$2" name
  if [[ ! -f "$dir/.env.example" ]]; then problem "$label/.env.example"; return; fi
  if [[ ! -f "$dir/.env" ]]; then problem "$label/.env (copy .env.example and fill it in)"; return; fi
  while IFS= read -r name; do
    grep -qE "^[[:space:]]*(export[[:space:]]+)?${name}[[:space:]]*=[[:space:]]*[^[:space:]]" "$dir/.env" || problem "$label/.env: $name is not set"
  done < <(sed -nE 's/^([A-Z][A-Z0-9_]*)=.*/\1/p' "$dir/.env.example")
}

echo "Checking .env files"
check_env "$here" "infra"
for s in "${services[@]}"; do
  if [[ -d "$root/careround-$s" ]]; then check_env "$root/careround-$s" "careround-$s"; else problem "repository $root/careround-$s"; fi
done
[[ "$problems" -eq 0 ]] && echo "  ok"

if [[ "${1:-}" == "--check" ]]; then [[ "$problems" -eq 0 ]]; exit; fi
if [[ -n "${1:-}" ]]; then echo "Unknown option $1" >&2; exit 2; fi

# Only infra/.env is needed for the containers; the services' own files are reported above and can follow.
if [[ ! -f "$here/.env" ]]; then echo "infra/.env is required. Nothing was started." >&2; exit 1; fi
if ! docker info >/dev/null 2>&1; then echo "Cannot reach Docker as $(id -un). Nothing was started." >&2; exit 1; fi

echo "Starting containers"
compose=(docker compose --project-directory "$here" -f "$here/docker-compose.yml")
"${compose[@]}" up -d

wait_for() { # label, command...
  local label="$1" i; shift
  for ((i = 0; i < 60; i++)); do if "$@" >/dev/null 2>&1; then echo "  $label ready"; return 0; fi; sleep 2; done
  echo "  $label not ready after 120 s: docker logs careround-${label}" >&2; return 1
}
# Over TCP inside the container: during first start Postgres answers on its socket before it is really up.
wait_for postgres "${compose[@]}" exec -T postgres sh -c 'pg_isready -h 127.0.0.1 -U "$POSTGRES_USER"'
wait_for redis "${compose[@]}" exec -T redis redis-cli ping
wait_for kafka "${compose[@]}" exec -T kafka /opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server localhost:9092

echo "Databases"
psql_in() { "${compose[@]}" exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres -tAc "$1"' sh "$1" </dev/null; }
for db in "${databases[@]}"; do
  if [[ "$(psql_in "SELECT 1 FROM pg_database WHERE datname = '$db'")" == "1" ]]; then echo "  $db exists"
  else psql_in "CREATE DATABASE $db" >/dev/null; echo "  $db created"; fi
done

echo "Infrastructure is up."
if [[ "$problems" -ne 0 ]]; then echo "$problems .env problem(s) listed above: fix them before starting those services." >&2; fi
