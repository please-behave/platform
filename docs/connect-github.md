# Connect GitHub

Please Behave uses GitHub in three separate ways. Each has its own setup and works without the others:

| Way | Used by | What for |
| --- | --- | --- |
| OAuth app | Cockpit | People sign in. It says who somebody is, nothing more. |
| Token | Collector | Reads which repositories exist and who may access them. |
| OIDC | Gateway | Workflows prove which repository they run in. No secret is needed. See [Admit senders](admit-senders.md#ci-with-github-oidc). |

## Create the OAuth app

Create an **OAuth app**, not a GitHub App. One app serves the whole installation, also for people of several organizations.

1. On GitHub, open **Settings**, **Developer settings**, **OAuth apps**, **New OAuth app**. For an app that belongs to an organization, start from the settings of the organization; you need to administer it. Prefer that over your own account, so that the app does not depend on one person.
2. Fill in the form:

   | Field | Value |
   | --- | --- |
   | Application name | What people see when they sign in, for example `Please Behave` |
   | Homepage URL | `https://cockpit.example.org` |
   | Authorization callback URL | `https://cockpit.example.org/sign-in/callback` |

   Leave the other options as they are.
3. Register the app and copy the client ID to `COCKPIT_GITHUB_CLIENT_ID`.
4. Generate a client secret and copy it to `COCKPIT_GITHUB_CLIENT_SECRET`. GitHub shows it only once.
5. Set `COCKPIT_GITHUB_CALLBACK_URL` to exactly the callback of step 2.

The app asks for no permissions. The cockpit reads the numeric user ID and the name, then throws the token of the sign-in away. A session lasts eight hours.

## Create the token

The collector needs one token for each GitHub account that owns repositories in `GITHUB_COLLECTOR_SCOPES`. It only reads. Use a fine-grained personal access token.

**Choose the account that creates the token.** For a personal account, it has to be that account itself. For an organization, it is a member that

- has at least **write** access to every repository in the scopes. GitHub shows the collaborators of a repository only to such accounts, although the token itself only reads. Without it, a repository is listed but nobody gets to see it;
- best is an owner of the organization or a machine account made for this purpose, so that the token does not vanish with a person.

**Create it** on GitHub under **Settings**, **Developer settings**, **Personal access tokens**, **Fine-grained tokens**, **Generate new token**:

| Field | Value |
| --- | --- |
| Resource owner | The organization or account that owns the repositories |
| Expiration | As long as your rules allow. Note the date: a day after it, nobody can sign in. |
| Repository access | **All repositories** for a scope `owner/*`, otherwise the selected ones |

| Permission, all read-only | Needed for | Without it |
| --- | --- | --- |
| Repository: **Metadata** | List of repositories, collaborators | Nothing works |
| Repository: **Contents** | Newest commit of the default branch, path of the `CODEOWNERS` file. No file is read. | The scope is not delivered |
| Organization: **Members** | Who owns the organization | Nobody can bind policies |
| Organization: **Custom properties** | Policies that select repositories by property | Such policies select nothing |

Owners and custom properties are read only for a scope `owner/*`. With single repositories as scopes, nobody can bind policies to that organization or account. A personal account does not offer the two organization permissions and does not need them: the account itself may bind policies.

Where you cannot use a fine-grained token, a classic one with the scopes `repo` and `read:org` works too. `repo` also allows writing, because GitHub has no narrower scope for this.

An organization can require that an owner approves a fine-grained token. Until then it reads only what is public.

Set the token as `GITHUB_COLLECTOR_TOKEN_<OWNER>`, with the owner in capitals and `_` for `-`: `example-org` becomes `GITHUB_COLLECTOR_TOKEN_EXAMPLE_ORG`. Then watch the log of the collector: a permission that is missing appears there as a [warning](logs-and-troubleshooting.md#the-collector-warns).

## Who gets access

GitHub decides. There is nothing to configure and nobody to add.

- **Signing in:** Everybody who is a collaborator of at least one repository in the scopes, in whatever role. Members who have access through the base permission of the organization count too.
- **Seeing a repository:** Its collaborators. A public repository can also be seen by collaborators of any other repository of the same owner in the scopes.
- **Changing the monitoring mode of a repository:** Its administrators.
- **Binding policies to an organization:** Its owners.

Somebody without access gets "This GitHub account has no access" at sign-in.

The scopes therefore decide who can sign in at all. Adding a repository gives all its collaborators access to the cockpit, where they see only what is described above. Definitions of rules and Rule Sets are visible to everybody who can sign in.

## How long changes take

| Change on GitHub | Arrives after |
| --- | --- |
| New repository, new commit, archived repository | 5 minutes, `GITHUB_COLLECTOR_INTERVAL_SECONDS` |
| Collaborators of a known repository | 6 to 7.5 hours: `GITHUB_COLLECTOR_ACCESS_INTERVAL_SECONDS` plus up to a quarter, so that not all repositories are read at once |
| Organization owners, custom properties | 6 hours |

To apply a change at once, restart the collector. It keeps nothing and reads everything again, which costs requests to GitHub in proportion to the number of repositories.

Revoked access ends with the next reading: from then on, the ledger shows that person nothing of the repository. Sums and charts that the cockpit has already loaded for the person can include it for up to 15 more minutes. If the collector fails, stored access expires after 24 hours, `LEDGER_VIEWER_ACCESS_MAX_AGE_SECONDS`, and then nobody sees anything.
