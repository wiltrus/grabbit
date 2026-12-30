#!/bin/zsh
# Fills the sack under the rabbit, drags things out of it and lets it go, and draws it in build/sack/. Mouse, screens, clock,
# clipboard and the drag are made up, so nothing shows and nothing on this Mac is touched.
#
#   scripts/check-sack.sh [<folder with photos> [<picture of a web page>]]
set -euo pipefail
setopt extended_glob
cd "${0:A:h}/.."
WORK=build/obj/sack
rm -rf "$WORK"; mkdir -p "$WORK/home" build/sack
sed -E -e 's/(file)?private(\(set\))? //g; s/NSScreen/FakeScreen/g; s/to screen: FakeScreen/to screen: NSScreen/' \
    -e 's/NSEvent\.mouseLocation/Fake.mouse/g; s/NSEvent\.pressedMouseButtons/Fake.buttons/g; s/CACurrentMediaTime\(\)/Fake.time/g' \
    -e 's/(self\?\.)?panel\.(orderOut|orderFrontRegardless|makeKeyAndOrderFront)\((nil)?\)/Fake.\2()/g; s/panel\.isVisible/Fake.shown/g' \
    -e 's/view\.beginDraggingSession\(with: (.*), event: event, source: self\)\.draggingFormation = .*/Fake.drag = \1/' \
    -e 's/QLPreviewPanel\.sharedPreviewPanelExists\(\)/true/g; s/QLPreviewPanel\.shared\(\)/Fake.quickLook/g; s/NSApp\.activate\(.*/Fake.active += 1/' \
    -e 's/NSApp\.isActive/true/g; s/NSApp\.keyWindow/Fake.key/g; s/before\?\.activate\(\)/Fake.back += 1/' \
    -e 's/NSWorkspace\.shared\.(open|activateFileViewerSelecting)/Fake.\1/g; s/to: \.general/to: Fake.clipboard/' Sources/Sack.swift > "$WORK/Sack.swift"
sed -E 's/NSWorkspace\.shared\.accessibilityDisplayShouldReduceMotion/Fake.reduced/; s/NSWorkspace\.shared\.accessibilityDisplayShouldIncreaseContrast/Fake.contrast/' \
    Sources/Style.swift > "$WORK/Style.swift"
# What is said when a grab is done. That part is cut out of main.swift, which starts the app.
{ print 'import AppKit\nextension Desk {'; sed -n '/^    private func finish/,/^    }/p' Sources/main.swift; print '}' } \
    | sed -E 's/private func/func/; s/Notifier\.shared/Fake.notifier/g; s/NSSound\.beep\(\)/Fake.beeps += 1/; s/job\.since/Fake.since/; s/NSWorkspace\.shared\.isVoiceOverEnabled/Fake.spoken/' > "$WORK/Finish.swift"
# None of these may reach the real thing.
if grep -nE 'NSPasteboard\.general|NSWorkspace\.shared\.(open|activate)|orderFront|NSApp\.|Notifier|NSSound' "$WORK"/{Sack,Finish}.swift | grep -v 'Fake\.'; then exit 1; fi
swiftc -suppress-warnings -target "$(uname -m)-apple-macos13" Sources/^(main|Sack|Style).swift(.) "$WORK"/{Sack,Style,Finish}.swift scripts/preview/sack/main.swift -o "$WORK/check"
if command -v ffmpeg >/dev/null; then
    ffmpeg -nostdin -v error -y -f lavfi -i "gradients=size=640x360:rate=25:c0=0x1b263b:c1=0xe07a5f:c2=0xf2cc8f:n=3:speed=0.01" -t 42 -pix_fmt yuv420p \
        -c:v libx264 -preset ultrafast "$WORK/clip.mp4"
    ffmpeg -nostdin -v error -y -f lavfi -i "sine=frequency=330:duration=7" "$WORK/sound.wav"
fi
CFFIXED_USER_HOME=$PWD/$WORK/home HOME=$PWD/$WORK/home "$WORK/check" "$PWD/build/sack" "$PWD/$WORK" "$@"
