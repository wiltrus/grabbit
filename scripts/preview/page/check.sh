#!/bin/zsh
# Checks the window to pick pictures from, from the page to the app, in Chrome and the way Aside does it. Nothing shows. Takes
# most of a minute. Firefox too, when its program is given:
#   scripts/preview/page/check.sh [/Applications/Firefox.app/Contents/MacOS/firefox …]
set -euo pipefail
setopt extendedglob
cd "${0:A:h}/../../.."
mkdir -p build/obj/page
target="$(uname -m)-apple-macos13"
swiftc -target $target Host/main.swift Sources/SignedCenter.swift -o build/obj/host-check &
swiftc -suppress-warnings -target $target Sources/^main.swift(.) scripts/preview/page/main.swift -o build/obj/page-check
wait $!
python3 -I scripts/build-extension.py build/obj/page/chrome > /dev/null
python3 -I scripts/build-extension.py --firefox build/obj/page/firefox > /dev/null

home=$(mktemp -d "${TMPDIR:-/tmp}/grabbit-hylla-XXXXXX")
RIGHT=0
CFFIXED_USER_HOME=$home HOME=$home build/obj/page-check itself || RIGHT=1
rm -rf "$home"

# Each has a home folder, a browser and a site of its own, so they can go at the same time.
rm -f build/obj/page/*.txt(N)
typeset -A runs
start() {  # <name> <extension> <half> [what else]
    node scripts/preview/page/browser.mjs "$PWD/build/obj/page-check" "$PWD/build/obj/host-check" "$PWD/build/obj/page/$2" "${@:3}" > "build/obj/page/$1 $3.txt" 2>&1 &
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
    cat "build/obj/page/$name.txt"
done
exit $RIGHT
