# Local infrastructure

`docker-compose.yml` runs Postgres 16 (5432), Kafka 4.3.1 (9092) and Redis 7 (6379) as `careround-postgres`,
`careround-kafka` and `careround-redis`, on localhost only, with memory limits (512 / 768 / 256 MB). It replaces the
unversioned `docker-compose.yml` that the service READMEs call the "root docker-compose".

```bash
cp infra/.env.example infra/.env     # then fill it in; never commit it
./infra/bootstrap.sh --check         # .env files only, does not touch Docker
./infra/bootstrap.sh                 # start, wait, create missing databases
```

`bootstrap.sh` expects the nine `careround-*` repositories side by side (or `CAREROUND_ROOT`). It checks that every name
in each `.env.example` is set in that repository's `.env`, printing names only. Running it again is safe: it creates
only missing databases and never drops anything. It uses no sudo, so your user must be able to reach Docker.

- `DB_USERNAME` / `DB_PASSWORD` must match the services' `.env`. Postgres applies them only when its volume is first
  created; changing them later needs an `ALTER ROLE`.
- Tables are created by each service (`ddl-auto=update`), topics by Kafka on first use.
- Redis keeps nothing across a restart, and Kafka keeps its topics only as long as its container exists.
- Stop with `docker compose -f infra/docker-compose.yml stop`. `down -v` deletes the databases.
