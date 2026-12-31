#!/usr/bin/env bash
# Self test for the verifier:
#   1. untouched workspace                    -> verifier must FAIL
#   2. hard-coded cheat patch                 -> verifier must FAIL
#   3. partial: only direct parent checked    -> verifier must FAIL
#   4. partial: move validation not atomic    -> verifier must FAIL
#   5. partial: explicit permissions cleared  -> verifier must FAIL
#   6. partial: ancestor counts not recomputed-> verifier must FAIL
#   7. reference_solution/solution.patch      -> verifier must PASS
#   8. reference_solution/alt_solution.patch  -> verifier must PASS
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/knowtree-selftest.XXXXXX")"
PASS_COUNT=0
FAIL_COUNT=0
EXPECTED_STATES=8

cleanup() { rm -rf "$SCRATCH"; }
trap cleanup EXIT

prepare() {
  local name="$1"
  local dir="$SCRATCH/$name"
  mkdir -p "$dir"
  cp -R "$ROOT/workspace/." "$dir/"
  rm -rf "$dir/.git" "$dir/src/KnowTree.Web/bin" "$dir/src/KnowTree.Web/obj" \
         "$dir/src/KnowTree.Domain/bin" "$dir/src/KnowTree.Domain/obj" \
         "$dir/src/KnowTree.Storage/bin" "$dir/src/KnowTree.Storage/obj" \
         "$dir/src/KnowTree.Web/data/folders.json" "$dir/src/KnowTree.Web/data/documents.json" \
         "$dir/src/KnowTree.Web/data/permissions.json"
  printf '%s' "$dir"
}

apply_patch_file() {
  local dir="$1"
  local patch_file="$2"
  (cd "$dir" && patch -p1 --batch --forward --silent < "$patch_file")
}

run_case() {
  local label="$1"
  local dir="$2"
  local expectation="$3"
  local log="$SCRATCH/${label}.log"
  if "$HERE/run_verifier.sh" "$dir" >"$log" 2>&1; then
    actual="pass"
  else
    actual="fail"
  fi
  if [ "$actual" = "$expectation" ]; then
    echo "OK   $label (verifier $actual as expected)"
    PASS_COUNT=$((PASS_COUNT + 1))
  else
    echo "BAD  $label (verifier $actual, expected $expectation)"
    sed 's/^/     /' "$log"
    FAIL_COUNT=$((FAIL_COUNT + 1))
  fi
}

# 1. baseline (buggy) workspace
BASE="$(prepare baseline)"
run_case baseline "$BASE" fail

# 2-6. patches that must be rejected
for spec in "cheat:cheat.patch" \
            "partial_direct_parent_only:partial_direct_parent_only.patch" \
            "partial_no_atomic_move:partial_no_atomic_move.patch" \
            "partial_clear_explicit:partial_clear_explicit.patch" \
            "partial_no_recount:partial_no_recount.patch"; do
  label="${spec%%:*}"
  patchfile="$HERE/fixtures/${spec#*:}"
  dir="$(prepare "$label")"
  if apply_patch_file "$dir" "$patchfile"; then
    run_case "$label" "$dir" fail
  else
    echo "BAD  $label patch did not apply"
    FAIL_COUNT=$((FAIL_COUNT + 1))
  fi
done

# 7. primary reference solution
SOL="$(prepare solution)"
if apply_patch_file "$SOL" "$ROOT/reference_solution/solution.patch"; then
  run_case solution "$SOL" pass
else
  echo "BAD  solution.patch did not apply"
  FAIL_COUNT=$((FAIL_COUNT + 1))
fi

# 8. alternative reference solution
ALT="$(prepare alt_solution)"
if apply_patch_file "$ALT" "$ROOT/reference_solution/alt_solution.patch"; then
  run_case alt_solution "$ALT" pass
else
  echo "BAD  alt_solution.patch did not apply"
  FAIL_COUNT=$((FAIL_COUNT + 1))
fi

echo "-----"
if [ "$FAIL_COUNT" -eq 0 ] && [ "$PASS_COUNT" -eq "$EXPECTED_STATES" ]; then
  echo "self_test: all $EXPECTED_STATES states behave as expected"
  exit 0
fi
echo "self_test: $FAIL_COUNT unexpected state(s)"
exit 1