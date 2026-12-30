#!/bin/zsh
# Checks the window to pick pictures from, from the page to the app, in Chrome and the way Aside does it. Nothing shows. Takes
# most of a minute. Firefox too, when its program is given:
#   scripts/preview/page/check.sh [/Applications/Firefox.app/Contents/MacOS/firefox …]
set -euo pipefail
setopt extendedglob
cd "${0:A:h}/../../.."
HERE=$PWD
# Not in Documents. The browser starts grabbit-host as a program of its own, so macOS would ask if that may read the folder,
# and every program that needs a permission waits until someone answers.
W=$(mktemp -d); W=${W:A}; mkdir "$W/grabbit-hylla-home"
trap 'rm -rf "$W"' EXIT INT TERM
target="$(uname -m)-apple-macos13"
swiftc -target $target Host/main.swift Sources/SignedCenter.swift -o "$W/host" &
swiftc -suppress-warnings -target $target Sources/^main.swift(.) scripts/preview/page/main.swift -o "$W/page-check"
wait $!
python3 -I scripts/build-extension.py "$W/chrome" > /dev/null
python3 -I scripts/build-extension.py --firefox "$W/firefox" > /dev/null
cd "$W"

RIGHT=0
CFFIXED_USER_HOME=$W/grabbit-hylla-home HOME=$W/grabbit-hylla-home ./page-check itself || RIGHT=1

# Each has a home folder, a browser and a site of its own, so they can go at the same time.
typeset -A runs
start() {  # <name> <extension> <half> [what else]
    node "$HERE/scripts/preview/page/browser.mjs" "$W/page-check" "$W/host" "$W/$2" "${@:3}" > "$W/$1 $3.txt" 2>&1 &
    runs+=("$1 $3" $!)
}
number=0
for half in 1 2; do
    start Chrome chrome $half
    start Aside chrome $half aside
done
for one in "$@"; do
    number=$((number + 1))
    for half in 1 2; do start "Firefox $number" firefox $half "$one"; done
done
for name in ${(ko)runs}; do
    wait $runs[$name] || RIGHT=1
    print -r -- "$name"
    cat "$W/$name.txt"
done
exit $RIGHT
