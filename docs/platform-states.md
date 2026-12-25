# Platform states

Ledger, gateway, collector and cockpit are released one by one. A **platform state** says which of their versions belong together. It is a set of four images that were tested with each other, and the range of command line versions that may report to them.

Each state is a [release](https://github.com/please-behave/platform/releases) of this repository, named `platform-1`, `platform-2` and so on. It never changes after its publication ([DEC-0001](../why/decisions/DEC-0001.yaml)).

This guide always describes the newest state. Where a state changed how something works, a note "from platform-N" says how it was before and how it is now.

## What a release contains

| File | Use |
| --- | --- |
| Release notes | What to do before the update, and the versions. |
| `images.env` | The four images by digest, as `LEDGER_IMAGE`, `GATEWAY_IMAGE`, `COCKPIT_IMAGE` and `GITHUB_COLLECTOR_IMAGE`. The commands of this guide and [`compose.platform.yaml`](../compose/compose.platform.yaml) use these names. |
| `platform.json` | The same for programs: versions and digests, command line range, API versions, PostgreSQL version of the test, last migration, and whether the state is a [stop](update.md). Its [schema](../state/platform.schema.json) explains each field. |

Use the digests of `images.env`. The images of the newest state also carry the tag `platform`, but it is only a convenience: four tags cannot move in the same moment, so a download during a publication can mix two states.

## The command line

The command line has no such tag, because it is installed where developers and workflows are. Every version within the range of your state may report to it. Others are untested.

## Edge

[`compose.edge.yaml`](../compose/compose.edge.yaml) names the newest releases of the components that passed the [compatibility test](../tests/compatibility.sh) together. A state is made from it. Edge is meant for [trying out](try-it.md), because it changes at any time.

The test starts the [previous versions](../tests/previous.env) and stores runs and a policy, restores a backup, migrates while the old ledger works, exchanges the ledger without refusing a run and reads everything through the cockpit. It uses the oldest and the newest command line of the [supported range](../state/settings.json).

It does not cover the sign-in at GitHub, GitHub OIDC, the reading of the collector at GitHub, what the collector delivers to the old ledger after the migration, large databases, and runtimes other than Docker Compose.
