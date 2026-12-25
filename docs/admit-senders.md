# Admit senders

The gateway accepts results only from senders you admit. There are two ways, for two purposes. You can use both or one; with neither, the gateway refuses everything.

| | CI with GitHub OIDC | Developers and agents with a key |
| --- | --- | --- |
| Admits | Workflows of the repositories you allow | Whoever has the key |
| Secret | none | one key for each sender |
| May send | Everything: CI runs, registrations of rules and policies, releases, deployments | Results of Git hooks and which commits they belong to |
| What it proves | GitHub confirms which repository the workflow runs in. The gateway accepts only results of this repository. | That the sender has the key. Which repository a result is about is the sender's own claim. |

The state of a repository, policies and releases rest only on CI. You need OIDC as soon as you use the cockpit for more than looking at local runs. Keys are an addition: they show how much is checked before a push.

## CI with GitHub OIDC

GitHub signs a short-lived token for each workflow that asks for one. The gateway checks the signature and the repository in it. You store no secret, neither here nor on GitHub.

Set two variables on every instance of the gateway:

```sh
GATEWAY_GITHUB_OIDC_REPOSITORIES=example-org/*,example-user/sample-app
GATEWAY_GITHUB_OIDC_AUDIENCE=https://gateway.example.org
```

- **Repositories:** `owner/*` admits all repositories of an account, also future ones. `owner/name` admits one.
- **Audience:** the address that workflows use for the gateway, in lower case, without a slash at the end and with the port if it is not 443. The command line derives the same text from the address it is given. If the two differ, every request is refused with `401`.

The gateway needs a way to `https://token.actions.githubusercontent.com`, where GitHub publishes the keys for its signatures. Workflows need a way to the gateway.

In the workflow, the job needs the permission `id-token: write` and the address of the gateway. The [user documentation](https://please-behave.github.io/docs/guides/connect-a-repository.html#run-the-rules-in-ci) has a complete example, and lists [what users will ask you](https://please-behave.github.io/docs/guides/connect-a-repository.html#ask-your-operator) first.

Admitting a repository trusts everybody who can change its workflows: they can send results and register rules in its name, but in no other name.

This list is separate from the scopes of the [collector](connect-github.md#create-the-token). A repository that sends but is not collected is stored and seen by nobody. One that is collected but may not send stays without CI results. Normally both lists name the same accounts.

## Developers and agents with a key

Create one key for each environment you want to tell apart, for example one for each developer or for a group of agents. The name you choose appears in the cockpit as the sender. It has 1 to 128 letters, digits, dots, underscores or hyphens.

```sh
docker run --rm "$GATEWAY_IMAGE" keygen build-agents
```

```text
Key: 3f9c…
GATEWAY_API_KEYS entry: build-agents:a81b…
```

The command needs no network and stores nothing.

- The **key** goes to the sender, over a safe way. It is shown only this once. The sender sets it as `PLEASE_GATEWAY_KEY`, together with `PLEASE_GATEWAY_URL`.
- The **entry** goes into `GATEWAY_API_KEYS`, on every instance. Separate several entries with commas, without spaces. The entry holds only the hash of the key; nobody can derive the key from it.

What the sender has to configure in the repository is in the [user documentation](https://please-behave.github.io/docs/guides/connect-a-repository.html#send-local-results-too).

### Rotate or withdraw a key

1. Create a new key with the same name and add its entry. Both keys work now.
2. Give the new key to the sender.
3. Remove the old entry.

To withdraw a key, do only step 3. Each step takes effect when the instances are replaced. What the sender has already sent stays.

## Limits

Each key and each repository may send 60 requests a minute to each instance. Then the gateway answers `429` and says when to try again. One request has at most 1 MiB. See [Settings](settings.md#gateway) to change both.

Nothing is queued. Git hooks do not repeat a delivery that failed; a CI job can be run again.
