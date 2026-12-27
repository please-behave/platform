# Working on the platform

- This repository describes operation; [`docs`](https://github.com/please-behave/docs) describes usage.
- The edge and platform Compose files differ only in their first line and their images.
- An update is the exchange of the image tags and nothing else
  ([DEC-0006](why/decisions/DEC-0006.yaml)). Never document or require another step within a major version.
- Image tags and published versions never change and are never deleted
  ([DEC-0005](why/decisions/DEC-0005.yaml)).
- The tests of the interfaces need a GitHub workflow for the identity of the job. After a change to `tests/`,
  `compose/` or the test workflows, read the result of the workflow **Interfaces** for the pushed commit.
- Only a maintainer starts the workflow **Release** by hand.
- Renovate owns the images in both Compose files and `tested` in `state/cli.json`.
