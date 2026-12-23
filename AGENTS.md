# Working on the platform

- This repository describes operation; [`docs`](https://github.com/please-behave/docs) describes usage.
- The edge and platform Compose files differ only in their images.
- Never document `docker compose up -d` alone as an update: a failing migration then causes an outage.
- Before you change `tests/` or the update path, run `tests/compatibility.sh`. It needs Docker and the
  images that `sh tests/compatibility.sh --images` lists.
- Only a maintainer promotes, through `promote.yml`.
- Renovate owns the edge versions. `tests/previous.env` and the defaults of `compose.platform.yaml`
  change only through an adopted state.
