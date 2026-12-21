#!/usr/bin/env bash
# Reproduce the committed real Doxygen 1.18.0 lab runs from this repository.
# Requires a real official Doxygen 1.18.0 binary on PATH or DOXYGEN_BIN=<abs path>.
# This script intentionally does NOT download Doxygen; see README for the
# official zip URL/hash. It writes only under bridges/doxygen_xml/lab/ and models/.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
BR="$ROOT/bridges/doxygen_xml"
DOXYGEN_BIN="${DOXYGEN_BIN:-doxygen}"
command -v "$DOXYGEN_BIN" >/dev/null 2>&1 || { echo "error: Doxygen 1.18.0 binary not found: $DOXYGEN_BIN" >&2; exit 2; }
VER="$("$DOXYGEN_BIN" --version)"
case "$VER" in
  1.18.0*) ;;
  *) echo "error: need official Doxygen 1.18.0, got: $VER" >&2; exit 2;;
esac
echo "Doxygen: $VER"

mkdir -p "$BR/lab/fuel_monitor" "$BR/lab/adm/generated"
python3 "$ROOT/doxygen/tools/doors_csv_to_requirement_catalog.py" \
  "$ROOT/examples/air-data-monitor/requirements/LLR_Snapshot.doors.csv" \
  -o "$BR/lab/adm/generated/requirements.dox"

for lab in fuel_monitor adm; do
  rm -rf "$BR/lab/$lab/out" "$BR/lab/$lab/warnings.log" "$BR/lab/$lab/run.stdout.log" "$BR/lab/$lab/run.stderr.log" "$BR/lab/$lab/run.rc"
  set +e
  (cd "$BR/lab/$lab" && "$DOXYGEN_BIN" Doxyfile > run.stdout.log 2> run.stderr.log; echo $? > run.rc)
  set -e
  echo "$lab rc=$(cat "$BR/lab/$lab/run.rc") warnings_bytes=$(wc -c < "$BR/lab/$lab/warnings.log" | tr -d ' ')"
  test "$(cat "$BR/lab/$lab/run.rc")" = "0"
done

python3 "$BR/traceweave_doxygen_bridge.py" build \
  --snapshot "$ROOT/doxygen/lab-require/doors_snapshot.doors.csv" \
  --doxygen-xml "$BR/lab/fuel_monitor/out/xml" \
  --code-root "$ROOT/doxygen/lab-require" --snapshot-label doors_snapshot.doors.csv \
  --warning-log "$BR/lab/fuel_monitor/warnings.log" --generated-at 2026-12-17T04:00:00Z \
  --out "$BR/models/lab-require.rerun.traceweave.json"
python3 "$BR/traceweave_doxygen_bridge.py" build \
  --snapshot "$ROOT/examples/air-data-monitor/requirements/LLR_Snapshot.doors.csv" \
  --doxygen-xml "$BR/lab/adm/out/xml" \
  --code-root "$ROOT/examples/air-data-monitor" \
  --project-json "$ROOT/engine/demo/adm.traceweave.json" \
  --snapshot-label requirements/LLR_Snapshot.doors.csv \
  --warning-log "$BR/lab/adm/warnings.log" --generated-at 2026-12-17T04:00:00Z \
  --out "$BR/models/adm-native.traceweave.json"
python3 "$BR/traceweave_doxygen_bridge.py" compare \
  --native "$BR/models/adm-native.traceweave.json" \
  --direct "$ROOT/engine/build/demo/trace-model.json" \
  --out "$BR/models/adm-native-vs-direct.reconciliation.json"
echo "reproduced; hashes:"
shasum -a 256 "$BR/models/lab-require.rerun.traceweave.json" "$BR/models/adm-native.traceweave.json" "$BR/models/adm-native-vs-direct.reconciliation.json"
