# Install

This page sets up an installation that others use, in any runtime that runs containers: Kubernetes, AWS ECS, Nomad, plain Docker or another one. It says what each container needs; you express that in the terms of your runtime. The Compose file of this repository is [one worked example](compose.md).

Read [How it runs](how-it-runs.md) first. The order below matters: each step ends with a check, and the next one relies on it.

## 1. Prepare

You need

- a runtime for containers with a private network and a place for secrets;
- a PostgreSQL database, see the next step;
- a reverse proxy or load balancer with HTTPS and two host names, here `gateway.example.org` and `cockpit.example.org`;
- on GitHub, the right to create an OAuth app and a token for the accounts whose repositories you want to see.

Choose the newest [platform version](https://github.com/please-behave/platform/releases). All four images carry its number as a tag. The commands of this guide use these variables:

```sh
PLATFORM=1.0.0
LEDGER_IMAGE=ghcr.io/please-behave/ledger:$PLATFORM-platform
GATEWAY_IMAGE=ghcr.io/please-behave/gateway:$PLATFORM-platform
COCKPIT_IMAGE=ghcr.io/please-behave/cockpit:$PLATFORM-platform
GITHUB_COLLECTOR_IMAGE=ghcr.io/please-behave/github-collector:$PLATFORM-platform
```

Always run the four images of one [platform version](versions.md), and write their complete names into your files, so that [Renovate or Dependabot](automatic-updates.md) can update them.

## 2. Create the database

For production, use a PostgreSQL that does not run in a container: a managed service or an installed server. All data of Please Behave is in this one database, and it lives much longer than any container. Backups, restores to a point in time, major upgrades and failover are solved there, while a container leaves them to you. The database in the Compose file is for trying out.

Use PostgreSQL 17 or later. The [tests](versions.md#what-is-tested) run on 17 and on 19. No extension is needed.

Create a password and, as an administrator of the server, a role and a database that belongs to it:

```sh
openssl rand -hex 32
```

```sql
create role ledger login password 'the-password-from-above';
create database ledger owner ledger;
```

The ledger gets one connection URL, `LEDGER_DATABASE_URL`:

```text
postgresql://ledger:PASSWORD@db.example.org:5432/ledger?sslmode=verify-full
```

A password of hexadecimal digits needs no escaping in a URL. Other special characters do, for example `%40` for `@`.

`sslmode=verify-full` encrypts the connection and checks the certificate of the server. If a private authority issued that certificate, as many managed services do, mount the certificate of the authority into the container and name it: `?sslmode=verify-full&sslrootcert=/certs/ca.pem`. Without `sslmode`, the connection is encrypted when the server offers it, but the certificate is not checked.

## 3. Prepare the database

Run the ledger image once with the argument `migrate`, as a job that must succeed before anything else starts. It creates the tables and ends. It needs only `LEDGER_DATABASE_URL` and the way to the database.

```sh
docker run --rm -e LEDGER_DATABASE_URL "$LEDGER_IMAGE" migrate
```

**Check:** The job ends with 0, and its last line says `the migrations are applied`. You can run it again at any time. Starting the ledger never changes the tables; only this job does, also at every [update](update.md).

## 4. Start the ledger

| | |
| --- | --- |
| Image | `$LEDGER_IMAGE`, without arguments |
| Secret | `LEDGER_DATABASE_URL` |
| Decide now | `LEDGER_TIME_ZONE`, for example `Europe/Berlin`. It decides when a day begins, also the day on which a policy takes effect. The default is UTC. |
| Network | Reaches the database. Reached on port 8080 by gateway, cockpit and collector only. |
| Health | `/usr/local/bin/ledger healthcheck` or `/readyz` |

**Check:** `/readyz` answers `200`. If it answers `503`, see [The ledger is not ready](logs-and-troubleshooting.md#the-ledger-is-not-ready).

From here on, `http://ledger:8080` stands for the address of the ledger in your private network.

## 5. Start the gateway

First decide [who may send](admit-senders.md). For CI on GitHub you need two variables and no secret; for each developer or agent environment you create a key.

| | |
| --- | --- |
| Image | `$GATEWAY_IMAGE` |
| Set | `GATEWAY_LEDGER_URL=http://ledger:8080`, and at least one way to admit senders |
| Secret | none in clear text; `GATEWAY_API_KEYS` holds only hashes |
| Volume | Recommended: a directory for `GATEWAY_BUFFER_DIRECTORY`, one per instance. Without it, results are lost when the gateway ends while the ledger is away. |
| Network | Reaches the ledger and, for CI, `token.actions.githubusercontent.com`. Reached by the proxy. |
| Health | `/usr/local/bin/gateway healthcheck` or `/readyz` |

**Check:** From outside, `curl -i https://gateway.example.org/readyz` answers `204`. This proves the way to the gateway, not the way on to the ledger; the first result in step 8 does that.

## 6. Start the collector

[Create its token](connect-github.md#create-the-token) first.

| | |
| --- | --- |
| Image | `$GITHUB_COLLECTOR_IMAGE` |
| Set | `GITHUB_COLLECTOR_LEDGER_URL=http://ledger:8080` and `GITHUB_COLLECTOR_SCOPES`, for example `example-org/*` |
| Secret | `GITHUB_COLLECTOR_TOKEN_EXAMPLE_ORG`, one per GitHub account |
| Network | Reaches the ledger and `api.github.com`. Reached by nobody. |
| Instances | exactly one |
| Health | `/usr/local/bin/github-collector healthcheck` |

**Check:** Within a minute or so, longer with many repositories, the log shows `ledger delivery` with `ledger_status` 204 for each scope, and no line of level `WARN`. A warning names what the token cannot read, see [The collector warns](logs-and-troubleshooting.md#the-collector-warns).

## 7. Start the cockpit

[Create the OAuth app](connect-github.md#create-the-oauth-app) first, and the cookie key:

```sh
openssl rand -hex 64
```

| | |
| --- | --- |
| Image | `$COCKPIT_IMAGE` |
| Set | `COCKPIT_LEDGER_URL=http://ledger:8080`, `COCKPIT_GITHUB_CLIENT_ID`, `COCKPIT_GITHUB_CALLBACK_URL=https://cockpit.example.org/sign-in/callback` |
| Secrets | `COCKPIT_GITHUB_CLIENT_SECRET`, `COCKPIT_COOKIE_KEY` |
| Network | Reaches the ledger, `github.com` and `api.github.com`. Reached by the proxy. |
| Health | `/usr/local/bin/cockpit healthcheck` or `/readyz` |

**Check:** Open `https://cockpit.example.org`, sign in and find your repositories. This proves the whole reading side: proxy, OAuth app, collector, ledger and database.

## 8. Receive a first result

Connect one repository, as [Admit senders](admit-senders.md) and the [user documentation](https://please-behave.github.io/docs/guides/connect-a-repository.html) describe, and let its CI run once.

**Check:** The run is in the cockpit under **Evidence**, **Runs**. This proves the whole writing side.

## 9. Before others rely on it

- Set up a daily [backup](backup.md) and restore it once.
- Collect the logs of all four services and [watch a few things](logs-and-troubleshooting.md#what-to-watch).
- Write down when the token of the collector expires. Without it, nobody can sign in a day later.
- Subscribe to the [releases](https://github.com/please-behave/platform/releases) of this repository to learn about new versions.
- Check from outside your private network that the ledger and the database cannot be reached.
