#!/bin/sh
# Updates a filled installation from one set of versions to another, see docs/platform-states.md.
#   sh tests/compatibility.sh --config-only   check the Compose files, start nothing
#   sh tests/compatibility.sh --images        print the images that the whole update needs
#   sh tests/compatibility.sh                 run the whole update, needs the images
# PLEASE_OLDEST and PLEASE_NEWEST name the CLI executables at both ends of the supported range.
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
mode=${1:-run}
fixture=$(mktemp -d)
suffix=$(printf '%s' "${fixture##*.}" | LC_ALL=C tr '[:upper:]' '[:lower:]')
project="please-compatibility-$suffix"
old_ledger=
prober=

unset LEDGER_IMAGE GATEWAY_IMAGE COCKPIT_IMAGE GITHUB_COLLECTOR_IMAGE LEDGER_DATABASE_PASSWORD GATEWAY_API_KEYS
unset COCKPIT_GITHUB_CLIENT_ID COCKPIT_GITHUB_CLIENT_SECRET COCKPIT_GITHUB_CALLBACK_URL COCKPIT_COOKIE_KEY
unset PLEASE_AGENT
export NO_PROXY=127.0.0.1 no_proxy=127.0.0.1
# Docker allocates both ports, so parallel runs do not collide.
export GATEWAY_HOST_PORT=0 COCKPIT_HOST_PORT=0
export GITHUB_COLLECTOR_ENV_FILE="$fixture/collector.env"

cat >"$GITHUB_COLLECTOR_ENV_FILE" <<'ENV'
GITHUB_COLLECTOR_SCOPES=example-team/sample-app
GITHUB_COLLECTOR_TOKEN_EXAMPLE_TEAM=synthetic-collector-token
ENV
python -I - "$root/compose/example-key.txt" >"$fixture/example.env" <<'PY'
import hashlib
import secrets
import sys
from pathlib import Path

key = Path(sys.argv[1]).read_text(encoding="utf-8").strip()
print(f"LEDGER_DATABASE_PASSWORD={secrets.token_hex(16)}")
print(f"GATEWAY_API_KEYS=example-ci:{hashlib.sha256(key.encode()).hexdigest()}")
print("COCKPIT_GITHUB_CLIENT_ID=exampleClientId")
print("COCKPIT_GITHUB_CLIENT_SECRET=exampleClientSecret")
print("COCKPIT_GITHUB_CALLBACK_URL=https://cockpit.example.org/sign-in/callback")
print(f"COCKPIT_COOKIE_KEY={secrets.token_hex(64)}")
PY
cat >"$fixture/override.yaml" <<'YAML'
services:
  github-collector:
    networks: !override [private]
  gateway:
    environment:
      # The availability probe sends more than the default limit allows.
      GATEWAY_RATE_LIMIT_PER_MINUTE: "100000"
YAML

previous() {
  docker compose --env-file "$fixture/example.env" --env-file "$root/tests/previous.env" --profile collector \
    -f "$root/compose/compose.platform.yaml" -f "$fixture/override.yaml" -p "$project" "$@"
}

next() {
  docker compose --env-file "$fixture/example.env" --profile collector \
    -f "$root/compose/compose.edge.yaml" -f "$fixture/override.yaml" -p "$project" "$@"
}

fail() {
  echo "$1" >&2
  exit 1
}

