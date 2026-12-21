#!/usr/bin/env bash
# Run the deterministic synthetic Sync Coordinator demo. No DOORS required.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="$HERE/..${PYTHONPATH:+:$PYTHONPATH}"
exec python3 "$HERE/demo.py" "$@"
