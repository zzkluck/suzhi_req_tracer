#!/bin/sh
# macOS convenience: double-click this file in Finder to start the optional local server.
# It simply runs ../tools/start-studio.sh (Ctrl+C in Terminal or close the window stops it).
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec sh "$DIR/start-studio.sh"
