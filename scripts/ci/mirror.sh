#!/usr/bin/env bash
set -euo pipefail

fail() { echo "$1" >&2; exit 1; }
check_sha() {
  [[ $1 =~ ^[0-9a-f]{40}$ && $1 != 0000000000000000000000000000000000000000 ]] ||
    fail 'Expected a full, nonzero object SHA.'
}

: "${GITVERSE_TOKEN:?Missing GITVERSE_TOKEN}"
ref=$GITHUB_REF
if [[ $GITHUB_EVENT_NAME == workflow_dispatch ]]; then
  [[ $GITHUB_REF == refs/heads/main ]] || fail 'Run reconciliation from main.'
  ref=$TARGET_REF
fi
git check-ref-format "$ref" || fail 'Invalid ref.'
case "$ref" in
  refs/heads/*) source=HEAD ;;
  refs/tags/*) source=$ref ;; # Preserve the annotated tag object.
  *) fail 'Only branches and tags can be mirrored.' ;;
esac

options=()
case "$GITHUB_EVENT_NAME" in
  workflow_dispatch)
    check_sha "$EXPECTED_GITHUB_SHA"
    check_sha "$EXPECTED_GITVERSE_SHA"
    # Compare the ref itself, including the tag object for annotated tags.
    actual=$(git ls-remote --exit-code --refs origin "$ref")
    [[ $actual == "$EXPECTED_GITHUB_SHA"$'\t'"$ref" ]] || fail 'GitHub ref changed.'
    source=$EXPECTED_GITHUB_SHA
    options+=("--force-with-lease=$ref:$EXPECTED_GITVERSE_SHA")
    ;;
  push)
    if [[ $FORCED == true ]]; then
      check_sha "$BEFORE"
      options+=("--force-with-lease=$ref:$BEFORE")
    fi
    ;;
  *) fail 'Unexpected event.' ;;
esac

export GIT_ASKPASS="$RUNNER_TEMP/gitverse-askpass"
cat > "$GIT_ASKPASS" <<'EOF'
#!/bin/sh
printf '%s\n' "$GITVERSE_TOKEN"
EOF
chmod 700 "$GIT_ASKPASS"
git -c credential.helper= push "${options[@]}" \
  https://ichi@gitverse.ru/ichi/seo_recipes.git "$source:$ref"
