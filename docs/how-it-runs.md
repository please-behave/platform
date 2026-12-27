# How it runs

Please Behave has a command-line tool that works in repositories, and a server side that collects its results and shows them. This page describes the server side: four services, each a container image, and one PostgreSQL database.

![Senders and browsers reach gateway and cockpit through an HTTPS proxy. Gateway, cockpit and collector talk to the ledger in the private network, and only the ledger talks to PostgreSQL. The collector reads from GitHub.](how-it-runs.svg)

| Service | What it does | Without it |
| --- | --- | --- |
| **Gateway** | Receives results from developers, agents and CI, checks who sends them and passes them on. | Nothing new arrives. What is stored stays readable. |
| **Ledger** | Stores everything in PostgreSQL and answers all reads. | Neither sending nor reading works. |
| **Cockpit** | The web interface. Signs people in through GitHub. | Results still arrive, but nobody sees them. |
| **GitHub collector** | Regularly reads from GitHub which repositories exist, what their newest commit is and who may access them. | Nobody can sign in: the ledger knows no access. After 24 hours without a collector, stored access expires. |

You need all four for the complete product. Rules, Git hooks and local reports work without any server.

## The containers

The images are `ghcr.io/please-behave/ledger`, `gateway`, `cockpit` and `github-collector`, for `linux/amd64` and `linux/arm64`. Which versions belong together is in a [platform version](versions.md).

