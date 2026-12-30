#!/usr/bin/env bash
set -euo pipefail

script="$(cd "$(dirname "$0")" && pwd)/mirror.sh"
temp_root=$(cd "${TMPDIR:-/tmp}" && pwd -P)
tmp=$(mktemp -d "$temp_root/seo-mirror.XXXXXXXX")
[[ $(cd "$tmp" && pwd -P) == "$temp_root"/seo-mirror.???????? ]]
trap 'rm -rf -- "$tmp"' EXIT
# The test can only talk to local repositories, even if the mirror URL changes.
export GIT_ALLOW_PROTOCOL=file GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
export GIT_TERMINAL_PROMPT=0 RUNNER_TEMP="$tmp" GITVERSE_TOKEN=fixture
cd "$tmp"
git init -q --bare github.git
git init -q --bare gitverse.git
git init -q -b main checkout
cd checkout
git config user.name Fixture
git config user.email test@example.invalid
git remote add origin ../github.git
git config url."../gitverse.git".insteadOf https://ichi@gitverse.ru/ichi/seo_recipes.git

mirror_sha() { git --git-dir=../gitverse.git rev-parse --verify "$1"; }
reject() {
  if bash "$script" >"$tmp/rejection.log" 2>&1; then
    echo "Unexpected mirror success for $GITHUB_REF" >&2
    exit 1
  fi
}

export GITHUB_EVENT_NAME=push FORCED=false GITHUB_REF=refs/tags/release
git commit -qm first --allow-empty
git tag -a release -m first
git tag unrelated
old=$(git rev-parse "$GITHUB_REF")
bash "$script"
[[ $(mirror_sha "$GITHUB_REF") == "$old" ]]
[[ $(git --git-dir=../gitverse.git tag -l) == release ]]

# A recreated tag is a new push on GitHub, not a force push.
git tag -d release
git commit -qm second --allow-empty
git tag -a release -m second
git push -q origin "$GITHUB_REF" main
new=$(git rev-parse "$GITHUB_REF")
reject
export GITHUB_EVENT_NAME=workflow_dispatch TARGET_REF=refs/tags/release
export EXPECTED_GITHUB_SHA="$new" EXPECTED_GITVERSE_SHA="$old"
reject # Dispatch from a tag is forbidden.
export GITHUB_REF=refs/heads/main
EXPECTED_GITHUB_SHA=$(git rev-parse HEAD) reject # Peeled commit, not the tag.
EXPECTED_GITVERSE_SHA=$(git rev-parse HEAD) reject
TARGET_REF=refs/pull/42/head reject
[[ $(mirror_sha "$TARGET_REF") == "$old" ]]
bash "$script"
[[ $(mirror_sha "$TARGET_REF") == "$new" ]]

export GITHUB_EVENT_NAME=push GITHUB_REF=refs/heads/topic
bash "$script"
second=$(git rev-parse HEAD)
git switch -q --detach HEAD^
reject # Ordinary pushes cannot roll back a branch.
FORCED=true BEFORE=$(git rev-parse HEAD) reject
[[ $(mirror_sha "$GITHUB_REF") == "$second" ]]
FORCED=true BEFORE="$second" bash "$script"
[[ $(mirror_sha "$GITHUB_REF") == "$(git rev-parse HEAD)" ]]

# Reconcile a recreated branch to its approved SHA, not the dispatch checkout.
git push -q origin "$second:$GITHUB_REF"
export GITHUB_EVENT_NAME=workflow_dispatch TARGET_REF=refs/heads/topic GITHUB_REF=refs/heads/main
EXPECTED_GITHUB_SHA="$second" EXPECTED_GITVERSE_SHA=$(git rev-parse HEAD) bash "$script"
[[ $(mirror_sha "$TARGET_REF") == "$second" ]]
[[ $(mirror_sha refs/tags/release) == "$new" ]]
echo 'Gitverse branch and tag checks passed.'
