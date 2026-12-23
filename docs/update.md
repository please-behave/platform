# Update

> No platform state has been released yet. The promise below applies from the first state on. For an installation with single component versions, see [Before the first state](#before-the-first-state).

## What is supported

- An update from the directly preceding state is tested and needs no downtime.
- You may skip states, but never a **stop**: a state that must run completely before a later one is installed. `stop` in the manifest marks it.
- Ledger, gateway, collector and cockpit belong to one state. Mixed versions are supported only during an update, in the order below.

## Before you update

1. Read the release notes of every state you pass.
2. Compare the last migration of your database with `ledger_migration` in the manifest. When they differ, a migration is pending:

   ```sh
   docker compose exec postgres psql -U ledger -d ledger -Atc 'select max(version) from _sqlx_migrations'
   ```

3. [Back up the database](backup.md).

## Compose

```sh
docker compose pull
docker compose run --rm migrate && docker compose up -d
```

`migrate` runs while the old ledger keeps serving. If it fails, nothing has been replaced. Afterwards Compose replaces the services, and each is away for about a second.

**Never update with `docker compose up -d` alone.** It runs `migrate` too, but removes the old ledger first: when the migration fails, no ledger runs.

## Several instances

Order: ledger, gateway, collector, cockpit, and the CLI last. A way back goes in the opposite order.

1. Run `ledger migrate` of the new version once, as a job of its own. Stop if it fails.
2. Start one new ledger next to the old ones. Send traffic to it when `/readyz` succeeds.
3. Stop one old ledger with `SIGTERM`; it finishes its requests. Repeat steps 2 and 3 for the others.
4. Replace gateway, collector and cockpit in the same way.

With Compose, step 2 is `docker compose up -d --no-deps --no-recreate --scale ledger=2 ledger`. Compose cannot wait for `/readyz`, so check it yourself. Gateway and cockpit publish a port of the host and need a reverse proxy in front before two instances can run.

An old ledger stays ready even when a migration has removed something it uses. `/readyz` does not tell you that an old instance is too old.

## When a migration fails

| Message | What to do |
| --- | --- |
| `canceling statement due to lock timeout` | A table was in use for more than a second. Run `migrate` again. |
| `run the migrate subcommand of ledger 2 first` | See [Before the first state](#before-the-first-state). |
| `was previously applied but is missing` | The database is newer than this ledger. Use the version that migrated it, or a later one. |

A migration that builds an index waits for older transactions without a limit. If `migrate` seems to hang, look for a long transaction in the database.

## Way back

| Situation | Way back |
| --- | --- |
| `migrate` failed | Nothing was replaced. Fix the cause and repeat. |
| The new versions misbehave and the previous ledger can use the schema | Start the previous images without `migrate`: `docker compose up -d --no-deps ledger gateway github-collector cockpit`. |
| A migration removed something the previous ledger uses | Wait for a fix, or [restore the backup](backup.md#restore) and start the previous state. Reports since the backup are lost. |

`--no-deps` is necessary: `migrate` of an older version refuses a newer schema, and Compose would then start no ledger. Leave out `github-collector` if you do not run it.

## PostgreSQL

A new PostgreSQL major version cannot read the files of the old one. Dump the database, start the new version with an empty volume and restore. This is an operation of its own, never part of an update to another state.

## Before the first state

| Ledger you run | Way |
| --- | --- |
| Before 1.19.1 | Run `migrate` of 1.19.0 first. Later versions no longer fill the tables of the latest reports, releases and deployments, and leave them empty without an error. |
| 1.x | Replace every instance with 2.0.0. Run `migrate` of 2.0.0 again after the last 1.x instance has stopped, because it may have registered a policy in the meantime. Then go to 3.0.0. |
| 2.0.0 | Replace the cockpit with 1.29.0 before the ledger goes to 3.0.0, because an older cockpit cannot read a policy from it. |

Version 3.0.0 refuses to migrate while a policy from 1.x has not been carried over. The old ledger keeps working, and `migrate` of 2.0.0 repairs it.