cleanup() {
  status=$?
  trap '' HUP INT TERM
  if [ -n "$prober" ]; then
    kill "$prober" 2>/dev/null || true
  fi
  if [ "$mode" = run ]; then
    if [ "$status" -ne 0 ]; then
      next logs --no-color >&2 || true
    fi
    next down --volumes --remove-orphans || status=1
  fi
  rm -rf "$fixture"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

# @verifies REQ-0002: edge and platform differ only in their images, and edge pins every image by digest.
check_configuration() {
  previous config --quiet
  next config --quiet
  # Apart from the images, both files describe the same installation.
  sed -e '1d' -e '/image:/d' "$root/compose/compose.platform.yaml" >"$fixture/platform.txt"
  sed -e '1d' -e '/image:/d' "$root/compose/compose.edge.yaml" >"$fixture/edge.txt"
  diff "$fixture/platform.txt" "$fixture/edge.txt" || fail "The Compose files differ in more than their images"
  next config --images | grep -v '@sha256:' && fail "An edge image has no digest"
  echo "The Compose files are valid and differ only in their images"
}

in_postgres() {
  previous exec -T postgres "$@"
}

ready() {
  address=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$1")
  in_postgres wget -T 3 -qO /dev/null "http://$address:8080/readyz" 2>/dev/null
}

wait_ready() {
  attempt=0
  until ready "$1"; do
    attempt=$((attempt + 1))
    [ "$attempt" -lt 60 ] || fail "$2 did not become ready"
    sleep 1
  done
}

attestation_count() {
  in_postgres psql -U ledger -d "$1" -Atc 'select count(*) from attestations'
}

# Reports a commit through the pre-push hook of the given CLI and prints the commit.
report() {
  (
    PATH="$(dirname "$1"):$PATH"
    export PATH GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
    gateway=$(previous port gateway 8080)
    export PLEASE_GATEWAY_URL="http://$gateway"
    PLEASE_GATEWAY_KEY=$(cat "$root/compose/example-key.txt")
    export PLEASE_GATEWAY_KEY
    cd "$fixture/work"
    please sync --yes
    git add README.md .please/config.toml .please/rules
    git -c user.name="Example Author" -c user.email="author@example.org" commit --allow-empty -m "Report as $2"
    git push "$fixture/remote.git" HEAD:refs/heads/main
  ) >&2
  git -C "$fixture/work" rev-parse HEAD
}

create_repository() {
  git init -q --bare --template= --initial-branch=main "$fixture/remote.git"
  git init -q --template= --initial-branch=main "$fixture/work"
  mkdir -p "$fixture/work/.please/rules/checks/readme"
  printf '# Example project\n' >"$fixture/work/README.md"
  cat >"$fixture/work/.please/config.toml" <<'TOML'
kind = "please-behave/project"
format = 2
project = "Compatibility example"

[publish]
run_at = ["pre-push"]
repository = "git.example.org/team/compatibility-example"
TOML
  cat >"$fixture/work/.please/rules/checks/readme/rule.toml" <<'TOML'
kind = "please-behave/rule"
format = 2
id = "repository-readme"
description = "Require a nonempty README"
run_at = ["pre-push"]

[check]
command = "test -s README.md"
TOML
}

# Stores a fact that needs GitHub OIDC or a sign-in on its normal way, straight in the ledger.
store() {
  body=$(python -B "$root/tests/facts.py" "$2" ${3:+"$3"})
  in_postgres wget -T 5 -qO /dev/null --header 'Content-Type: application/json' --post-data "$body" "http://ledger:8080$1"
}

seen_in_cockpit() {
  cockpit=$(previous port cockpit 8080)
  python -B "$root/tests/cockpit.py" "http://$cockpit" "$fixture/example.env" "$@"
}

if [ "$mode" = --images ]; then
  { previous config --images && next config --images; } | sort -u
  exit 0
fi
check_configuration
if [ "$mode" = --config-only ]; then
  exit 0
fi
[ "$mode" = run ] || fail "Unknown argument: $mode"
[ -x "${PLEASE_OLDEST:-}" ] || fail "PLEASE_OLDEST must name the oldest supported CLI"
[ -x "${PLEASE_NEWEST:-}" ] || fail "PLEASE_NEWEST must name the newest supported CLI"

echo "1. Start the previous versions and store data"
previous up -d --pull never --no-build
old_ledger=$(previous ps -q ledger)
wait_ready "$old_ledger" "The previous ledger"
create_repository
first=$(report "$PLEASE_OLDEST" oldest)
store /v1/facts/platform-syncs sync
store /v1/policy-registrations policy "$first"
store /v1/policy-bindings binding
seen_in_cockpit "$first"

# @verifies REQ-0003: a restored backup holds every report.
echo "2. Back up the database and restore it into a second one"
in_postgres pg_dump -U ledger -Fc -f /tmp/ledger.dump ledger
in_postgres createdb -U ledger restored
in_postgres pg_restore -U ledger -d restored --exit-on-error /tmp/ledger.dump
[ "$(attestation_count ledger)" = "$(attestation_count restored)" ] || fail "The restored database is incomplete"

# @verifies REQ-0003: the previous ledger stays ready and accepts reports while the schema changes.
echo "3. Migrate while the previous ledger serves"
gateway=$(previous port gateway 8080)
python -I "$root/tests/availability.py" "http://$gateway" "$root/compose/example-key.txt" "$fixture/stop" &
prober=$!
next run --rm --no-deps --pull never migrate
ready "$old_ledger" || fail "The previous ledger is not ready on the new schema"
second=$(report "$PLEASE_OLDEST" oldest-after-migration)

echo "4. Add a new ledger, then remove the previous one"
next up -d --no-deps --no-recreate --scale ledger=2 --pull never --no-build ledger
# @verifies REQ-0003: a new ledger takes over next to the previous one without a refused report.
new_ledger=$(next ps -q ledger | grep -v "^$old_ledger")
wait_ready "$new_ledger" "The new ledger"
docker stop "$old_ledger" >/dev/null
docker rm "$old_ledger" >/dev/null
# Connections of the gateway to the removed instance fail only now.
sleep 5
touch "$fixture/stop"
wait "$prober" || fail "The gateway refused reports during the ledger update"
prober=

# @verifies REQ-0003: reports of both ends of the CLI range and the bound policy are readable through the cockpit after the update.
echo "5. Update the other components"
next up -d --no-deps --pull never --no-build gateway github-collector cockpit
third=$(report "$PLEASE_NEWEST" newest)
seen_in_cockpit "$first" "$second" "$third"
next logs --no-color github-collector | grep -q 'github collector started' || fail "The GitHub collector did not start"

echo "The update kept reports and policy and accepted reports throughout"
