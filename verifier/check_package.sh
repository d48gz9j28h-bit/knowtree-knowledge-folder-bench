#!/usr/bin/env bash
# Package completeness check (part of acceptance criterion 1).
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
FAIL=0

need() {
  if [ -s "$ROOT/$1" ]; then echo "OK   $1"; else echo "MISS $1"; FAIL=$((FAIL + 1)); fi
}

need task_description.md
need workspace/KnowTree.sln
need workspace/README.md
need workspace/src/KnowTree.Domain/Models.cs
need workspace/src/KnowTree.Storage/JsonKnowledgeStore.cs
need workspace/src/KnowTree.Web/KnowTree.Web.csproj
need workspace/src/KnowTree.Web/Program.cs
need workspace/src/KnowTree.Web/Components/Pages/Folders.razor
need workspace/src/KnowTree.Web/Components/Pages/Documents.razor
need workspace/src/KnowTree.Web/Components/Pages/Permissions.razor
need workspace/src/KnowTree.Web/data/folders.seed.json
need workspace/src/KnowTree.Web/data/documents.seed.json
need workspace/src/KnowTree.Web/data/permissions.seed.json
need reference_solution/solution.patch
need reference_solution/alt_solution.patch
need verifier/run_verifier.sh
need verifier/run_verifier.py
need verifier/browser.py
need verifier/self_test.sh
need verifier/REVIEW.md
need verifier/fixtures/cheat.patch
need verifier/fixtures/partial_direct_parent_only.patch
need verifier/fixtures/partial_no_atomic_move.patch
need verifier/fixtures/partial_clear_explicit.patch
need verifier/fixtures/partial_no_recount.patch
need PROVENANCE_AND_LICENSE.md
need Dockerfile

# Runtime data files must not be committed to the baseline workspace.
for f in folders.json documents.json permissions.json; do
  if [ -e "$ROOT/workspace/src/KnowTree.Web/data/$f" ]; then
    echo "BAD  runtime data file present: workspace/src/KnowTree.Web/data/$f"
    FAIL=$((FAIL + 1))
  fi
done

python3 - "$ROOT" <<'PY'
import json, os, sys
root = sys.argv[1]
d = os.path.join(root, 'workspace', 'src', 'KnowTree.Web', 'data')
fail = 0
folders = json.load(open(os.path.join(d, 'folders.seed.json'), encoding='utf-8'))
docs = json.load(open(os.path.join(d, 'documents.seed.json'), encoding='utf-8'))
perms = json.load(open(os.path.join(d, 'permissions.seed.json'), encoding='utf-8'))
ids = {f['id'] for f in folders}
levels = {}
for f in folders:
    p = f.get('parentId')
    levels[f['id']] = 1 if p is None else None
changed = True
while changed:
    changed = False
    for f in folders:
        p = f.get('parentId')
        if p is not None and levels.get(f['id']) is None and levels.get(p) is not None:
            levels[f['id']] = levels[p] + 1
            changed = True
if len(folders) != 320:
    print('BAD  seed folders = %d, expected 320' % len(folders)); fail += 1
if len(docs) != 1500:
    print('BAD  seed documents = %d, expected 1500' % len(docs)); fail += 1
if any(v is None for v in levels.values()) or max(levels.values()) != 5:
    print('BAD  folder tree is not five levels'); fail += 1
if any(doc.get('folderId') not in ids for doc in docs):
    print('BAD  document points to a missing folder'); fail += 1
if len(perms.get('rules') or []) < 1:
    print('BAD  no explicit permission rules'); fail += 1
if fail == 0:
    print('OK   seed data: 320 folders / 5 levels / 1500 documents / %d rules' % len(perms.get('rules') or []))
sys.exit(fail)
PY
if [ $? -ne 0 ]; then FAIL=$((FAIL + 1)); fi

SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/knowtree-check.XXXXXX")"
trap 'rm -rf "$SCRATCH"' EXIT

check_patch() {
  local p="$1"
  rm -rf "$SCRATCH/chk" && mkdir -p "$SCRATCH/chk"
  cp -R "$ROOT/workspace/." "$SCRATCH/chk/"
  rm -rf "$SCRATCH/chk/.git"
  if (cd "$SCRATCH/chk" && patch -p1 --batch --forward --silent < "$ROOT/$p"); then
    echo "OK   $p applies cleanly"
  else
    echo "BAD  $p does not apply"; FAIL=$((FAIL + 1))
  fi
}

for p in reference_solution/solution.patch reference_solution/alt_solution.patch \
         verifier/fixtures/cheat.patch \
         verifier/fixtures/partial_direct_parent_only.patch \
         verifier/fixtures/partial_no_atomic_move.patch \
         verifier/fixtures/partial_clear_explicit.patch \
         verifier/fixtures/partial_no_recount.patch; do
  check_patch "$p"
done

echo "-----"
if [ "$FAIL" -eq 0 ]; then echo "check_package: ok"; exit 0; fi
echo "check_package: $FAIL problem(s)"; exit 1