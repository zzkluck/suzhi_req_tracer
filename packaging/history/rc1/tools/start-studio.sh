#!/usr/bin/env sh
# SSY TraceWeave release - optional local static server for the flagship Studio.
# Usage:  sh tools/start-studio.sh        (or ./tools/start-studio.sh)
# Stop:   Ctrl+C
# You can also simply double-click studio/dist/index.html; no server is required.
set -u

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
STUDIO="$ROOT/studio/dist"
PORT="${PORT:-4319}"
URL="http://127.0.0.1:${PORT}/"

if [ ! -f "$STUDIO/index.html" ]; then
  echo "ERROR: $STUDIO/index.html not found. Unzip the whole archive first." >&2
  exit 1
fi

PY=""
for cand in python3 python; do
  if command -v "$cand" >/dev/null 2>&1; then
    if "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 7) else 1)' >/dev/null 2>&1; then
      PY="$cand"; break
    fi
  fi
done

echo "SSY TraceWeave Studio (local static files only, no network backend)"
echo "  directory : $STUDIO"
echo "  URL       : $URL"
echo "  stop      : Ctrl+C"
echo

if [ -z "$PY" ]; then
  echo "Python 3 was not found. Opening studio/dist/index.html directly instead (works via file:// fallback)."
  case "$(uname -s 2>/dev/null || echo unknown)" in
    Darwin) open "$STUDIO/index.html" ;;
    *) echo "Please open this file in your browser: $STUDIO/index.html" ;;
  esac
  exit 0
fi

"$PY" -m http.server "$PORT" --bind 127.0.0.1 --directory "$STUDIO"
