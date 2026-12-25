# Platform

[![license](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-3949ab.svg)](https://polyformproject.org/licenses/noncommercial/1.0.0/)

This is the operation guide of Please Behave. It is for people who run the server side: four container images and a PostgreSQL database. It works for every container runtime. What Please Behave does and how to use it is in the [documentation](https://please-behave.github.io/docs/).

> **No platform state has been published yet.** The release `platform-1`, its `images.env` and the image tag `platform` do not exist so far. Until they do, take the image references from [`compose.edge.yaml`](compose/compose.edge.yaml) wherever a page tells you to take them from a state.

## Read this guide

| You want to | Page |
| --- | --- |
| See it running on your own machine | [Try it](docs/try-it.md) |
| Understand the parts and who talks to whom | [How it runs](docs/how-it-runs.md) |
| Set up an installation that others use | [Install](docs/install.md) |
| Look up a variable, create or rotate a secret | [Settings](docs/settings.md) |
| Let people sign in and fill the list of repositories | [Connect GitHub](docs/connect-github.md) |
| Decide who may send results | [Admit senders](docs/admit-senders.md) |
| Install newer versions | [Update](docs/update.md) |
| Keep the data safe | [Backup](docs/backup.md) |
| Find out why something does not work | [Logs and troubleshooting](docs/logs-and-troubleshooting.md) |
| Know which versions belong together | [Platform states](docs/platform-states.md) |
| Use the Compose files of this repository | [Docker Compose](docs/compose.md) |

For a first installation, read [How it runs](docs/how-it-runs.md) and then follow [Install](docs/install.md). It leads to the other pages when you need them.

## Maintain this repository

This part is for maintainers. You do not need it to operate Please Behave.

- [Publish a platform state](docs/publish.md)
- [Why](why/README.md): the decisions and requirements behind the platform.

Run `mise install` and `please sync --yes` once. Check the Compose files without starting anything:

```sh
sh tests/compatibility.sh --config-only
```

[`tests/compatibility.sh`](tests/compatibility.sh) updates an installation with data from the [previous versions](tests/previous.env) to [edge](compose/compose.edge.yaml). It needs Docker, the images that `sh tests/compatibility.sh --images` lists, and two CLI executables from the [supported range](state/settings.json):

```sh
PLEASE_OLDEST=path/to/oldest/please PLEASE_NEWEST=path/to/newest/please sh tests/compatibility.sh
```
