#!/bin/zsh
# Checks the app's side of running save.py (progress, answer, Cancel) with a stand-in engine.
set -euo pipefail
setopt extendedglob
cd "${0:A:h}/.."
mkdir -p build/obj
swiftc -target "$(uname -m)-apple-macos13" Sources/Runtime.swift Sources/Engine.swift Sources/Config.swift Sources/History.swift Sources/Disk.swift \
    scripts/preview/engine/main.swift -o build/obj/engine-check
build/obj/engine-check /usr/bin/python3 "$PWD/scripts/preview/engine/fake_save.py"

# The log of what didn't work.
swiftc -target "$(uname -m)-apple-macos13" Sources/^main.swift(.) scripts/preview/misses/main.swift -o build/obj/misses-check
build/obj/misses-check

# What the app and grabbit-host say to each other. The home folder is an empty one, with a key of its own. None of it is in
# Documents, where macOS could ask if a program may read the folder, and then everything waits until someone answers.
W=$(mktemp -d); W=${W:A}
trap 'chmod -R u+rwX "$W" 2>/dev/null || true; rm -rf "$W"' EXIT INT TERM
SIGNED_HOME=$W/signed-home; mkdir "$SIGNED_HOME"
swiftc -target "$(uname -m)-apple-macos13" Host/main.swift Sources/SignedCenter.swift -o "$W/host-check"
swiftc -target "$(uname -m)-apple-macos13" Sources/^main.swift(.) scripts/preview/signed/main.swift -o "$W/signed-check"
(cd "$W" && CFFIXED_USER_HOME=$SIGNED_HOME ./signed-check "$W/host-check")

# What Aside is asked to fetch. That part is cut out of main.swift, which starts the app.
{ print 'import Foundation\nlet resources = CommandLine.arguments[1]'; sed -n '/^func capture/,/^}/p' Sources/main.swift } > build/obj/capture.swift
swiftc -target "$(uname -m)-apple-macos13" Sources/^main.swift(.) build/obj/capture.swift scripts/preview/aside/main.swift -o build/obj/aside-check
CFFIXED_USER_HOME=$SIGNED_HOME build/obj/aside-check "$PWD"

# What the menu and the icon say while several things are on their way. Cut out of main.swift too.
{ print 'import AppKit'; sed -n '/^func busyMark/p; /^var markHeldUntil/p; /^func show/,/^}/p; /^func moveOn/,/^}/p; /^func clearStatus/,/^}/p' Sources/main.swift } > build/obj/said.swift
swiftc -target "$(uname -m)-apple-macos13" Sources/^main.swift(.) build/obj/said.swift scripts/preview/said/main.swift -o build/obj/said-check
CFFIXED_USER_HOME=$SIGNED_HOME build/obj/said-check

# The rabbit out of the menu bar. Mouse, screens, windows and the drag are made up, so nothing shows. The names of the
# messages are others too: the browsers that are open on this Mac stay out of it.
PULL=build/obj/pull
rm -rf "$PULL"; mkdir -p "$PULL"
sed 's/no\.wiltrus\.grabbit\./check.grabbit./g' Sources/BrowserBridge.swift > "$PULL/BrowserBridge.swift"
for file in Pull Heist Lookout PageScript MenuBarRabbit; do
    sed -E -e 's/NSScreen/FakeScreen/g; s/NSEvent\.mouseLocation/Fake.mouse/g; s/NSEvent\.pressedMouseButtons/Fake.buttons/g; s/NSEvent\.modifierFlags/Fake.keys/g' \
        -e 's/NSEvent\.addGlobalMonitorForEvents/Fake.monitor/; s/CGEventSource\.keyState\([^)]*\)/false/' \
        -e 's/NSStatusItem/FakeItem/g; s/NSStatusBarButton/NSButton/g; s/ \?\? item\.button\?\.window\?\.screen//' \
        -e 's/[a-z?.]*orderFrontRegardless\(\)/Fake.nothing()/g; s/menu\.popUp\(.*/_ = corner/' \
        -e 's/CGWindowListCopyWindowInfo\((\[[^]]*\]), kCGNullWindowID\)/Fake.list(\1)/' \
        -e 's/NSRunningApplication\(processIdentifier: pid\)\?\.bundleIdentifier/Fake.app(pid)/' \
        -e 's/view\.beginDraggingSession\(.*/Fake.drag = self; _ = (thing, event)/; s/_ session: NSDraggingSession,/_ session: NSDraggingSession?,/; s/NSObject, NSDraggingSource/NSObject/' \
        -e 's/private (let heist|var clock|var holes)/\1/' Sources/$file.swift > "$PULL/$file.swift"
done
print 'extension Heist { var carries: Bool { loot?.picture != nil } }' >> "$PULL/Heist.swift"
# What an update waits for, cut out of main.swift.
sed -n 's/^    Updater\.shared\.busy = /let busy: () -> Bool = /p' Sources/main.swift > "$PULL/Busy.swift"
swiftc -target "$(uname -m)-apple-macos13" Sources/^(main|BrowserBridge|Pull|Heist|Lookout|PageScript|MenuBarRabbit).swift(.) "$PULL"/*.swift \
    scripts/preview/pull/main.swift -o build/obj/pull-check
RIGHT=0
CFFIXED_USER_HOME=$SIGNED_HOME build/obj/pull-check || RIGHT=$?
# How often the rabbit was pulled is written down in the real home all the same.
defaults delete pull-check 2>/dev/null || true
rm -f ~/Library/Preferences/pull-check.plist
exit $RIGHT
