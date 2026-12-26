#!/usr/bin/env bash
# One command from ten cloned repositories to a running CareRound. Safe to run again: it rebuilds and restarts what changed.
#   ./up.sh                             start; the web app is on http://localhost:5180, the API on http://localhost:8080
#   LOG_DELIVERY_PAYLOAD=true ./up.sh   also print activation links to notification-service's log (trying out only)
# It never changes a value in a .env file, never prints one, never uses sudo and never deletes data.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export CAREROUND_ROOT="${CAREROUND_ROOT:-$(dirname "$(dirname "$here")")}"
project="${COMPOSE_PROJECT_NAME:-careround-full}"
compose=(docker compose --env-file "$here/.env" -f "$here/full/docker-compose.yml")
[[ -f "$CAREROUND_ROOT/careround-web/Dockerfile" ]] || { echo "careround-web not found next to the other repositories: clone it there first" >&2; exit 1; }
[[ -z "${CAREROUND_OVERRIDE:-}" ]] || compose+=(-f "$CAREROUND_OVERRIDE")

docker info >/dev/null 2>&1 || { echo "Cannot reach Docker as $(id -un)." >&2; exit 1; }
# With too little memory everything starts, and then Docker itself stops answering.
memory=$(( $(docker info --format '{{.MemTotal}}') / 1048576 ))
if (( memory < 6000 )) && [[ -z "${ALLOW_LITTLE_MEMORY:-}" ]]; then
  echo "Docker has $memory MB of memory; the whole system needs 6 GB, better 8. Docker Desktop: Settings, Resources, Memory. Nothing was started." >&2; exit 1
fi
echo "Settings (.env files)"
python3 "$here/init-env.py"

echo "Building" # one at a time: nine Maven builds at once need too much memory
for s in auth-service user-service ward-service patient-service round-service care-task-service notification-service realtime-service api-gateway web; do
  echo "  $s"; "${compose[@]}" build --quiet "$s"
done

echo "Databases"
"${compose[@]}" up -d --wait --wait-timeout 180 postgres
sql() { "${compose[@]}" exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres -tAc "$1"' sh "$1" </dev/null; }
# From outside its own socket Postgres does ask for the password.
"${compose[@]}" exec -T postgres sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" psql -h "$(hostname)" -U "$POSTGRES_USER" -d postgres -tAc "SELECT 1"' >/dev/null 2>&1 </dev/null || {
  echo "The database was created with another DB_USERNAME or DB_PASSWORD than infra/.env has now. Put the old values back in all .env files," >&2
  echo "or, only if nothing in it is needed any more, delete it: docker volume rm ${project}_postgres_data (after docker compose -p $project down)" >&2; exit 1; }
for db in auth user ward patient round care_task notification; do
  [[ "$(sql "SELECT 1 FROM pg_database WHERE datname = 'careround_${db}_db'")" == 1 ]] || { sql "CREATE DATABASE careround_${db}_db" >/dev/null; echo "  careround_${db}_db created"; }
done

echo "Audit log users" # their tables first, then the rights on them
for s in patient round care-task; do
  db="${s//-/_}"; key="$(tr a-z- A-Z_ <<<"$s")_DB_PASSWORD"
  "${compose[@]}" --profile migrate run --rm --no-deps -T "$s-migrate" </dev/null >/dev/null || { echo "The migration of careround_${db}_db failed: see above" >&2; exit 1; }
  password="$(sed -nE "s/^[[:space:]]*(export[[:space:]]+)?$key[[:space:]]*=[[:space:]]*//p" "$here/.env" | tail -n 1)"
  [[ "$password" =~ ^[A-Za-z0-9_-]{16,}$ ]] || { echo "$key in infra/.env must be at least 16 letters, digits, - or _. Delete the line and run this again to get a random one" >&2; exit 1; }
  { printf "\\set role careround_%s_app\n\\set password '%s'\n" "$db" "$password"; cat "$here/full/audit-user.sql"; } | # on stdin: never visible in a list of processes
    "${compose[@]}" exec -T postgres sh -c 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1" >/dev/null' sh "careround_${db}_db"
done

echo "Starting"
"${compose[@]}" up -d --wait --wait-timeout 600 || { "${compose[@]}" ps -a; echo "Not everything is up: docker compose -p $project logs <service>" >&2; exit 1; }
echo "CareRound is up: http://localhost:$("${compose[@]}" port web 5180 | sed 's/.*://') (API: http://localhost:${GATEWAY_PORT:-8080}). The first admin's login is SEED_ADMIN_EMAIL / SEED_ADMIN_PASSWORD in careround-auth-service/.env"
