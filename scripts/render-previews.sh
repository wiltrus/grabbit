#!/bin/zsh
# Draws every step of the welcome window, the menu-bar icon's states, the History window and Settings
# offscreen, in light and dark, and lists the menus, with made-up grabs, into build/previews/. Also
# checks the keys in History and the first grab in the welcome window. Doesn't start Grabbit or show
# anything on screen, and has its own empty home folder, so your settings and history aren't touched.
set -euo pipefail
setopt extended_glob
cd "${0:A:h}/.."
OUT=build/previews
SAMPLES=build/obj/preview-samples
mkdir -p "$OUT" "$SAMPLES" build/obj
# Everything but the app's own main.swift, which would start Grabbit.
swiftc -O -target "$(uname -m)-apple-macos13" Sources/^main.swift(.) scripts/preview/history/main.swift \
    -o build/obj/preview
VIDEO=()
if command -v ffmpeg >/dev/null; then
    ffmpeg -nostdin -v error -y -f lavfi -i "gradients=size=1280x720:rate=25:c0=0x1b263b:c1=0xe07a5f:c2=0xf2cc8f:n=3:speed=0.01" -t 42 -pix_fmt yuv420p \
        -c:v libx264 -preset ultrafast "$SAMPLES/clip.mp4" && VIDEO=("$PWD/$SAMPLES/clip.mp4")
fi
PREVIEW_HOME=$PWD/build/obj/preview-home
rm -rf "$PREVIEW_HOME"; mkdir -p "$PREVIEW_HOME"
# A drive that doesn't answer. See scripts/preview/disk/dead.m.
clang -fobjc-arc -dynamiclib -O -mmacosx-version-min=13 -framework Foundation scripts/preview/disk/dead.m -o build/obj/dead.dylib
DEAD=$PWD/build/obj/preview-dead
rm -rf "$DEAD" "$DEAD.txt"; mkdir -p "$DEAD/Project" "$DEAD/Films"
cp assets/appicon-1024.png "$DEAD/Project/one.png"; print x > "$DEAD/Films/film.mp4"
DYLD_INSERT_LIBRARIES=$PWD/build/obj/dead.dylib DEAD_DRIVE=$DEAD DEAD_LOG=$DEAD.txt DEAD_SECONDS=1 \
    CFFIXED_USER_HOME=$PREVIEW_HOME build/obj/preview "$PWD/$OUT" "$PWD/$SAMPLES/files" $VIDEO
