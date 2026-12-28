#!/bin/zsh
# Builds the disk image, with a picture behind the icons and each icon in its place.
#   scripts/dmg/build-dmg.sh <Grabbit.app> <out.dmg> <volume name> <build folder>
# The first time, it gets the two small packages in requirements.txt, checked against their checksums.
set -euo pipefail
app=${1:?Usage: build-dmg.sh <Grabbit.app> <out.dmg> <volume name> <build folder>}
dmg=${2:?}; volname=${3:?}; build=${4:?}
here=${0:A:h}
tools=$build/dmg-tools
work=$build/obj/dmg
rm -rf "$work"; mkdir -p "$work/stage/.background"
if ! cmp -s "$here/requirements.txt" "$tools/requirements.txt"; then
    rm -rf "$tools"
    /usr/bin/python3 -m pip install --quiet --disable-pip-version-check --no-deps --only-binary :all: \
        --require-hashes --target "$tools" -r "$here/requirements.txt"
    cp "$here/requirements.txt" "$tools/"
fi

# The picture, in normal and Retina size in one file.
swiftc -O "$here/render-background.swift" -o "$build/obj/render-background"
"$build/obj/render-background" "$here/background.html" "$work/big.png"
sips -s format tiff -z 640 780 -s dpiWidth 72 -s dpiHeight 72 "$work/big.png" --out "$work/1x.tiff" >/dev/null
sips -s format tiff -z 1280 1560 -s dpiWidth 144 -s dpiHeight 144 "$work/big.png" --out "$work/2x.tiff" >/dev/null
tiffutil -cathidpicheck "$work/1x.tiff" "$work/2x.tiff" -out "$work/stage/.background/background.tiff" 2>/dev/null

cp -R "$app" "$work/stage/Grabbit.app"
ln -s /Applications "$work/stage/Applications"
# Opens that page in System Settings, where Open Anyway is. A link to macOS's own file is opened without a question,
# which a file from the internet isn't.
ln -s /System/Library/PreferencePanes/Security.prefPane "$work/stage/Privacy & Security"
cp "$here/../dmg-readme.txt" "$work/stage/How to open Grabbit.txt"

# Finder's layout file points at the picture on the image itself, so it's written while the image is mounted.
hdiutil create -quiet -volname "$volname" -srcfolder "$work/stage" -fs HFS+ -format UDRW "$work/rw.dmg"
volume=$(hdiutil attach -nobrowse -noautoopen "$work/rw.dmg" | sed -n 's|^.*\(/Volumes/.*\)$|\1|p')
trap 'hdiutil detach -quiet -force "$volume" 2>/dev/null || true' EXIT
PYTHONPATH=$tools /usr/bin/python3 -B "$here/layout.py" "$volume"
rm -rf "$volume/.fseventsd" "$volume/.Trashes"
sync
hdiutil detach -quiet "$volume" || { sleep 2; hdiutil detach -quiet -force "$volume"; }
trap - EXIT
rm -f "$dmg"
hdiutil convert -quiet "$work/rw.dmg" -format ULMO -o "$dmg"
# Remove the staging copy, so macOS doesn't take it for the real app (and its icon) later.
rm -rf "$work"
