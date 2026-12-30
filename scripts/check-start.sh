#!/bin/zsh
# Starts the real Grabbit, from build/Grabbit.app, with many kinds of settings, histories and disks, and checks that it's up and
# answers after ten seconds. Build it first with scripts/build-app.sh, and --no-tools will do. Shows nothing on screen, takes no
# keys and doesn't reach the internet: see scripts/preview/start/quiet.m. The menu bar and the notifications are stand-ins.
# With names, like scripts/check-start.sh history "no room", only the cases that have them.
set -euo pipefail
cd "${0:A:h}/.."
[[ -d build/Grabbit.app ]] || { echo "Build it first: scripts/build-app.sh --no-tools"; exit 1; }
# Not in Documents, where macOS would ask if the copies may read the folder.
W=$(mktemp -d); W=${W:A}
trap 'pkill -KILL -f "^$W/cases/" || true; chmod -R u+rwX "$W/cases" 2>/dev/null || true; rm -rf "$W"' EXIT INT TERM
clang -fobjc-arc -dynamiclib -O -mmacosx-version-min=13 -framework AppKit -framework Carbon -framework ServiceManagement \
    -framework UserNotifications scripts/preview/start/quiet.m scripts/preview/disk/dead.m -o "$W/quiet.dylib"
scripts/certificate.sh "$W/ours" >/dev/null
/usr/bin/python3 -I scripts/preview/start/check.py "$W" "$PWD/build/Grabbit.app" "$@"
