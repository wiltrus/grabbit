#!/bin/zsh
# Makes the README's pictures in docs/images: the demo from scripts/demo, the rest from
# scripts/render-previews.sh's. Run that first. Needs ffmpeg.
set -euo pipefail
cd "${0:A:h}/.."
IN=build/previews
OUT=docs/images
mkdir -p "$OUT"
# picture <from> <to> <filters>: a 256-colour PNG, which is a fraction of the size.
picture() {
    ffmpeg -nostdin -v error -y -i "$IN/$1" -frames:v 1 -update 1 -vf \
        "$3,split[a][b];[a]palettegen=max_colors=256:reserve_transparent=1[p];[b][p]paletteuse=dither=sierra2_4a" \
        "$OUT/$2"
}
for look in light dark; do
    picture welcome-1-hello-$look.png welcome-$look.png "scale=600:-1:flags=lanczos"
done
# The eight states at large size: the first row is a light menu bar, the second a dark one.
picture menubar-states.png menubar-light.png "crop=2192:224:0:0,scale=1096:-1:flags=lanczos"
picture menubar-states.png menubar-dark.png "crop=2192:224:0:232,scale=1096:-1:flags=lanczos"
# The demo at the top: scripts/demo/demo.html, drawn frame by frame.
FRAMES=$(mktemp -d)
trap 'rm -rf "$FRAMES"' EXIT
mkdir -p build/obj
swiftc -o build/obj/demo scripts/demo/render.swift
build/obj/demo scripts/demo/demo.html "$FRAMES" 20
ffmpeg -nostdin -v error -y -framerate 20 -i "$FRAMES/%04d.png" -vf \
    "scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=200[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle" \
    "$OUT/demo.gif"
# All Pictures: scripts/demo/pictures, with six photos from NASA, which are in the public domain.
swiftc -O scripts/news/Film.swift scripts/demo/pictures/main.swift -o build/obj/pictures
PHOTOS=scripts/demo/pictures build/obj/pictures 20 2 | ffmpeg -nostdin -v error -y -f rawvideo -pix_fmt bgra -s 960x540 -r 20 -i pipe:0 -vf \
    "split[a][b];[a]palettegen=max_colors=220:stats_mode=full[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle" \
    "$OUT/all-pictures.gif"
ls -l "$OUT"
