# Try it

Run all of Please Behave on your own machine, send it a first result and look at it in the cockpit. Nothing here is meant for an installation that others use; for that, see [Install](install.md).

You need Docker with the Compose plugin, Git, and the [Please Behave CLI](https://github.com/please-behave/cli/releases) on your `PATH`.

The first three steps need no account anywhere. Looking at repositories in the cockpit is the fourth step. It needs a GitHub account, because the cockpit signs people in through GitHub and learns from GitHub who may see what.

| | Without GitHub | With an OAuth app and a token |
| --- | --- | --- |
| Start all services | yes | yes |
| Send results of Git hooks and find them in the database | yes | yes |
| Sign in to the cockpit and see your repositories and runs | no | yes |
| Receive results of CI runs | no | no, GitHub would have to reach your machine |

## 1. Start

```sh
git clone https://github.com/please-behave/platform.git please-behave-platform
cd please-behave-platform/compose
cp example.env settings.env
export COMPOSE_FILE=compose.edge.yaml COMPOSE_ENV_FILES=settings.env
docker compose up -d --wait
```

Every value in `example.env` is public and only good for trying. The commands on this page need the two exported variables, so stay in this shell. `compose.edge.yaml` names the newest versions that passed the [compatibility test](platform-states.md#edge).

`docker compose ps -a` now shows five containers. `migrate` has exited with 0: it prepared the database and is done. PostgreSQL and the ledger have no address on your machine; only the gateway and the cockpit do.

```sh
curl -i http://127.0.0.1:8080/readyz
```

The gateway answers `204 No Content`. Open <http://127.0.0.1:8081> in a browser: the cockpit shows its sign-in page.

If one of the ports is taken, set `GATEWAY_HOST_PORT` or `COCKPIT_HOST_PORT` in `settings.env` and start again.

## 2. Send a first result

This creates a small Git repository with one rule, "the README is not empty". A push runs the rule and reports the result to the gateway. The push goes to a second local folder, so nothing leaves your machine.

If you already use Please Behave on this machine, make sure that no tool, such as mise, sets `PLEASE_GATEWAY_URL` and `PLEASE_GATEWAY_KEY` itself. It would replace the values below, and the example would go to your real gateway.

If you want to do step 4 later, first replace `example-owner/sample-app` with a repository of your own on GitHub. It is only a name here; your repository is not touched.

```sh
repository=github.com/example-owner/sample-app
export PLEASE_GATEWAY_URL=http://127.0.0.1:8080
export PLEASE_GATEWAY_KEY=$(cat example-key.txt)
work=$(mktemp -d)
git init --bare --initial-branch=main "$work/remote.git"
git init --initial-branch=main "$work/app"
mkdir -p "$work/app/.please/rules/checks/readme"
echo '# Sample app' > "$work/app/README.md"

cat > "$work/app/.please/config.toml" <<TOML
kind = "please-behave/project"
format = 2
project = "Sample app"

[publish]
run_at = ["pre-push"]
repository = "$repository"
TOML

cat > "$work/app/.please/rules/checks/readme/rule.toml" <<'TOML'
kind = "please-behave/rule"
format = 2
id = "repository-readme"
description = "Require a nonempty README"
run_at = ["pre-push"]

[check]
command = "test -s README.md"
TOML

(
  cd "$work/app"
  please sync --yes
  git add .
  git -c user.name='Example Author' -c user.email=author@example.org commit -m 'Add a first rule'
  git push "$work/remote.git" main
)
```

The push prints the result of the rule. `please sync` installed the Git hook that ran it.

## 3. See that it arrived

```sh
docker compose exec postgres psql -U ledger -d ledger -c 'select received_at, sender, repository, overall from attestations'
```

One row names your repository, `PASS` and the sender `example-ci`. The sender is the label that belongs to the key in `example-key.txt`.

To see a refusal, push once more with a wrong key:

```sh
(cd "$work/app" && PLEASE_GATEWAY_KEY=wrong git push "$work/remote.git" main:again)
docker compose logs gateway
```

The push succeeds with a warning, because a delivery never blocks Git. The last lines of the log show status `401` with the reason `api_key_unknown`.

## 4. Look at it in the cockpit

The cockpit accepts only HTTPS addresses for signing in, so your machine needs a reverse proxy with a certificate that your browser trusts. Any will do. Let it serve `https://localhost:8443` and forward to `http://127.0.0.1:8081`.

1. Create a [GitHub OAuth app](connect-github.md#create-the-oauth-app) with the callback `https://localhost:8443/sign-in/callback`. Write its client ID and secret to `COCKPIT_GITHUB_CLIENT_ID` and `COCKPIT_GITHUB_CLIENT_SECRET` in `settings.env`.
2. Create a [token for the collector](connect-github.md#create-the-token) that can read the repository you named in step 2. For a repository of your own account, the repository permissions **Metadata** and **Contents**, both read-only, are enough.
3. Write the repository and the token to a file `.env.collector`. The name of the second variable ends with the owner, in capitals and with `_` for `-`.

   ```sh
   GITHUB_COLLECTOR_SCOPES=example-owner/sample-app
   GITHUB_COLLECTOR_TOKEN_EXAMPLE_OWNER=replace-with-your-token
   ```

4. Start the collector and give the cockpit its new settings:

   ```sh
   docker compose --profile collector up -d --wait
   docker compose logs github-collector
   ```

   A line `ledger delivery` with `ledger_status` 204 says that the ledger now knows the repository and its collaborators.

5. Open `https://localhost:8443` and sign in.

Your repository is in the list. It counts as not checked, because only runs in CI count for the state of a repository and this installation receives none. The run from step 2 is under **Evidence**, **Runs**.

## 5. Clean up

```sh
docker compose --profile collector down --volumes
rm -rf "$work" settings.env .env.collector
unset COMPOSE_FILE COMPOSE_ENV_FILES PLEASE_GATEWAY_URL PLEASE_GATEWAY_KEY
```

This also deletes the database. Delete the OAuth app and the token on GitHub if you created them.

Next: [How it runs](how-it-runs.md), then [Install](install.md).
