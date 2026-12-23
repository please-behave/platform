# Operating model

Status: proposal of 2026-12-23, checked in a local trial the same day. The [results](#trial-results) include two failures that changed this proposal.

## What a platform state is

**Recommendation.** A platform state is an immutable GitHub release of this repository, numbered `platform-1`, `platform-2` and so on. It carries one file, `platform.json`:

```json
{
  "state": 1,
  "images": {
    "ledger": { "version": "3.0.0", "digest": "sha256:..." },
    "gateway": { "version": "2.7.0", "digest": "sha256:..." },
    "cockpit": { "version": "1.29.0", "digest": "sha256:..." },
    "github-collector": { "version": "1.6.0", "digest": "sha256:..." }
  },
  "cli": { "from": "4.2.0", "to": "4.6.0" },
  "contracts": { "gateway-ingest": 3, "ledger-ingest": 3, "ledger-read": 11 },
  "postgres": 19,
  "ledger_migration": "20261229000000",
  "stop": true
}
```

A second asset, `images.env`, sets the same digests as `LEDGER_IMAGE` and so on for the Compose file. In the registry, the moving tag `platform` points at the images of the newest state. [Immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases) lock tag and assets, so a state stays what was tested.

The release is the truth and the tag a convenience: four image tags cannot move atomically, and a pull during a promotion can mix two states. For an exact or older state, use `images.env`.

**Alternative: Git tags in the component repositories.** The release tools would tolerate them, because Semantic Release only reads tags of its own format. But a Git tag names source, while operators run images; the set would be spread over four repositories with no place for the CLI range or update notes; and the workflow would need write access to the contents of all four.

**Edge** is `compose.edge.yaml` on `main`. Renovate proposes each component release, the compatibility test decides, and a passing update merges itself.

## Promotion and permissions

The workflow is started by hand with the commit of this repository whose edge versions run successfully in a real installation. Later, a schedule can start it. Draft:

```yaml
on:
  workflow_dispatch:
    inputs:
      commit: { description: Commit with the edge versions to promote, required: true }
permissions:
  contents: write   # the release in this repository
  packages: write   # the image tag
steps:
  # 1. check out the commit and require its successful compatibility test
  # 2. write platform.json and images.env, publish the release from a draft
  # 3. for each image, then compare the digests:
  #    docker buildx imagetools create --tag ghcr.io/please-behave/$name:platform ghcr.io/please-behave/$name@$digest
```

With an index as its only source, [`imagetools create`](https://docs.docker.com/reference/cli/docker/buildx/imagetools/create/) makes a carbon copy, so the digest and its attestations stay valid.

**The `GITHUB_TOKEN` is enough; no personal token is needed.** The container registry has permissions per package. In the settings of each of the four packages, "Manage Actions access" → "Add repository" gives this repository the role *Write* ([GitHub documentation](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility#ensuring-workflow-access-to-your-package)). *Write* cannot delete packages or change permissions. It can, however, overwrite any tag including `v3.0.0`, which is one more reason to pin digests. The documentation describes the grant but not this exact cross-repository push, so the first promotion has to confirm it.

## Migrations

**Recommendation: keep `ledger migrate` a step of its own and let the deployment run it automatically.** This is what ledger:DEC-0003, REQ-0001 and REQ-0004 require.

**Alternative: migrate on start.** It saves one container definition, and a lock already serializes concurrent runs. With several instances it costs more:

| | Own step | On start |
| --- | --- | --- |
| Migration fails | Update stops, all old instances serve | New instances crash in a loop |
| Database rights | Only the step may change the schema | Every instance may |
| Moment of a contracting migration | Chosen by the operator | Whenever an instance happens to restart |

**Compose, single instance:**

```sh
docker compose pull
docker compose run --rm migrate && docker compose up -d
```

1. The new `migrate` runs while the old ledger keeps serving. If it fails, nothing has been replaced.
2. Compose replaces ledger, gateway, collector and cockpit. Each is away for about a second.

`up -d` alone also runs `migrate`, but **removes the old ledger first**: when the migration fails, no ledger runs.

A migration that changes a table in use waits one second for the lock and then fails; run it again. Building an index waits for older transactions without a limit.

**Rolling deployment**, with an orchestrator or by hand as in `tests/compatibility.sh`:

1. Back up the database.
2. Run `migrate` of the new version once, as a job. Stop if it fails.
3. Start one new ledger next to the old ones. Route to it when `/readyz` succeeds, which requires every migration of its version.
4. Stop one old ledger with `SIGTERM`; it finishes its requests. Repeat 3 and 4.
5. Replace gateway, collector and cockpit in the same way.

In Compose, step 3 is `up -d --no-deps --no-recreate --scale ledger=2 ledger`. Gateway and cockpit publish a host port, so two instances need a reverse proxy in front.

Two gaps in the components: the images contain no command for a container health check, so Compose cannot wait for `/readyz`, and the cockpit has no graceful shutdown.

## Recognizing migrations and intermediate steps

Today this knowledge is in release notes and one error message. **Recommendation, in two stages:**

1. **Now:** each state names its last migration and whether it is a *stop*, a state that must be running completely before a later one is installed. Operators compare with `select max(version) from _sqlx_migrations`. The release notes start with "Before you update".
2. **Next:** `ledger migrate --check` in the ledger lists pending migrations without applying them, says whether one breaks the previous version, and signals the result in its exit code. This needs a marker for contracting migrations in the ledger.

**Alternative:** only the check command. It cannot name the stops that lie between two versions, so the manifest is needed anyway.

## Skipping versions

The rule "any version within a major version, never skip a major version" does not survive the actual ledger history:

| Update | Result |
| --- | --- |
| v1.19.1 or later → any later v1, or v2 | Works; tried from v1.34 to v2. The migrations add, widen or normalize. |
| v1 → v3 | Refused if policies are registered: v2 `migrate` must copy them first. Without policies it runs, but v1 instances that still serve then fail with 500 in the repository overview and in policy registration, although `/readyz` stays green. |
| Early v1 → v1.19.1 or later | **Allowed by the rule, but loses data in reads.** `migrate` of the releases up to v1.19.0 also filled the current-state tables; v1.19.1 removed that. From v1.8 straight to v1.41, the latest attestations, releases and deployments came back empty, without an error. Via v1.19.0 they were complete. |
| v2 → the release after v3.0.0 | **Allowed by the rule, but breaks a rolling update.** A migration already on `main` drops columns that v2 instances still write. With all instances stopped it works. |

One more trap: a policy that a v1 instance registers after v2 `migrate` is invisible to v2, and v3 refuses. Run v2 `migrate` again after the last v1 instance is gone.

**Recommendation.** The unit is the platform state, not the component version:

- An update from the directly preceding state is tested and works without downtime.
- States may be skipped, but never a stop.
- A state is a stop when it is the first that no longer uses a shape which a later migration will remove, or when its `migrate` does work that later versions do not repeat. The ledger must therefore announce a removal one release ahead.

`platform-1` with ledger v3.0.0 is a stop for installations with ledger v2, because of the migration above. **Alternative:** never skip a state. That is simpler to promise but forces needless steps on rare updaters.

## Order and allowed distance

**Order: ledger, gateway, collector, cockpit; the CLI last.** The ledger owns the contracts that the other three consume. A rollback goes the other way.

During an update, the new ledger must serve the *previous* gateway, collector and cockpit. Beyond that, no distance is supported: all four belong to one state. A real case shows why:

- Cockpit v1.28 reads a policy by `version`. Ledger v3 removed that parameter and answers 400.
- Cockpit v1.29 reads it by `registration`, which it can do since ledger v2.
- The only smooth path is ledger v2, cockpit v1.29, ledger v3. A breaking removal must therefore wait until the consumer has moved in an *earlier* state.

**Machine-readable today:** the producer side, `version` in each `api.yaml` at the release tag (ledger read 11, ledger ingest 3, gateway ingest 3). On the consumer side only the cockpit pins something, `LEDGER_SCHEMA_VERSION`, and it names 2.0.0 (read 10) although the cockpit works with read 11. Equal numbers are thus too strict, and unequal ones only a warning.

**Recommendation:** the test decides, and the contract versions explain a failure. Later, each consumer declares the range it supports, such as `ledger-read: 10-11`, and the promotion checks it. **Alternative:** rely on declared ranges alone; cheaper, but it proves nothing.

The **CLI** speaks only to the gateway. The range covers what the test covers, today 4.2.0 to 4.6.0. The documentation names 3.1.0 as minimum. Newer versions are untested.

## Compatibility test

`tests/compatibility.sh` covers in one run:

1. Start the previous state, report through a Git hook with the oldest CLI, read the report through the cockpit.
2. Back up the database, restore it into a second one, compare the number of attestations.
3. Migrate while the old ledger serves; it must stay ready and accept a report.
4. Add the new ledger, remove the old one. A probe reports five times a second until some seconds after that, and none may be refused.
5. Update the other components, report with the newest CLI, read old and new reports through the cockpit.

The cockpit read uses a session cookie made from the synthetic key, so no GitHub sign-in is needed. This ties the test to the cockpit's cookie format. Not covered: real GitHub sign-in and OIDC, collector reads from GitHub, policies, and migration time on large databases. Registering a policy before the update should come next, since both breaks above concerned policies.

### Trial results

The images are pinned in `compose.edge.yaml` and `tests/previous.env`. All data sets were tiny.

| Tried | Result |
| --- | --- |
| Compatibility test, ledger v2.0.0 to edge | Passed. 36 of 36 reports accepted during migration and exchange. |
| Hook report through gateway and ledger to the cockpit | Passed with CLI 4.2.0 and 4.6.0. **CLI 3.1.0 was not tried.** |
| Old ledger during a migration (v1.34 to v2, v2 to v3) | Every write and read succeeded. |
| v1.34 via v2 to v3 with a policy | Works, if no policy arrives on v1 after v2 `migrate`; otherwise v2 `migrate` has to run again. |
| v1.34 directly to v3 with a policy | **Refused**, v1 keeps working, and running v2 `migrate` and then v3 `migrate` repairs it. |
| The same through `docker compose up -d` | **Outage**: the old ledger was gone, the new one not started. |
| Plain `up -d`, v2 to v3 | Gateway answered 503 for about a second. |
| `up -d` with the older version after the update | **Fails** at `migrate`; with `--no-deps` the older ledger serves. |

The refusal names the remedy, "run the migrate subcommand of ledger 2 first", but repeats it three times with internal details, and does not say that v1 instances must be stopped before v3 runs. It should name the image version to use.

Not tried: large databases, orchestrators, two gateways or cockpits, and the column removal that follows v3.0.0, which is known from the ledger source only.

## Backup, restore and the way back

**Recommendation:** `pg_dump -Fc` daily and directly before each `migrate`, stored outside the database host, and regularly restored as a test. **Alternative:** continuous WAL archiving, which loses minutes instead of up to a day but needs more care.

After a failed update:

| Situation | Way back |
| --- | --- |
| `migrate` failed | Nothing to undo. Fix the cause and repeat. |
| New version misbehaves, no contracting migration | Start the previous images on the new schema with `up -d --no-deps ledger gateway cockpit`. |
| A contracting migration ran that the previous version cannot use | Fix forward, or restore the backup and start the previous state. Reports since the backup are lost. |

`--no-deps` matters: the `migrate` of an older version fails on a newer schema because it finds migrations it does not know, and Compose then starts no ledger. The older ledger itself becomes ready, as it checks only its own migrations.

A new PostgreSQL major version is a separate dump and restore, never part of a state update.

## What moves here from `docs`

| Moves | Stays |
| --- | --- |
| `ledger.md`; installation, limits, keys, upgrade in `gateway.md` and `github-collector.md` | What the components do and how they fit together |
| Sign-in setup and retention in `cockpit/operate.md` | Who sees what |
| `logs.md`, except diagnosing a failed delivery | Delivery diagnosis for CLI users |
| `find-your-way/operator.md` | A link to this repository |
| `example-setup.md` and `compose/`, once `platform-1` exists | A short trial based on the platform Compose file |

They move after the first promoted state. Until then `docs` stays the only place, to avoid two truths.

## Decisions

| Question | Recommendation |
| --- | --- |
| Form of a platform state | Release with manifest, plus the moving image tag |
| Versions of `platform-1` | The current edge versions, after a real deployment |
| Migrate on start | No |
| Update promise | From the preceding state without downtime; skip anything but stops |
| Oldest CLI | 4.2.0, the oldest one tried; 3.1.0 if it passes the same test |
| Work in the components | `ledger migrate --check` and contraction marker first, then a health check command, graceful shutdown of the cockpit and a clearer refusal in v3 |

Once decided, these become requirements and decisions in `why/`.
