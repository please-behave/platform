# Platform

[![license](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-3949ab.svg)](https://polyformproject.org/licenses/noncommercial/1.0.0/)

This repository describes how to operate Please Behave: which versions of ledger, gateway, cockpit, GitHub collector and CLI belong together, and how to update them. How to use Please Behave is in the [documentation](https://github.com/please-behave/docs).

> No platform state has been released yet, and the image tag `platform` does not exist.

- [Platform states](docs/platform-states.md): what a state contains, and what edge is.
- [Update](docs/update.md): order, migration, stops and the way back.
- [Backup](docs/backup.md): back up and restore the database.
- [Publish a platform state](docs/publish.md): for maintainers of this repository.
- [Why](why/README.md): the decisions and requirements behind it.

## Work on this repository

Run `mise install` and `please sync --yes` once. Check the Compose files without starting anything:

```sh
sh tests/compatibility.sh --config-only
```

[`tests/compatibility.sh`](tests/compatibility.sh) updates an installation with data from the [previous versions](tests/previous.env) to [edge](compose/compose.edge.yaml). It needs Docker, the images that `sh tests/compatibility.sh --images` lists, and two CLI executables from the [supported range](state/settings.json):

```sh
PLEASE_OLDEST=path/to/oldest/please PLEASE_NEWEST=path/to/newest/please sh tests/compatibility.sh
```
