#!/bin/zsh
# Builds Grabbit.app, and optionally a DMG.
#
#   scripts/build-app.sh                   app for this Mac with all tools inside → build/Grabbit.app
#   scripts/build-app.sh --dmg             … and build/Grabbit-<version>-<arch>.dmg
#   scripts/build-app.sh --no-tools        app only, uses Python and tools already on this Mac (fast)
#   scripts/build-app.sh --quick           compiles in a fraction of the time, for a slower app. For checks only
#   scripts/build-app.sh --arch x86_64     for Intel Macs (or arm64 for Apple silicon)
#   scripts/build-app.sh --arch universal  both in one app (about twice the size)
#
# scripts/release.sh builds one DMG per processor type, which keeps each download small.
#
# Signing: set GRABBIT_SIGN_IDENTITY to a "Developer ID Application: …" identity to sign for
# distribution with the hardened runtime. Without it the app is signed ad hoc, which is fine on
# this Mac but makes macOS warn on other Macs. Notarize afterwards with scripts/notarize.sh.
set -euo pipefail
cd "${0:A:h}/.."
ROOT=$PWD
VERSION=$(<VERSION)
ARCHES=($(uname -m))
TOOLS=1
DMG=0
SPEED=(-O -whole-module-optimization)
while (( $# )); do
    case $1 in
        --dmg) DMG=1 ;;
        --no-tools) TOOLS=0 ;;
        --quick) SPEED=(-Onone) ;;
        --arch) shift; [[ $1 == universal ]] && ARCHES=(arm64 x86_64) || ARCHES=($1) ;;
        *) echo "Unknown option $1"; exit 2 ;;
    esac
    shift
done
(( DMG )) && [[ $SPEED == -Onone ]] && { echo "--quick is not for a DMG"; exit 2; }

command -v swiftc >/dev/null || { echo "Missing swiftc. Run: xcode-select --install"; exit 1; }
BUILD=$ROOT/build
APP=$BUILD/Grabbit.app
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$BUILD/obj"

echo "▸ Compiling for ${ARCHES[*]}"
app_parts=() host_parts=() compiling=()
# All at once: each of them uses one core.
for arch in $ARCHES; do
    swiftc $SPEED -target "$arch-apple-macos13" Sources/*.swift -o "$BUILD/obj/Grabbit-$arch" &
    compiling+=($!)
    swiftc -O -target "$arch-apple-macos13" Host/main.swift Sources/SignedCenter.swift -o "$BUILD/obj/grabbit-host-$arch" &
    compiling+=($!)
    app_parts+=("$BUILD/obj/Grabbit-$arch") host_parts+=("$BUILD/obj/grabbit-host-$arch")
done
for one in $compiling; do wait $one; done  # Stops here if one of them didn't work.
lipo -create -output "$APP/Contents/MacOS/Grabbit" $app_parts
lipo -create -output "$APP/Contents/MacOS/grabbit-host" $host_parts

echo "▸ Resources"
RES=$APP/Contents/Resources
cp save.py guard.py capture.js LICENSE THIRD_PARTY_NOTICES.md "$RES/"
cp -R sites "$RES/sites"
# The films about what is new, made by scripts/news.sh. Only the newest three are ever shown, see News.since.
films=(${(f)"$(sed -n 's/.*film: "\([^"]*\)".*/\1/p' Sources/News.swift)"})
mkdir "$RES/news"
for film in $films[1,3]; do cp "assets/news/$film.mp4" "$RES/news/"; done
/usr/bin/python3 -I scripts/build-extension.py "$RES/extension" >/dev/null
/usr/bin/python3 -I scripts/build-extension.py --firefox --xpi "$RES/extension-firefox.xpi" \
    "$RES/extension-firefox" >/dev/null
# The app icon is the logo without its own rounded frame: macOS 26 rounds it, and puts framed
# icons inside a second grey frame. assets/icon-1024.png (with the frame) is for everything else.
if [[ -f assets/appicon-1024.png ]]; then
    iconset=$BUILD/obj/AppIcon.iconset
    rm -rf "$iconset"; mkdir -p "$iconset"
    for size in 16 32 128 256 512; do
        sips -z $size $size assets/appicon-1024.png --out "$iconset/icon_${size}x${size}.png" >/dev/null
        sips -z $((size * 2)) $((size * 2)) assets/appicon-1024.png --out "$iconset/icon_${size}x${size}@2x.png" >/dev/null
    done
    iconutil -c icns "$iconset" -o "$RES/AppIcon.icns"
