# Docker Compose

This repository has two Compose files. They describe the same installation and differ only in their images:

| File | Images | Use |
| --- | --- | --- |
| [`compose.platform.yaml`](../compose/compose.platform.yaml) | The newest [platform state](platform-states.md) | An installation that lasts |
| [`compose.edge.yaml`](../compose/compose.edge.yaml) | [Edge](platform-states.md#edge) | [Trying out](try-it.md) |

They are an example of what [Install](install.md) describes, on one machine and with PostgreSQL in a container. For production, use a [database outside](#extend-the-files).

## Set up

Create a file `settings.env` next to the Compose file. Git ignores this name. Its variables are explained in [Settings](settings.md).

```sh
LEDGER_DATABASE_PASSWORD=
GATEWAY_API_KEYS=
COCKPIT_GITHUB_CLIENT_ID=
COCKPIT_GITHUB_CLIENT_SECRET=
COCKPIT_GITHUB_CALLBACK_URL=https://cockpit.example.org/sign-in/callback
COCKPIT_COOKIE_KEY=
```

All of them are required. `LEDGER_DATABASE_PASSWORD` exists only in these files, which build the URL of the database from it. Use only letters and digits. The scopes and tokens of the collector go into a second file, `.env.collector`.

Put `images.env` of the state next to them. The commands on this page read these variables from your shell:

```sh
export COMPOSE_FILE=compose.platform.yaml COMPOSE_ENV_FILES=settings.env,images.env COMPOSE_PROFILES=collector
docker compose up -d --wait
```

This starts PostgreSQL, runs `migrate` and then starts the services. The gateway is at `127.0.0.1:8080`, the cockpit at `127.0.0.1:8081`; `GATEWAY_HOST_PORT` and `COCKPIT_HOST_PORT` change the ports. Put your HTTPS proxy in front of both.

## Extend the files

The files pass on only the variables above. Set others in a file of your own, for example `compose.local.yaml`, and add it with `COMPOSE_FILE=compose.platform.yaml:compose.local.yaml`. This one admits CI, sets the time zone and uses a PostgreSQL outside:

```yaml
services:
  gateway:
    environment:
      GATEWAY_GITHUB_OIDC_REPOSITORIES: example-org/*
      GATEWAY_GITHUB_OIDC_AUDIENCE: https://gateway.example.org
  postgres: !reset null
  migrate:
    environment:
      LEDGER_DATABASE_URL: "${LEDGER_DATABASE_URL:?}"
    depends_on: !reset {}
    networks: [default, private]
  ledger:
    environment:
      LEDGER_DATABASE_URL: "${LEDGER_DATABASE_URL:?}"
      LEDGER_TIME_ZONE: Europe/Berlin
    networks: [default, private]
```

Add `LEDGER_DATABASE_URL` to `settings.env`. `LEDGER_DATABASE_PASSWORD` must then still have some value, although nothing uses it.

## Update

Read [Update](update.md) first. Replace `images.env` with the one of the new state, then:

```sh
docker compose pull
docker compose run --rm migrate migrate --check
docker compose run --rm migrate && docker compose up -d
```

`migrate` runs while the old ledger works. If it fails, nothing has been replaced. Afterwards Compose replaces the services, and each is away for about a second.

**Never update with `docker compose up -d` alone.** It runs `migrate` too, but removes the old ledger first: when the migration fails, no ledger runs.

To replace the ledger without that second, start a second one before the others:

```sh
docker compose run --rm migrate
docker compose up -d --no-deps --no-recreate --scale ledger=2 ledger
```

Wait until the new container is ready, remove the old one with `docker stop` and `docker rm`, then update the rest with `docker compose up -d --no-deps gateway github-collector cockpit`. Gateway and cockpit publish a port of the machine, so only one container of each can run.

For the way back, put the old `images.env` in place and leave `migrate` out. `--no-deps` is necessary for that: an old `migrate` refuses a newer database, and Compose would then start no ledger.

```sh
docker compose up -d --no-deps ledger gateway github-collector cockpit
```

## Back up

The commands of [Backup](backup.md) for the PostgreSQL in the Compose file:

```sh
docker compose exec -T postgres pg_dump -U ledger -Fc ledger > ledger.dump
```

Check it:

```sh
docker compose exec -T postgres createdb -U ledger ledger_check
docker compose exec -T postgres pg_restore -U ledger -d ledger_check --exit-on-error < ledger.dump
docker compose exec -T postgres psql -U ledger -d ledger_check -Atc 'select count(*), max(received_at) from attestations'
docker compose exec -T postgres dropdb -U ledger ledger_check
```

Restore it:

```sh
docker compose stop ledger gateway github-collector cockpit
docker compose exec -T postgres createdb -U ledger ledger_restored
docker compose exec -T postgres pg_restore -U ledger -d ledger_restored --exit-on-error < ledger.dump
docker compose exec -T postgres psql -U ledger -d postgres -c 'alter database ledger rename to ledger_broken' -c 'alter database ledger_restored rename to ledger'
docker compose up -d --no-deps ledger gateway github-collector cockpit
```
