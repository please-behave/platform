# Backup

Only the database of the ledger holds data. Gateway, collector and cockpit keep none. Keep a copy of your [settings and secrets](settings.md#create-and-rotate-secrets) in a safe place of its own; they are not in the database.

The commands use the tools of PostgreSQL, in the version of your server or later. `LEDGER_DATABASE_URL` is the URL of the ledger, `ADMIN_URL` the one of an administrator to the database `postgres` on the same server. For the Compose files, [Docker Compose](compose.md#back-up) has the same commands.

## Back up

Back up the database every day and directly before each `migrate`.

A managed PostgreSQL does this for you, and usually lets you return to any minute. Check how long it keeps backups, and create a snapshot by hand before an update.

Otherwise:

```sh
pg_dump "$LEDGER_DATABASE_URL" -Fc -f ledger.dump
```

The dump is consistent while the ledger works. Store it on another machine. When losing up to a day is too much, archive the write-ahead log continuously, as the [PostgreSQL manual](https://www.postgresql.org/docs/current/continuous-archiving.html) describes.

## Check the backup

A backup counts only once it has been restored. Do this regularly:

```sh
psql "$ADMIN_URL" -c 'create database ledger_check owner ledger'
pg_restore -d "$CHECK_URL" --exit-on-error ledger.dump
psql "$CHECK_URL" -Atc 'select count(*), max(received_at) from attestations'
psql "$ADMIN_URL" -c 'drop database ledger_check'
```

`CHECK_URL` is the URL of the ledger with the database `ledger_check`. The third command prints the number of runs and the time of the newest one.

## Restore

1. Stop ledger, gateway, collector and cockpit.
2. Restore into a new database and exchange the two. The old one stays until you delete it.

   ```sh
   psql "$ADMIN_URL" -c 'create database ledger_restored owner ledger'
   pg_restore -d "$RESTORED_URL" --exit-on-error ledger.dump
   psql "$ADMIN_URL" -c 'alter database ledger rename to ledger_broken'
   psql "$ADMIN_URL" -c 'alter database ledger_restored rename to ledger'
   ```

   With a managed service, restore into a new instance instead and change `LEDGER_DATABASE_URL`.
3. Start the versions that belong to the backup, without `migrate`: ledger first, then the others.

Everything that was sent since the backup is lost. Run the CI jobs that matter again. The collector delivers repositories and access by itself.
