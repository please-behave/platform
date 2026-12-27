# Publish a platform version

This page is for maintainers of this repository. To operate Please Behave, you do not need it.

The workflow **Release** does everything. It runs every Monday at 02:17 (Berlin), takes the newest release of each component, [tests](versions.md#what-is-tested) them together, sets the four image tags and publishes the release. When no component changed, it ends without a version. GitHub sends a mail when it fails.

## Start it by hand

Choose **Run workflow** on `main`. Without inputs it does the same as on Monday.

| Input | Use |
| --- | --- |
| `dry_run` | Do everything except publishing. The summary shows the version, its notes and its tags. |
| `versions` | Hold components back, for example `ledger=4.2.0`, down to the versions of the last platform version. |
| `at_least` | Publish without a new component, for example after a correction of the Compose file, or raise the number further. |

## When it fails

| What is red | What to do |
| --- | --- |
| "Compose the version" | The summary names the reason. |
| One test, and the reason is outside, such as the registry | "Re-run failed jobs". The other tests keep their result. |
| One test, because a component is broken | Release a repaired component and start a new run. Until then, hold it back with `versions`. |
| One test, because the test is wrong | Correct it on `main` and start a **new** run. A repeated one uses the old test. |
| "Publish the version" | "Re-run failed jobs", or wait for the next run. Both finish the same version. |

A version that is not finished exists as a draft. The next run finishes it before anything else and takes no inputs meanwhile. If its images turn out to be broken, delete the draft: the following version skips the number.

Never delete a published version, its Git tag or an image tag.

## Withdraw a version

1. Mark the release as a pre-release, add "(withdrawn, use X.Y.Z)" to its title and the reason to its notes. Updates are then no longer tested from it.
2. Add a line to [Withdrawn versions](versions.md#withdrawn-versions), and let the [preset](../renovate/operators.json) skip it with `allowedVersions`.
3. Add the broken component to [`blocked.json`](../state/blocked.json), for example `["ledger 4.3.0"]`, so that no run takes it again.
4. Release a repaired component and start the workflow.

## When a new CLI breaks something

Renovate proposes each new CLI in [`cli.json`](../state/cli.json), and the workflow **Interfaces** lets it report to the published platform versions. When one fails although the change is intended, add a limit to `cli.json` and to the [table](versions.md#cli):

```json
{ "minimum": "4.9.0", "tested": "5.0.0", "limits": [{ "platform": "1.3.0", "before": "5.0.0" }] }
```

It says: platform versions up to 1.3.0 work with a CLI before 5.0.0.

## Try versions without publishing

The workflow **Interfaces** runs the same tests for any versions. `versions` and `update_from` take component versions such as `ledger=4.1.0`; components you leave out are the newest.

## Prepare once

1. **Package access.** In the settings of each of the packages `ledger`, `gateway`, `cockpit` and `github-collector`, open "Manage Actions access", add this repository and give it the role *Write*.
2. **Immutable releases.** Enable them in the settings of this repository.
