# Publish a platform state

For maintainers of this repository. No state has been published yet, and the workflow has never run.

## Prepare once

Only a maintainer can change these settings, and each has to be done before the first state.

1. **Package access.** In the settings of each of the packages `ledger`, `gateway`, `cockpit` and `github-collector`, open "Manage Actions access", add this repository and give it the role *Write*. The workflow moves the image tag with the token of its own run and needs no personal token. *Write* allows it to overwrite any tag of these packages, but not to delete a package or to change permissions.
2. **Immutable releases.** Enable them in the settings of this repository. Without them, a published state can still be changed.
3. **Pull requests.** Under "Actions", "General", allow GitHub Actions to create pull requests. The workflow proposes each new state as the previous one of the compatibility test.
4. **Visibility.** Make this repository public, with 3 to 10 topics. Until then operators can read neither the releases nor the manifest.
5. **Renovate.** Enable it for this repository, or edge stays as it is.

## Publish

1. Run the edge versions of a commit on `main` in a real installation.
2. Check `stop` in [`state/settings.json`](../state/settings.json) at that commit, see [DEC-0003](../why/decisions/DEC-0003.yaml).
3. Start the workflow **Promote** on `main` with that commit. `dry_run` is on: the job summary shows the manifest, the release notes and the tag changes.
4. Start it again with `dry_run` off.
5. Merge the pull request that it opens. It makes the state the previous one of the compatibility test and the default of `compose.platform.yaml`, and sets `stop` back. Checks do not start by themselves on a pull request of the workflow; close and reopen it to run them.
6. After the first state, remove the notices that none has been released from the README and from `docs/`.

The workflow refuses a commit that is not on `main`, has no successful compatibility test, or is older than the newest state.

## When it fails

The release comes first, then the image tags follow one by one. If a tag cannot be moved, the run fails and names the images that already carry the new state. Start the workflow again for the same commit: it completes the tags and creates no second release.

A published state cannot be corrected. Publish the next one instead.