| | Ledger | Gateway | Cockpit | GitHub collector |
| --- | --- | --- | --- | --- |
| Command | none; `migrate` for the [database step](install.md#3-prepare-the-database) | none | none | none |
| Port | 8080, HTTP | 8080, HTTP | 8080, HTTP | none |
| Listens by default on | all interfaces | all interfaces | all interfaces | |
| Health command | `/usr/local/bin/ledger healthcheck` | `/usr/local/bin/gateway healthcheck` | `/usr/local/bin/cockpit healthcheck` | `/usr/local/bin/github-collector healthcheck` |
| Must run before it | PostgreSQL and `migrate` | nothing | nothing | nothing |
| Is useful only with | PostgreSQL | ledger | ledger, collector | ledger |
| Instances | one or more | one or more | one or more | exactly one |
| Keeps data | in PostgreSQL | results that wait for the ledger | no | no |

All settings are [environment variables](settings.md). There is no configuration file. Only the gateway can use a volume, for the results it [holds](#when-the-ledger-is-unavailable). The images contain only the program and no shell, run as the user 65532, which is not root, and also start with a read-only file system and without Linux capabilities.

### Health

Ledger, gateway and cockpit answer two addresses without a sign-in. Any success status is good.

| Address | Ledger | Gateway and cockpit |
| --- | --- | --- |
| `/healthz` | The process runs. | The process runs. |
| `/readyz` | The database is reachable and has the tables this version needs, otherwise `503`. | The process runs. An unreachable ledger is not reported here. |

Use `/healthz` to decide about a restart and `/readyz` to decide about traffic. Never restart the ledger because of `/readyz`: that does not repair a database.

The health command asks `/readyz` inside its own container, waits at most two seconds and ends with 0 or 1. It is for runtimes that check with a command. The images declare no health check themselves. It proves nothing about the way from outside, so check that once.

The collector has no address, only the command `/usr/local/bin/github-collector healthcheck`. It fails when a scope has not reached the ledger for three intervals plus one hour, by default 75 minutes. Raise an alert then instead of restarting: a restart does not repair a token.

Ledger, gateway and cockpit may start in any order. When the ledger is not ready yet, the gateway logs the warning `ledger not ready at start` and the cockpit `ledger is not ready`. Both work as soon as the ledger does, and open pages of the cockpit load by themselves.

### Several instances

- **Ledger:** All instances share the database. Each opens up to ten connections; plan the connection limit of PostgreSQL accordingly.
- **Gateway:** Every instance needs the same settings. The rate limit counts per instance, and each instance holds its own results while the ledger is unavailable, so each needs a directory of its own.
- **Cockpit:** Every instance needs the same `COCKPIT_COOKIE_KEY`. Sessions live in the browser, so requests may go to any instance.
- **Collector:** Instances do not coordinate. A second one repeats every request to GitHub and gains nothing. A short outage does no harm: stored access is valid for 24 hours, and the cockpit reports an outdated repository list only after one hour.

### When the ledger is unavailable

The gateway holds results while the ledger does not take them, and passes them on in the order they arrived. With [`GATEWAY_BUFFER_DIRECTORY`](settings.md#gateway) on a volume they also survive a restart of the gateway.

- **Held:** the results of runs, and what a push reports about its commits.
- **Not held:** registrations, releases and deployments. They fail at once. The command line repeats them for `retry_seconds`, otherwise their workflow has to run again.
- **Limits:** 64 MiB and one hour for each instance, see [Settings](settings.md#gateway). The Compose files set twelve hours. When the space is full, the gateway refuses new results with `503`.
- **Lost:** without a directory, what an instance still holds when it ends. Do not restart such a gateway while the ledger is unavailable.

The gateway answers `202` for a result it holds.

### Stop

All services stop on `SIGTERM`. Ledger and gateway finish running requests, the cockpit waits at most ten seconds for them. The gateway then tries for up to five seconds to pass on the results it holds. Give it 40 seconds before you force an end, and the others 30.

## The network

| From | To | Why |
| --- | --- | --- |
| Developers, agents, CI | Gateway, through the proxy | Send results |
| Browsers | Cockpit, through the proxy | Read |
| Gateway, cockpit, collector | Ledger, port 8080 | Write and read |
| Ledger and `migrate` | PostgreSQL | Store |
| Gateway | `token.actions.githubusercontent.com`, 443 | GitHub's public keys, only when you [admit CI](admit-senders.md#ci-with-github-oidc) |
| Cockpit | `github.com` and `api.github.com`, 443 | Sign-in |
| Collector | `api.github.com`, 443 | Repositories and access |

Gateway, cockpit and collector reach GitHub through an outbound proxy when `HTTPS_PROXY` is set. They always reach the ledger directly.

Only github.com is supported, not GitHub Enterprise Server.

## Trust boundaries

**The ledger has no authentication of its own.** Whoever reaches its port can write facts and read everything. It relies on the network: only gateway, cockpit and collector may reach it, and only the ledger the database. Never publish its port.

**Gateway and cockpit are made for the internet**, behind a reverse proxy or load balancer that you provide. The proxy

- terminates HTTPS; the services themselves speak HTTP;
- gives each of the two a host name of its own, because neither works below a path such as `/cockpit`;
- passes request headers on unchanged, `Authorization` to the gateway and `Sec-Fetch-Site` to the cockpit among them;
- lets requests of 1 MiB and 30 seconds through.

If all senders and readers are in your own network, neither has to be reachable from outside. Workflows on GitHub's own runners are outside.

**What a result proves** depends on how its sender was admitted, see [Admit senders](admit-senders.md).

## What is stored where

Variables hold what an operator decides: addresses, secrets, who may send, which GitHub accounts are read. A change takes effect when the container is replaced. Everything else is in the database and is changed by others:

| In the database | Who changes it, and where |
| --- | --- |
| Runs, pushes, releases and deployments | Senders, through the gateway |
| Registered rules, Rule Sets, policies and deployment targets | The CI of the repository that owns them, with `please register` |
| Which policies apply to an organization | Its owners on GitHub, in the cockpit under **Policies** |
| Monitoring mode of a repository | Its administrators on GitHub, on its page in the cockpit |
| Repositories, newest commits, collaborators, organization owners, custom properties | The collector, from GitHub |
| Histories and daily states | The ledger itself |

There is no list of users and no administrator account. People get their rights from GitHub, see [Who gets access](connect-github.md#who-gets-access). Of people, the database holds the numeric GitHub IDs of collaborators with their permission, and the display name of whoever changes a binding or a monitoring mode.

The ledger never deletes anything on its own. Plan for a database that grows with every run.
