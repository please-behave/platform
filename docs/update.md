# Update

You always update from one [platform state](platform-states.md) to a later one: all four services, then the command lines that report to them.

- An update from the directly preceding state is tested. The gateway keeps accepting results during it.
- You may skip states, but never a **stop**: a state that has to run completely before you install a later one. Its release notes and `stop` in its `platform.json` say so.
- Versions of two states work together only during an update, in the order below.

## Before you update

1. Read the release notes of every state on the way.
2. Load `images.env` of the new state, as in [Install](install.md#1-prepare).
3. Ask the new ledger what it would change in the database. This changes nothing:

   ```sh
   docker run --rm -e LEDGER_DATABASE_URL "$LEDGER_IMAGE" migrate --check; echo "exit $?"
   ```

   | Exit code | Meaning |
   | --- | --- |
   | 0 | Nothing to change. |
   | 10 | Changes are pending. The old ledger can keep running during them. |
   | 11 | A change removes something. Each line with `"contracting":true` names an `oldest_running_release`. If your ledger is that version or newer, it can keep running. If it is older, first update to that version, or stop all ledger instances before `migrate`. |
   | 1 | The check failed. The message says why. |

4. [Back up the database](backup.md).

## Update

Order: **ledger, gateway, collector, cockpit, command lines.** For each step, wait for the check before you go on.

1. Run the new ledger image once with `migrate`, as a job of its own. If it fails, stop here: nothing has been replaced and the old ledger continues to work.
2. Start one new ledger next to the old ones. Send traffic to it when `/readyz` succeeds.
3. Stop one old ledger with `SIGTERM`. It finishes its requests. Repeat steps 2 and 3 for the others.
4. Check that the last line about buffering in the log of each gateway is `buffering ended`, or that there is none. Otherwise it still [holds results](how-it-runs.md#when-the-ledger-is-unavailable), which a replacement can lose.
5. Replace gateway, collector and cockpit in the same way. The collector may stop and start again.
6. Update the command line in repositories and workflows when it is outside the range of the state.

Do not let the runtime replace the ledger before `migrate` has succeeded. Otherwise, when the migration fails, no ledger is left. In a runtime that updates everything at once, make `migrate` a separate job before it.

An old ledger reports itself ready even when a migration has removed something it uses. `/readyz` does not warn you; the check above does.

After the update, the new ledger can fill in histories in the background. Until its log says `the backfill is complete`, numbers for past days can be too low. A restart does no harm.

**Check:** Open the cockpit, and let one CI job run. Both sides work with the new versions.

## When a migration fails

| Message | What to do |
| --- | --- |
| `canceling statement due to lock timeout` | A table was in use for more than a second. Run `migrate` again. |
| `run the migrate subcommand of ledger 2 first` | See [Before the first state](#before-the-first-state). |
| `was previously applied but is missing`, `the database has migrations this build does not know` | The database is newer than this ledger. Use the version that changed it, or a later one. |

A migration that builds an index waits without a limit for older transactions. If `migrate` seems to hang, look for a long transaction in the database.

## Way back

| Situation | Way back |
| --- | --- |
| `migrate` failed | Nothing was replaced. Fix the cause and repeat. |
| The new versions misbehave, and the check before the update allowed the old ledger to keep running | Start the old images again, without `migrate`, in the opposite order: cockpit, collector, gateway, ledger. |
| The check did not allow it | Wait for a fix, or [restore the backup](backup.md#restore) and start the old state. Results since the backup are lost. |

Never run `migrate` of the old version on the way back. It refuses a newer database.

## PostgreSQL

A new major version of PostgreSQL cannot read the files of the old one. Managed services offer an upgrade for this. Otherwise dump the database, start the new version empty and restore. Do this on its own, never together with an update to another state.

## Before the first state

This section is for installations that began with single versions, before there were states.

| Ledger you run | Way |
| --- | --- |
| Before 1.19.1 | Run `migrate` of 1.19.0 first. Later versions no longer fill the tables of the latest runs, releases and deployments, and leave them empty without an error. |
| 1.x | Replace every instance with 2.0.0. Run `migrate` of 2.0.0 again after the last 1.x instance has stopped, because it may have registered a policy in the meantime. Then continue with the next line. |
| 2.0.0 | Replace the cockpit with 1.29.0, because an older one cannot read a policy from ledger 3. Then either update the ledger to 3.0.0 and from there to the state, both without an interruption. Or stop all instances of 2.0.0, run `migrate` of the state and start its ledger. |

Do not let 2.0.0 run while a version after 3.0.0 migrates. It keeps reporting itself ready, but answers results of CI and what the collector delivers with status `500`.

Version 3 refuses to migrate while a policy from 1.x has not been carried over. The old ledger keeps working, and `migrate` of 2.0.0 repairs it.
