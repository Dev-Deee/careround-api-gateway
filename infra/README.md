# Running CareRound

## Everything in containers: one command

```bash
./infra/up.sh
```

It needs Docker with Compose 2.30 or newer, Python 3, openssl, the ten `careround-*` repositories side by side and about 6 GB of free memory
(the limits add up to 7.3 GB). Docker Desktop gives its containers less than that by default: Settings, Resources, Memory, 8 GB. There is no need to copy the `.env.example` files. It
creates missing `.env` values (random, mode 600, never printed, existing ones untouched), builds the images one by one,
starts everything and waits until all of it is healthy. Then the web app is on <http://localhost:5180> and the API on <http://localhost:8080>.

Settings of the web app, all optional, in `infra/.env`: `HOSPITAL_EMERGENCY_NUMBER` (shown when a ward could not be alerted; without it
only "Shout for help now"), `WEB_IDLE_MINUTES` (5), `WEB_PORT` (5180), `WEB_API_URL` and `WEB_URL` (when they are not on this computer:
invitations link to `WEB_URL/set-password`. Two services must then allow that address, each in the
`.env` of its own repository: api-gateway in `APP_CORS_ALLOWED_ORIGINS`, and realtime-service in `APP_REALTIME_ALLOWED_ORIGINS`, or there are no live alerts). Run `up.sh` again after a change.

- Only the gateway and the web app have a port on this computer (127.0.0.1). Databases, Kafka, Redis and all gRPC ports stay on a private
  network without a way in or out. auth- and patient-service also check that a call for an activation link, a one-time code
  or a family contact comes from notification-service (`NOTIFICATION_GRPC_KEY`).
- patient-, round- and care-task-service log in to their database as `careround_<name>_app`. That user can add entries to the audit log,
  but not change, remove or empty it, and it owns no table. `up.sh` creates it, with a random password from `infra/.env`, and gives it its
  rights again at every start; the migrations of these three run just before that, as the owner. By hand, for one database, with `role` and
  `password` in the first two lines: `(echo '\set role careround_patient_app'; echo "\set password '...'"; cat infra/full/audit-user.sql) | psql -v ON_ERROR_STOP=1 -d careround_patient_db`.
- Services run as an ordinary user on a read-only file system, with memory limits. On an `OutOfMemoryError` a service
  exits and Docker starts it again.
- There is no real e-mail or SMS provider yet, so nobody receives an activation link. To try the system out, start it with
  `LOG_DELIVERY_PAYLOAD=true ./infra/up.sh`: links and codes then appear in notification-service's log. Never do that with real data.
- Its data (`careround-full_*` volumes) is separate from the one below. Both use port 8080 only if you also start the services by hand.
- Logs: `docker compose -p careround-full logs -f round-service`. Stop: `docker compose -p careround-full stop`.
  `down -v` deletes the databases.

## Only the infrastructure, services from the IDE

`docker-compose.yml` runs Postgres 16 (5432), Kafka 4.3.1 (9092) and Redis 7 (6379) as `careround-postgres`,
`careround-kafka` and `careround-redis`, on localhost only, with memory limits (512 / 768 / 256 MB). It replaces the
unversioned `docker-compose.yml` that the service READMEs call the "root docker-compose".

```bash
python3 infra/init-env.py            # creates missing .env values everywhere; never commit them
./infra/bootstrap.sh --check         # .env files only, does not touch Docker
./infra/bootstrap.sh                 # start, wait, create missing databases
```

`bootstrap.sh` expects the nine `careround-*` repositories side by side (or `CAREROUND_ROOT`). It checks that every name
in each `.env.example` is set in that repository's `.env`, printing names only. Running it again is safe: it creates
only missing databases and never drops anything. It uses no sudo, so your user must be able to reach Docker.

- `DB_USERNAME` / `DB_PASSWORD` must match the services' `.env`. Postgres applies them only when its volume is first
  created; changing them later needs an `ALTER ROLE`.
- Tables are created by each service (Flyway migrations), topics by Kafka on first use.
- Redis keeps nothing across a restart, and Kafka keeps its topics only as long as its container exists.
- Stop with `docker compose -f infra/docker-compose.yml stop`. `down -v` deletes the databases.
