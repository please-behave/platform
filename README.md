# Platform

[![license](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-3949ab.svg)](https://polyformproject.org/licenses/noncommercial/1.0.0/)

This repository describes how to operate Please Behave: which versions of ledger, gateway, cockpit, GitHub collector and CLI belong together, and how to update them. How to use Please Behave is in the [documentation](https://github.com/please-behave/docs).

> The operating model is a proposal. No platform state has been released and the image tag `platform` does not exist yet.

- [`concept.md`](concept.md) holds the proposal and its open decisions.
- [`compose/compose.edge.yaml`](compose/compose.edge.yaml) runs the newest releases, [`compose/compose.platform.yaml`](compose/compose.platform.yaml) the versions of a platform state. Both name the settings they require.
- [`tests/compatibility.sh`](tests/compatibility.sh) updates a filled installation from the [previous versions](tests/previous.env) to edge. It needs the images, and the variables `PLEASE_OLDEST` and `PLEASE_NEWEST` with the paths of two CLI executables.

Run `mise install` and `please sync --yes` once. Check the Compose files without starting anything:

```sh
sh tests/compatibility.sh --config-only
```
