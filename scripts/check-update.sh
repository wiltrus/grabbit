#!/bin/zsh
# Updates small apps with Grabbit's real Updater in them, from a stand-in for GitHub on this Mac. Shows nothing on screen.
# With names, like scripts/check-update.sh slow moved, only those cases.
set -euo pipefail
setopt extendedglob
cd "${0:A:h}/.."
# Not in Documents, where macOS would ask if the small apps may read the folder.
W=$(mktemp -d); W=${W:A}; mkdir $W/made
trap 'pkill -f "^$W/[^/]*/Grabbit.app/" || true; rm -rf "$W"' EXIT INT TERM
swiftc -target "$(uname -m)-apple-macos13" Sources/^main.swift(.) scripts/preview/update/main.swift -o $W/made/Grabbit
scripts/certificate.sh $W/ours >/dev/null; scripts/certificate.sh $W/theirs >/dev/null
/usr/bin/python3 -I scripts/preview/update/check.py $W "$@"
