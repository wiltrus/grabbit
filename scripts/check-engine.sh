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
