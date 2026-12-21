#!/usr/bin/env bash
# Read-only snapshot sync: copies real collaborator artifacts into studio.
# Usage: bash studio/scripts/sync-import-snapshots.sh   (from repository root)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PY_SRC="$ROOT/project_import/build/demo/onboarding-demo.json"
HO_SRC="$ROOT/onboarding/build/demo"
DST="$ROOT/studio/src/data/onboarding"
PUB="$ROOT/studio/public/onboarding"
test -f "$PY_SRC" || { echo "missing $PY_SRC" >&2; exit 1; }
cp "$PY_SRC" "$DST/onboarding-demo.json"
mkdir -p "$PUB"
cp "$PY_SRC" "$PUB/onboarding-demo.json"
for preset in adm-core adm-ext-diag adm-with-tests; do
  test -f "$HO_SRC/$preset/doors-handoff.json" || { echo "missing $HO_SRC/$preset/doors-handoff.json" >&2; exit 1; }
  cp "$HO_SRC/$preset/doors-handoff.json" "$DST/handoffs/doors-handoff-$preset.json"
  cp "$HO_SRC/$preset/doors-handoff.json" "$PUB/doors-handoff-$preset.json"
  if [ -f "$HO_SRC/$preset/doors-intake-instructions.md" ]; then
    cp "$HO_SRC/$preset/doors-intake-instructions.md" "$DST/guides/$preset.md"
    cp "$HO_SRC/$preset/doors-intake-instructions.md" "$PUB/$preset-guide.md"
  fi
done
echo "synced real CMake scan and DOORS handoff snapshots"
