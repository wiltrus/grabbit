#!/bin/zsh
# Checks the window to pick pictures from, from the page to the app, in Chrome and the way Aside does it. The last two parts have
# the real window over the page. Nothing shows. Takes a minute or so. Firefox too, when its program is given:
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
start() {  # <name> <extension> <part> [what else]
    node scripts/preview/page/browser.mjs "$PWD/build/obj/page-check" "$PWD/build/obj/page/host" "$PWD/build/obj/page/$2" "${@:3}" > "build/obj/page/$1 $3.txt" 2>&1 &
    runs+=("$1 $3" $!)
}
finish() {
    for name in ${(ko)runs}; do
        wait $runs[$name] || RIGHT=1
        print -r -- "$name"
        cat "$W/$name.txt"
    done
    runs=()
}
# Eight at a time is more than a Mac with other things to do has room for.
for halves in "1 2" "3 4"; do
    for half in ${=halves}; do
        start Chrome chrome $half
        start Aside chrome $half aside
    done
    finish
done
number=0
for one in "$@"; do
    number=$((number + 1))
    for half in 1 2; do start "Firefox $number" firefox $half "$one"; done
done
finish
exit $RIGHT