fi
[[ -f assets/menubar.png ]] && cp assets/menubar.png "$RES/MenuBarIcon.png"
[[ -f assets/menubar@2x.png ]] && cp assets/menubar@2x.png "$RES/MenuBarIcon@2x.png"
[[ -f assets/rabbit.png ]] && cp assets/rabbit.png "$RES/Rabbit.png"  # On the rope.

/usr/bin/python3 -I - "$APP" "$VERSION" "$TOOLS" <<'PY'
import plistlib, sys
from pathlib import Path
app, version, tools = sys.argv[1:]
info = dict(
    CFBundleIdentifier="no.wiltrus.grabbit", CFBundleName="Grabbit", CFBundleDisplayName="Grabbit",
    CFBundleExecutable="Grabbit", CFBundlePackageType="APPL", CFBundleIconFile="AppIcon",
    CFBundleShortVersionString=version, CFBundleVersion=version, LSMinimumSystemVersion="13.0",
    GrabbitBundledTools=tools == "1", LSUIElement=True, LSApplicationCategoryType="public.app-category.productivity",
    NSHumanReadableCopyright="© 2026 Marcus Wilter. GNU GPL v3.",
    NSAppleEventsUsageDescription="Grabbit needs the address of your current tab to save a post when you press the shortcut or drop the rabbit there.",
    NSDocumentsFolderUsageDescription="Allow Grabbit to save pictures and videos in the folder you chose.",
    NSDesktopFolderUsageDescription="Allow Grabbit to save pictures and videos in the folder you chose.",
    NSDownloadsFolderUsageDescription="Allow Grabbit to save pictures and videos in the folder you chose.",
)
Path(app, "Contents/Info.plist").write_bytes(plistlib.dumps(info))
PY

if (( TOOLS )); then
    echo "▸ Tools (Python, yt-dlp, gallery-dl, ffmpeg, QuickJS-ng)"
    /usr/bin/python3 -I scripts/fetch-tools.py "$RES" $ARCHES
fi

echo "▸ Signing"
IDENTITY=${GRABBIT_SIGN_IDENTITY:--}
sign=(codesign --force --sign "$IDENTITY")
if [[ $IDENTITY != - ]]; then
    sign+=(--options runtime --timestamp)
elif [[ -n ${GRABBIT_CERTIFICATE:-} ]]; then
    # Grabbit's own, from scripts/certificate.sh. In a home of its own, so it isn't added to your keychains.
    HOME=$GRABBIT_CERTIFICATE security unlock-keychain -p "$(<"$GRABBIT_CERTIFICATE/password")" "$GRABBIT_CERTIFICATE/grabbit.keychain"
    sign=(env HOME="$GRABBIT_CERTIFICATE" codesign --force --timestamp=none --sign "$(<scripts/certificate.txt)")
fi
# Inside out: every library and program in Resources first, then the helper, then the app.
find "$RES" -type f \( -perm -u+x -o -name '*.so' -o -name '*.dylib' \) -print0 |
    while IFS= read -r -d '' file; do
        file -b "$file" | grep -q Mach-O || continue
        if [[ $IDENTITY != - ]] && [[ $file != *.so && $file != *.dylib ]]; then
            "${sign[@]}" --entitlements scripts/entitlements-tools.plist "$file" 2>/dev/null
        else
            "${sign[@]}" "$file" 2>/dev/null
        fi
    done
# No other program gets to load its code into Grabbit, and do what Grabbit may. The tools are left out: they load what
# "Update download tools" fetches.
[[ -n ${GRABBIT_CERTIFICATE:-} ]] && sign+=(--options runtime)
"${sign[@]}" "$APP/Contents/MacOS/grabbit-host"
"${sign[@]}" --entitlements scripts/entitlements.plist "$APP"
codesign --verify --strict "$APP"

echo "▸ Built $APP ($(du -sh "$APP" | cut -f1))"

if (( DMG )); then
    suffix=$([[ ${#ARCHES} == 1 ]] && echo "-${ARCHES[1]/x86_64/intel}" || echo "-universal")
    suffix=${suffix/-arm64/-apple-silicon}
    dmg=$BUILD/Grabbit-$VERSION$suffix.dmg
    rm -f "$dmg"
    # The window with the picture and the icons in place. See scripts/dmg/.
    scripts/dmg/build-dmg.sh "$APP" "$dmg" "Grabbit $VERSION" "$BUILD"
    [[ $IDENTITY != - ]] && codesign --force --sign "$IDENTITY" --timestamp "$dmg"
    echo "▸ Built $dmg ($(du -sh "$dmg" | cut -f1))"
fi
