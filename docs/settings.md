# Settings

All settings are environment variables, read once at start. To change one, replace the container. An invalid value stops the start with a message that names the variable. To use a default, leave the variable out or empty.

**Secret** marks values that belong in the secret store of your runtime.

## Ledger

| Variable | Default | Meaning | Example |
| --- | --- | --- | --- |
| `LEDGER_DATABASE_URL` | required, **secret** | [Connection to PostgreSQL](install.md#2-create-the-database). `migrate` needs it too. | `postgresql://ledger:PASSWORD@db.example.org:5432/ledger?sslmode=verify-full` |
| `LEDGER_TIME_ZONE` | `UTC` | Time zone of every calendar day: when a policy takes effect, when a waiver ends, the days of all histories. An IANA name, the same on every instance. See [below](#change-the-time-zone). | `Europe/Berlin` |
| `LEDGER_BIND_ADDR` | `0.0.0.0:8080` | Address and port to listen on. | `0.0.0.0:9000` |
| `LEDGER_LOG` | `info` | [Log filter](logs-and-troubleshooting.md#choose-what-is-logged). | `ledger=debug` |
| `LEDGER_OVERVIEW_GRACE_SECONDS` | `3600` | How long the newest commit of a repository may have no CI run before that counts against the repository. Longer than your slowest CI run. | `7200` |
| `LEDGER_OVERVIEW_OVERDUE_STEP_SECONDS` | `0,86400,259200,604800` | Steps in which an overdue commit is reported after that time. Starts with 0 and rises. | `0,86400` |
| `LEDGER_OVERVIEW_HEARTBEAT_STALE_SECONDS` | `3600` | Age at which the last delivery of the collector counts as outdated. Clearly longer than `GITHUB_COLLECTOR_INTERVAL_SECONDS`. | `7200` |
| `LEDGER_VIEWER_ACCESS_MAX_AGE_SECONDS` | `86400` | Age at which access read from GitHub stops granting anything. Clearly longer than `GITHUB_COLLECTOR_ACCESS_INTERVAL_SECONDS`. | `172800` |

Seven limits protect against oversized [policies](https://please-behave.github.io/docs/guides/make-rules-mandatory.html). Change them only when a registration fails because of them.

| Variable | Default | Greatest number of |
| --- | --- | --- |
| `LEDGER_POLICY_MAX_POLICIES` | `100` | policies in one registration |
| `LEDGER_POLICY_MAX_CLASSES` | `100` | classes in one policy |
| `LEDGER_POLICY_MAX_ASSIGNMENTS` | `100` | assignments in one policy |
| `LEDGER_POLICY_MAX_STAGES` | `256` | stages in one policy, all assignments together |
| `LEDGER_POLICY_MAX_REPOSITORIES` | `256` | repositories in one list |
| `LEDGER_POLICY_MAX_WAIVERS` | `256` | waivers in one policy |
| `LEDGER_POLICY_MAX_BINDINGS_PER_OWNER` | `100` | policies bound to one organization |

### Change the time zone

Stop all ledger instances and start them with the new value. Days that are already closed stay as they were. Stages and waivers that have not taken effect yet move to the new zone in the background; until that is done, the state of a repository can be missing or follow the old zone.

## Gateway

| Variable | Default | Meaning | Example |
| --- | --- | --- | --- |
| `GATEWAY_LEDGER_URL` | required | Address of the ledger, without credentials. | `http://ledger:8080` |
| `GATEWAY_GITHUB_OIDC_REPOSITORIES` | none | Repositories whose [CI may send](admit-senders.md#ci-with-github-oidc), separated by commas. Without it, no CI may. | `example-org/*,example-user/sample-app` |
| `GATEWAY_GITHUB_OIDC_AUDIENCE` | required with the line above | The public address of the gateway in lower case, without a slash at the end. | `https://gateway.example.org` |
| `GATEWAY_API_KEYS` | none | [Hashes of the keys](admit-senders.md#developers-and-agents-with-a-key) for developers and agents, separated by commas. Without it, no key is accepted. | `build-agents:HASH,laptop-a:HASH` |
| `GATEWAY_RATE_LIMIT_PER_MINUTE` | `60` | Requests per minute for each key or repository, counted by each instance. | `120` |
| `GATEWAY_MAX_BODY_BYTES` | `1048576` | Largest request in bytes. | `2097152` |
| `GATEWAY_REQUEST_TIMEOUT_MS` | `30000` | Longest request in milliseconds, including the answer of the ledger. | `60000` |
| `GATEWAY_BUFFER_MAX_BYTES` | `67108864` | How many bytes of results each instance holds while the [ledger is unavailable](how-it-runs.md#when-the-ledger-is-unavailable). `0` turns this off. | `134217728` |
| `GATEWAY_BUFFER_MAX_AGE_SECONDS` | `3600` | After how many seconds the gateway gives up a held result, at most `43200`. | `7200` |
| `GATEWAY_BUFFER_DIRECTORY` | empty | Directory on a volume, one for each instance, in which held results survive a restart. The image has `/var/lib/gateway` for it. Empty keeps them in memory only. | `/var/lib/gateway` |
| `GATEWAY_BIND_ADDR` | `0.0.0.0:8080` | Address and port to listen on. | `0.0.0.0:9000` |
| `GATEWAY_LOG` | `info` | [Log filter](logs-and-troubleshooting.md#choose-what-is-logged). | `gateway=debug` |

The gateway checks policies before the ledger does and has the same limits: `GATEWAY_POLICY_MAX_POLICIES`, `GATEWAY_POLICY_MAX_CLASSES` and `GATEWAY_POLICY_MAX_ASSIGNMENTS` with the default `100`, `GATEWAY_POLICY_MAX_STAGES`, `GATEWAY_POLICY_MAX_REPOSITORIES` and `GATEWAY_POLICY_MAX_WAIVERS` with the default `256`. Always change a limit in both services.

## Cockpit

| Variable | Default | Meaning | Example |
| --- | --- | --- | --- |
| `COCKPIT_BIND_ADDR` | `0.0.0.0:8080` in the image | Address and port to listen on. Leave it out rather than empty: an empty value makes the cockpit listen only inside its container. | `0.0.0.0:9090` |
| `COCKPIT_LEDGER_URL` | required | Address of the ledger, without credentials or a path. | `http://ledger:8080` |
| `COCKPIT_GITHUB_CLIENT_ID` | required | Client ID of the [OAuth app](connect-github.md#create-the-oauth-app). | `Ov23EXAMPLE` |
| `COCKPIT_GITHUB_CLIENT_SECRET` | required, **secret** | Client secret of the OAuth app. | |
| `COCKPIT_GITHUB_CALLBACK_URL` | required | The public address of the cockpit, followed by `/sign-in/callback`. Must be HTTPS and the same as in the OAuth app. | `https://cockpit.example.org/sign-in/callback` |
| `COCKPIT_COOKIE_KEY` | required, **secret** | Encrypts the sessions in the browsers. 128 hexadecimal digits, the same on every instance. | output of `openssl rand -hex 64` |
| `COCKPIT_LOG` | `info` | [Log filter](logs-and-troubleshooting.md#choose-what-is-logged). | `cockpit=debug` |
| `COCKPIT_MCP_ENABLED` | `false` | `true` or `false`. `true` lets the [agents of viewers read findings](#let-agents-read-findings). Names and states of repositories, private ones too, then reach the model that a viewer's agent uses. | `true` |

### Let agents read findings

A viewer can connect an agent on their own computer to the cockpit and ask it which repositories need fixing and why. It only reads, and only what that viewer can see. What it reads goes to the AI model that the agent uses, which usually runs at the agent's provider, so decide first whether your organization allows that.

The cockpit can do this from version 1.39.0. The [Compose file of the edge](versions.md#edge) has such a version. Platform version 1.0.0 does not and ignores the setting.

**Turn it on.** Set `COCKPIT_MCP_ENABLED=true` for all cockpit instances and replace them. With the [Compose file](compose.md), put the line into `settings.env`.

**Proxy.** Besides the pages, pass these addresses of the cockpit's host name on to it: `/mcp` and everything below `/oauth/` and `/.well-known/`. Keep the public host name in `Host`, the one in `COCKPIT_GITHUB_CALLBACK_URL`: `/mcp` refuses any other.

**Check.** From outside:

```sh
curl -i https://cockpit.example.org/.well-known/oauth-protected-resource/mcp
curl -i -X POST https://cockpit.example.org/mcp
curl -i -X POST https://cockpit.example.org/oauth/token
```

| Address | Turned on | Turned off |
| --- | --- | --- |
| `/.well-known/oauth-protected-resource/mcp` | `200`, and `resource` is the public address of the cockpit followed by `/mcp` | `303` |
| `/mcp` | `401` with a header `WWW-Authenticate` | `303` |
| `/oauth/token` | `400` with `invalid_request` | `303` |

These commands do not show whether the proxy keeps `Host`, because `/mcp` looks at it only after a sign-in. So connect one agent yourself and ask it which repositories need fixing.

**Tell your users** the address of the cockpit and that the guide [Let an agent read your findings](https://please-behave.github.io/docs/guides/let-an-agent-read-findings.html) in the documentation repository leads them through the rest.

## GitHub collector

| Variable | Default | Meaning | Example |
| --- | --- | --- | --- |
| `GITHUB_COLLECTOR_SCOPES` | required | Which repositories to read, separated by commas: `owner/*` for all of an account, `owner/name` for one. | `example-org/*,example-user/sample-app` |
| `GITHUB_COLLECTOR_TOKEN_<OWNER>` | one required for each owner, **secret** | [Token](connect-github.md#create-the-token) for the repositories of that owner. The name ends with the owner in capitals, with `_` for `-`. | `GITHUB_COLLECTOR_TOKEN_EXAMPLE_ORG` |
| `GITHUB_COLLECTOR_LEDGER_URL` | required | Address of the ledger, without credentials or a path. | `http://ledger:8080` |
| `GITHUB_COLLECTOR_INTERVAL_SECONDS` | `300` | How often it reads the list of repositories and their newest commits. | `600` |
| `GITHUB_COLLECTOR_ACCESS_INTERVAL_SECONDS` | `21600` | How often it reads collaborators, organization owners and custom properties. Not below the value above. | `10800` |
| `GITHUB_COLLECTOR_LOG` | `info` | [Log filter](logs-and-troubleshooting.md#choose-what-is-logged). | `github_collector=debug` |

## Create and rotate secrets

| Secret | Create it with | Format |
| --- | --- | --- |
| Database password | `openssl rand -hex 32` | Any; hexadecimal digits need no escaping in the URL |
| `COCKPIT_COOKIE_KEY` | `openssl rand -hex 64` | Exactly 128 hexadecimal digits |
| Sender key | `docker run --rm "$GATEWAY_IMAGE" keygen build-agents` | Key and hash of 64 hexadecimal digits each |
| `COCKPIT_GITHUB_CLIENT_SECRET` | [GitHub](connect-github.md#create-the-oauth-app) | Letters and digits, as GitHub shows it |
| `GITHUB_COLLECTOR_TOKEN_<OWNER>` | [GitHub](connect-github.md#create-the-token) | As GitHub shows it |

Rotate a secret at once when it may have leaked, and otherwise by your own rules.

| Secret | How to rotate | What others notice |
| --- | --- | --- |
| Database password | Change it in PostgreSQL, then replace all ledger instances right away. Open connections continue, new ones fail until then. | Possibly short failures of single requests |
| `COCKPIT_COOKIE_KEY` | Replace all cockpit instances with the new key. | Everybody has to sign in again, agents included. This is also the way to end all sessions and all [sign-ins of agents](#let-agents-read-findings) at once. A single sign-in of an agent cannot be ended. |
| Sender key | [Add the new entry, switch the sender, remove the old entry](admit-senders.md#rotate-or-withdraw-a-key). | Nothing |
| `COCKPIT_GITHUB_CLIENT_SECRET` | Generate a second secret in the OAuth app, replace the cockpit instances, then delete the first one on GitHub. | Nothing; running sessions do not use it |
| `GITHUB_COLLECTOR_TOKEN_<OWNER>` | Create a new token, replace the collector, then delete the old one. | Nothing |

Keep a copy of the settings and secrets outside the runtime. They are not part of the [backup](backup.md) of the database.
