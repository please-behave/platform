# Versions

Ledger, gateway, collector and cockpit are released one by one. A **platform version** says which of their versions belong together: four images that were tested with each other. It is a [release](https://github.com/please-behave/platform/releases) of this repository with a number such as `1.2.0`, and each of the four images carries the tag `1.2.0-platform`.

These tags never change. You can stay on a version as long as you like and install it again later. Always take all four images from one platform version, and never mix them with the tags of the components, such as `v4.2.0`.

A new version appears at night from Sunday to Monday when at least one component has changed, and now and then in between.

## What the number says

| Change | Meaning |
| --- | --- |
| `1.2.0` to `1.2.1` or `1.3.0` | Fixes or new functions. Exchange the tags, nothing else is needed. |
| `1.3.0` to `2.0.0` | You have to do something, or something you use has changed. Read the release notes, and [install the last `1.x` first](update.md#a-new-major-version). |

The number rises like the component that changed the most since the version before.

## What a release contains

| File | Use |
| --- | --- |
| `compose.yaml` | The [Compose file](compose.md) with the images of this version. |
| `platform.json` | The same for programs: version and digest of each image, oldest command line, oldest PostgreSQL, required settings. |

The guide for an older version is in its Git tag, for example `v1.2.0`.

## CLI

The command line is not part of a platform version, because it is installed where developers and workflows are. This list grows here, not in the releases:

| Platform | Command line from | Up to |
| --- | --- | --- |
| 1.0.0 and later | 4.9.0 | no limit known |

Without a limit, every later command line works. The newest one is tested against the published platform versions before this repository names it as tested in [`cli.json`](../state/cli.json).

## Withdrawn versions

None. A version with a serious defect gets the word "withdrawn" in its title and a line here. Its images stay, and a repaired version follows.

## Edge

[`compose.edge.yaml`](../compose/compose.edge.yaml) names the newest releases of the components that passed the tests together. It is meant for [trying out](try-it.md): it changes at any time, and nobody tests the way from one edge to the next.

## What is tested

Before each version, the real images run together in Docker Compose: the command line reports, the collector reads repositories, people sign in, the cockpit shows every view, and older installations are updated while results arrive. GitHub is replaced by a stand-in. Large databases and other runtimes are not covered.
