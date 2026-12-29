#!/bin/zsh
# Checks the window for Save All Pictures on Page with a made-up page: mouse, keys, the number on the button against what is sent,
# more pictures on the way, 500 of them, and every way to close it. Then draws it in each state, light and dark, into
# build/previews/. Shows nothing on screen, and has an empty home folder of its own.
#
#   scripts/check-shelf.sh [check | draw]
set -euo pipefail
setopt extendedglob
cd "${0:A:h}/.."
mkdir -p build/obj build/previews
swiftc -target "$(uname -m)-apple-macos13" Sources/^main.swift(.) scripts/preview/shelf/main.swift -o build/obj/shelf-check
SHELF_HOME=$PWD/build/obj/shelf-home
rm -rf "$SHELF_HOME"; mkdir -p "$SHELF_HOME"
RIGHT=0 jobs=()
# The two have nothing to do with each other.
for part in ${=1:-check draw}; do
    CFFIXED_USER_HOME=$SHELF_HOME build/obj/shelf-check $part "$PWD/build/previews" & jobs+=($!)
done
for job in $jobs; do wait $job || RIGHT=1; done
# The size of the window is written down in the real home all the same.
defaults delete shelf-check 2>/dev/null || true
rm -f ~/Library/Preferences/shelf-check.plist
exit $RIGHT
