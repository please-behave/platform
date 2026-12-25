# Publish a platform state

This page is for maintainers of this repository. To operate Please Behave, you do not need it.

## Prepare once

Only a maintainer can change these settings, and each has to be done before the first state.

1. **Package access.** In the settings of each of the packages `ledger`, `gateway`, `cockpit` and `github-collector`, open "Manage Actions access", add this repository and give it the role *Write*. The workflow moves the image tag with the token of its own run and needs no personal token. *Write* allows it to overwrite any tag of these packages, but not to delete a package or to change permissions.
2. **Immutable releases.** Enable them in the settings of this repository. Without them, a published state can still be changed.
3. **Renovate.** Enable it for this repository, or edge stays as it is.

## Publish

1. Run the edge versions of a commit on `main` in a real installation.
2. Check `stop` in [`state/settings.json`](../state/settings.json) at that commit, see [DEC-0003](../why/decisions/DEC-0003.yaml).
3. Start the workflow **Promote** on `main` with that commit. `dry_run` is on: the job summary shows the manifest, the release notes and the tag changes.
4. Start it again with `dry_run` off.
5. Open the link in the summary of the job "Propose the state as the previous one". It leads to the filled pull request form for the branch `adopt/platform-N` that the workflow pushed. Create the pull request and merge it. It makes the state the previous one of the compatibility test and the default of `compose.platform.yaml`, and sets `stop` back. According to the GitHub documentation, checks start as usual on a pull request that a person opens; this has not been tried here yet.
6. After the first state, delete the notice "No platform state has been published yet" from the [README](../README.md). It is the only place in the guide that needs it.
7. Where the state changes how something works, add a note "from platform-N" to the page in question.

The workflow refuses a commit that is not on `main`, has no successful compatibility test, or is older than the newest state.

## When it fails

The release comes first, then the image tags follow one by one. If a tag cannot be moved, the run fails and names the images that already carry the new state. Start the workflow again for the same commit: it completes the tags and creates no second release. As long as the state is not adopted, it also shows the link again, without a second branch.

A published state cannot be corrected. Publish the next one instead.

## Create the manifest by hand

```sh
python3 .github/scripts/platform_state.py 1 build
```

This writes `platform.json` and `images.env` for the current edge versions to the folder `build`. It reads the API versions and the last migration from the component releases with the GitHub CLI. The command line range and `stop` come from [`state/settings.json`](../state/settings.json). Set `stop` as [DEC-0003](../why/decisions/DEC-0003.yaml) describes.
