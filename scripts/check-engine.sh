#!/bin/zsh
# Checks the app's side of running save.py (progress, answer, Cancel) with a stand-in engine.
set -euo pipefail
setopt extendedglob
cd "${0:A:h}/.."
mkdir -p build/obj
swiftc -target "$(uname -m)-apple-macos13" Sources/Runtime.swift Sources/Engine.swift Sources/Config.swift Sources/History.swift \
    scripts/preview/engine/main.swift -o build/obj/engine-check
build/obj/engine-check /usr/bin/python3 "$PWD/scripts/preview/engine/fake_save.py"

# The log of what didn't work.
swiftc -target "$(uname -m)-apple-macos13" Sources/^main.swift(.) scripts/preview/misses/main.swift -o build/obj/misses-check
build/obj/misses-check

# What the app and grabbit-host say to each other. The home folder is an empty one, with a key of its own.
swiftc -target "$(uname -m)-apple-macos13" Host/main.swift Sources/SignedCenter.swift -o build/obj/host-check
swiftc -target "$(uname -m)-apple-macos13" Sources/^main.swift(.) scripts/preview/signed/main.swift -o build/obj/signed-check
SIGNED_HOME=$PWD/build/obj/signed-home
rm -rf "$SIGNED_HOME"; mkdir -p "$SIGNED_HOME"
CFFIXED_USER_HOME=$SIGNED_HOME build/obj/signed-check "$PWD/build/obj/host-check"

# What Aside is asked to fetch. That part is cut out of main.swift, which starts the app.
{ print 'import Foundation\nlet resources = CommandLine.arguments[1]'; sed -n '/^func capture/,/^}/p' Sources/main.swift } > build/obj/capture.swift
swiftc -target "$(uname -m)-apple-macos13" Sources/^main.swift(.) build/obj/capture.swift scripts/preview/aside/main.swift -o build/obj/aside-check
CFFIXED_USER_HOME=$SIGNED_HOME build/obj/aside-check "$PWD"
