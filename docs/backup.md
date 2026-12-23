# Backup

Only the ledger's database holds data. Gateway, collector and cockpit keep none. Keep your settings, above all the cookie key and the sender keys, in a safe place of their own.

## Back up

Dump the database every day and directly before each `migrate`:

```sh
docker compose exec -T postgres pg_dump -U ledger -Fc ledger > ledger.dump
```

The dump is consistent while the ledger serves. Store it on another machine.

## Check the backup

A backup counts only once it has been restored. Do this regularly:

```sh
docker compose exec -T postgres createdb -U ledger check
docker compose exec -T postgres pg_restore -U ledger -d check --exit-on-error < ledger.dump
docker compose exec -T postgres psql -U ledger -d check -Atc 'select count(*) from attestations'
docker compose exec -T postgres dropdb -U ledger check
```

## Restore

1. Stop everything that uses the database: `docker compose stop ledger gateway github-collector cockpit`.
2. Restore into a new database and exchange the two. The old one stays until you delete it.

   ```sh
   docker compose exec -T postgres createdb -U ledger restored
   docker compose exec -T postgres pg_restore -U ledger -d restored --exit-on-error < ledger.dump
   docker compose exec -T postgres psql -U ledger -d postgres -c 'alter database ledger rename to broken' -c 'alter database restored rename to ledger'
   ```

3. Start the versions that belong to the dump, without `migrate`: `docker compose up -d --no-deps ledger gateway github-collector cockpit`.

Reports, releases and deployments since the dump are lost. Repeat the CI runs that matter; the collector delivers inventory and access again by itself.

When losing up to a day is too much, archive the write-ahead log continuously as the PostgreSQL manual describes.
