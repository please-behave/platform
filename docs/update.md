# Update

An update means: put the tags of the new [platform version](versions.md) in place of the old ones and let your runtime exchange the containers. [Renovate or Dependabot](automatic-updates.md) can propose it.

Within a major version you can go from any version straight to any later one.

## Before you update

1. Read the release notes. For a new major version, see [below](#a-new-major-version).
2. [Back up the database](backup.md).

## Update

Exchange all four images. With the [Compose file](compose.md):

```sh
docker compose pull
docker compose up -d
```

In another runtime, run the new ledger image once with `migrate` before the new ledger starts, for example as a job or an init container. Everything else may start in any order.

What happens meanwhile:

- `migrate` changes the database. The ledger is away for that time, usually seconds, and longer when a large table changes. The cockpit shows no data then.
- The gateway [keeps the results](how-it-runs.md#when-the-ledger-is-unavailable) that arrive and passes them on afterwards.
- A single gateway is itself away for a few seconds while it is exchanged. Let senders bridge that with `retry_seconds = 60` in the section `[publish]` of their configuration. With several gateways behind a proxy, exchange them one after the other.
- Registrations, releases and deployments are not kept by the gateway. Without `retry_seconds` their workflow has to run again when it hits this time.
- Afterwards the ledger can fill in histories in the background. Until its log says `the backfill is complete`, numbers for past days can be too low. Wait for it before the next update.

**Check:** Open the cockpit, and let one CI job run.

## A new major version

First install the last version of your current major version and wait until its background work has ended, see above. Then do what the release notes of the new version say, and update. This is the only case in which a version must not be skipped.

## When a migration fails

The new ledger does not start. The gateway keeps the results for up to twelve hours, so repair the cause and update again:

| Message | What to do |
| --- | --- |
| `canceling statement due to lock timeout` | Something else used a table for longer than a minute. Look for a long transaction in the database, then run it again. |
| `was previously applied but is missing`, `the database has migrations this build does not know` | The database is newer than this ledger. Use the version that changed it, or a later one. |

A migration that builds an index waits without a limit for older transactions. If `migrate` seems to hang, look for a long transaction in the database.

If you cannot repair it soon, take the way back.

## Way back

The release notes say whether you can go back from a version to the one before.

| Situation | Way back |
| --- | --- |
| The way back is open, or `migrate` failed | Put the old tags in place and start the old images **without** `migrate`. Compose: `docker compose up -d --no-deps ledger gateway github-collector cockpit`. |
| It is not | Wait for a repaired version, or [restore the backup](backup.md#restore) and start the old version. Results since the backup are lost. |

An old `migrate` refuses a newer database, so never run it on the way back. Later you can update again as usual.

## PostgreSQL

A new major version of PostgreSQL cannot read the files of the old one. Managed services offer an upgrade for this. Otherwise dump the database, start the new version empty and restore. Do this on its own, never together with an update of the platform.
