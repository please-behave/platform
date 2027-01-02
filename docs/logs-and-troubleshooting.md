# Logs and troubleshooting

## Read the logs

Every service writes one JSON object per line to standard error. Collect the lines of all four in one place, because one request often passes through two of them.

```json
{"timestamp":"2026-01-01T12:00:00.000000Z","level":"INFO","message":"request completed","route":"/v1/attestations","status":201,"duration_ms":12,"target":"gateway","span":{"request_id":"0190a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b","name":"request"}}
```

| Field | Meaning |
| --- | --- |
| `level` | See the next table. |
| `message` | What happened, always in the same words for the same event. |
| `target` | Begins with the service: `gateway`, `ledger`, `cockpit` or `github_collector`. |
| `span.request_id` | The [request](#follow-one-request) during which the line was written. |
| `route`, `status`, `duration_ms` | Path pattern, answer and time of a request. |
| `reason` | A fixed code for a refusal or failure. |

| Level | Meaning |
| --- | --- |
| `ERROR` | The service itself cannot do its work. Act. |
| `WARN` | GitHub, the ledger or another neighbor does not answer as expected. The service continues. |
| `INFO` | One line for each finished piece of work. Requests that were refused through the fault of the sender are here too, with a `reason`. |
| `DEBUG` | Off by default. |

A service that cannot start writes one line of level `ERROR` with the reason and ends with 1. So does a failed `migrate`. Only `migrate --check` and the health commands report a failure as plain text.

Logs contain no credentials, no documents and no contents of requests.

### Choose what is logged

`GATEWAY_LOG`, `LEDGER_LOG`, `COCKPIT_LOG` and `GITHUB_COLLECTOR_LOG` take a level such as `debug`, or a level for each part such as `info,gateway=debug`. The exact form is the [filter syntax of the library tracing](https://docs.rs/tracing-subscriber/latest/tracing_subscriber/filter/struct.EnvFilter.html).

### Follow one request

The gateway gives each request an ID, returns it in the header `X-Request-Id` and sends it on to the ledger. The command line prints it when a delivery fails: `(reason=… request_id=…)`. Search the logs of gateway and ledger for this ID:

```sh
jq -c 'select(.span.request_id == "0190a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b")' gateway.log ledger.log
```

If the ledger has no line with it, the request did not get there. Cockpit and collector create IDs of their own for their requests to the ledger.

## What to watch

There is no address for metrics. These signs cover the service:

| Watch | Because |
| --- | --- |
| `/readyz` of ledger, gateway and cockpit | See [Health](how-it-runs.md#health). |
| Any line of level `ERROR` | A service cannot do its work. |
| The [health command of the collector](how-it-runs.md#health) | It fails when a scope has not reached the ledger for too long, for example because a token has expired. |
| Lines of level `WARN` from the collector | A token lacks a permission or has expired. |
| `buffering began` in the log of the gateway | The ledger is unavailable. See [below](#the-gateway-holds-results). |
| `delivery lost` in the log of the gateway, or many answers `502`, `503` or `504` | Results are lost: Git hooks do not repeat a delivery. |
| Size and connections of the database | The ledger deletes nothing. |
| Age of the last [backup](backup.md) | |

## The gateway holds results

The gateway [holds results](how-it-runs.md#when-the-ledger-is-unavailable) while the ledger is unavailable. These lines tell you about it:

| Line | Meaning |
| --- | --- |
| `buffering began` | The gateway holds results. `reason` says why. Check the ledger. Without `GATEWAY_BUFFER_DIRECTORY`, do not restart the gateway. |
| `buffering ended` | It holds none any more. `passed_on` counts those the ledger took. |
| `delivery lost` | It gave up one result. `reason` says why, and the [ID](#follow-one-request) is that of the sender. |

| Reason of a loss | What to do |
| --- | --- |
| `delivery_expired` | The ledger was away longer than `GATEWAY_BUFFER_MAX_AGE_SECONDS`. |
| `delivery_refused` | Look into the log of the ledger with the ID. |
| `gateway_stopped` | The gateway was stopped while the ledger was unavailable, without `GATEWAY_BUFFER_DIRECTORY`. |

Run the CI of the newest commit again in the repositories concerned. Results of Git hooks cannot be repeated.

## A sender is refused

The answer of the gateway and the log line of the same request say why.

| Status | Reason | What to do |
| --- | --- | --- |
| `401` | only in the log | See below. |
| `403` | `oidc_required`, `execution_point_not_allowed` | The sender used a key for something that only CI may send, see [Admit senders](admit-senders.md). |
| `403` | `repository_mismatch`, `source_mismatch` | A workflow reports about a repository other than its own. |
| `400` | `invalid_json`, `invalid_document`, `target_unregistered` | The sender has to correct it. If it is not their mistake, check that their command line is in the [range of your version](versions.md#cli). |
| `408` | `request_timeout` | The request took too long to arrive. Check the network, or raise `GATEWAY_REQUEST_TIMEOUT_MS`. |
| `409` | `release_conflict` | This release is already recorded with another commit. |
| `413` | `body_too_large` | Raise `GATEWAY_MAX_BODY_BYTES`. |
| `429` | `rate_limited` | Wait, or raise `GATEWAY_RATE_LIMIT_PER_MINUTE`. |
| `502` | `ledger_unexpected_response` | Look into the log of the ledger. Often gateway and ledger are not of the same platform version. |
| `503` | `ledger_unreachable` | Check the ledger and `GATEWAY_LEDGER_URL`. For the result of a run, the [space of the gateway](#the-gateway-holds-results) is full or turned off. |
| `503` | `signing_keys_unavailable` | The gateway cannot read GitHub's keys. Check its way to `token.actions.githubusercontent.com`. |
| `504` | `ledger_timeout` | The ledger is too slow. Check the database. |

**`401`.** The sender learns no reason, so that nobody can probe credentials. The log of the gateway names it:

| Reason in the log | What to do |
| --- | --- |
| `credential_missing`, `credential_malformed` | The sender has to send exactly one credential as `Authorization: Bearer`. |
| `api_key_unknown` | The hash of the key is missing in `GATEWAY_API_KEYS`. Compare it as shown below. |
| `oidc_disabled` | Set `GATEWAY_GITHUB_OIDC_AUDIENCE` and `GATEWAY_GITHUB_OIDC_REPOSITORIES`. |
| `oidc_repository_not_allowed` | Add the repository to `GATEWAY_GITHUB_OIDC_REPOSITORIES`. |
| `oidc_audience_mismatch` | `GATEWAY_GITHUB_OIDC_AUDIENCE` has to be the address that the workflow uses, in lower case, without a slash at the end. |
| `oidc_token_expired`, `oidc_token_not_yet_valid` | Check the clock of the gateway. |
| `oidc_branch_missing` | Policies can be registered only from a run on a branch. |
| `oidc_token_malformed`, `oidc_signing_key_unknown`, `oidc_signature_invalid`, `oidc_issuer_mismatch` | The token does not come from GitHub Actions or was changed on the way. |

If only some requests fail, compare the settings of all instances of the gateway.

This prints the hash of a key:

```sh
printf %s "$PLEASE_GATEWAY_KEY" | openssl dgst -sha256
```

## Somebody cannot sign in

| What they see | Cause |
| --- | --- |
| A page of GitHub about the redirect address | `COCKPIT_GITHUB_CALLBACK_URL` and the callback in the OAuth app differ. |
| "GitHub sign-in failed." | The client secret is wrong or deleted, or the cockpit cannot reach `github.com` and `api.github.com`. |
| "Invalid sign-in request." | More than ten minutes passed, or the instances of the cockpit have different values of `COCKPIT_COOKIE_KEY`. Try again first. |
| "Sign-in is not possible at the moment" | The cockpit does not reach the ledger. |
| "This GitHub account has no access." | See below. |
| The sign-in page again after each page | Different values of `COCKPIT_COOKIE_KEY`, or the browser does not reach the cockpit through HTTPS. |

**"This GitHub account has no access."** If it affects one person, they are not a collaborator of any repository in the scopes, or became one only [a few hours ago](connect-github.md#how-long-changes-take). If it affects everybody, the ledger has no current access from the collector. Look for `github access read failed` in its log: the account behind the token needs write access to the repositories.

## An agent cannot connect

This is about [agents that read findings](settings.md#let-agents-read-findings).

| What the user sees | Cause and what to do |
| --- | --- |
| The agent finds no endpoint, for example it reports a page of type `text/html` where it expects MCP | The address it was given has to be that of the cockpit followed by `/mcp`. Then run the [check](settings.md#let-agents-read-findings). `303`: `COCKPIT_MCP_ENABLED` is not `true` in the running cockpit, or its version is older than 1.39.0. Another answer than the check names: the proxy does not pass the address on. |
| The sign-in succeeds, but the connection still fails with `403` | The proxy changes `Host`. Keep the public host name. |
| The agent has to sign in again after eight hours | This is intended: a sign-in lasts eight hours and cannot be renewed. The user signs in again in the agent. |
| The agent has to sign in again earlier | `COCKPIT_COOKIE_KEY` was changed or differs between instances. |

## Somebody signs in and sees nothing

| What they see | Cause |
| --- | --- |
| "No repositories of yours" | The view is narrowed to **My repositories**, and they can push to none. **Show all repositories** widens it. |
| "No repositories", for everybody | The access that the ledger has stored is older than 24 hours, so the collector has not renewed it since. New sign-ins are refused too. Look for [its warnings](#the-collector-warns). |
| Some repositories, others not | See the next section. |

## A repository is missing

- For everybody: it is not in `GITHUB_COLLECTOR_SCOPES`, or the token does not include it. A repository that the token cannot see is left out without a warning.
- For one person: they are [not a collaborator](connect-github.md#who-gets-access).
- Present, but without CI results: its CI does not send, or [is not admitted](admit-senders.md).

## The collector warns

| Message | What to do |
| --- | --- |
| `github read failed` | Look at `error`. "GitHub denied access" or "could not find the requested resource": the token has expired, waits for approval or lacks **Contents**. "GitHub credential must belong to the configured personal owner": the token of a personal account was created by another account. |
| `github access read failed` | The account behind the token lacks write access to `failures` repositories, such as `first_repository`. Nobody sees them. |
| `github ownership read failed` | See `error`. The pages of these repositories may lack the link to their `CODEOWNERS` file. |
| `github owner administrator read failed` | The token lacks **Members**. Nobody can bind policies. |
| `github property read failed` | The token lacks **Custom properties**. |
| `ledger delivery` with `request_failed` | The collector does not reach the ledger. It repeats the delivery. |
| `ledger delivery` with `ledger_rejected` or `ledger_unexpected_status` | Look into the log of the ledger. Often the two are not of the same platform version. |

"Rate limit" in `error` needs no action. The collector waits as long as GitHub asks and continues. If it happens often, raise the two intervals.

## The ledger is not ready

`/readyz` answers `503` for two reasons.

- **The database is not reachable.** Check address, password and network.
- **Tables are missing.** `migrate` of this version has not run. This command shows it without changing anything; it ends with 0 when nothing is missing:

  ```sh
  docker run --rm -e LEDGER_DATABASE_URL "$LEDGER_IMAGE" migrate --check
  ```

## The cockpit cannot be reached

If its health command succeeds but the proxy gets no connection, `COCKPIT_BIND_ADDR` is empty or names an address inside the container. Leave the variable out.

If a service does not start at all, the last line of its log names the variable.
