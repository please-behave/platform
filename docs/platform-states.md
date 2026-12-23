# Platform states

> No platform state has been released yet. This page describes what a state will contain. Until the first one exists, only edge can be run.

A platform state is a set of versions of ledger, gateway, GitHub collector and cockpit that have been tested together, with the range of CLI versions that report to them. Each state is a release of this repository named `platform-1`, `platform-2` and so on, and never changes after its publication ([DEC-0001](../why/decisions/DEC-0001.yaml)).

## Contents of a release

| Asset | Use |
| --- | --- |
| `platform.json` | The manifest: versions and digests of the images, CLI range, API versions, PostgreSQL major version, last ledger migration and whether the state is a stop. Its [schema](../state/platform.schema.json) explains each field. |
| `images.env` | The same images as variables for [`compose.platform.yaml`](../compose/compose.platform.yaml). |

The image tag `platform` will point at the images of the newest state. It is a convenience: the tags of four images cannot move at the same moment, so a pull during a publication can mix two states. To run exactly one state, also an older one, use its `images.env`:

```sh
export COMPOSE_FILE=compose.platform.yaml COMPOSE_ENV_FILES=settings.env,images.env
docker compose run --rm migrate && docker compose up -d
```

`settings.env` stands for your own file with the settings that the Compose file requires.

## Edge

[`compose.edge.yaml`](../compose/compose.edge.yaml) names the newest component releases that passed the [compatibility test](../tests/compatibility.sh). Edge is where a state is tried, not a version to depend on.

The test starts the [previous versions](../tests/previous.env), stores reports and a bound policy, restores a backup, migrates while the old ledger serves, exchanges the ledger without refusing a report and reads everything through the cockpit. It uses the oldest and the newest CLI of the [supported range](../state/settings.json). It does not cover sign-in at GitHub, GitHub OIDC, reads of the collector, large databases and orchestrators.

## CLI

The CLI has no platform tag, because it is installed where developers and CI work. Any version within the range of a state may report to it. Versions outside are untested.

## Create the manifest

```sh
python3 .github/scripts/platform_state.py 1 build
```

This writes `platform.json` and `images.env` for the current edge versions to the folder `build`. It reads the API versions and the last migration from the component releases with the GitHub CLI. The CLI range and `stop` come from [`state/settings.json`](../state/settings.json). Set `stop` as [DEC-0003](../why/decisions/DEC-0003.yaml) describes. [Publish a platform state](publish.md) describes what maintainers do.
