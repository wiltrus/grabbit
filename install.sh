#!/bin/zsh
# Builds Grabbit from source and installs it in ~/Applications.
# Usage: ./install.sh [folder] [--no-tools]
#   Without a folder, Grabbit asks in its settings on first launch.
set -eu
folder="" tools=""
for given in "$@"; do
    if [[ "$given" == "--no-tools" ]]; then tools="--no-tools"; else folder="${${given/#\~/$HOME}:a}"; fi
done
cd "${0:A:h}"

# Builds the app for this Mac, with Python, yt-dlp, gallery-dl and ffmpeg inside.
# Add --no-tools to use the ones already on this Mac instead (faster to build, needs Homebrew).

app="$HOME/Applications/Grabbit.app"
label=no.wiltrus.grabbit
support="$HOME/Library/Application Support/Grabbit"
mkdir -p "$HOME/Applications" "$support"
if [ -n "$folder" ]; then
    mkdir -p "$folder"
    /usr/bin/python3 -I - "$folder" "$support/config.json" <<'PY2'
import json, sys
from pathlib import Path
path = Path(sys.argv[2])
try:
    config = json.loads(path.read_text())
except (OSError, ValueError):
    config = {}
config["folder"] = sys.argv[1]
path.write_text(json.dumps(config, ensure_ascii=False, indent=2))
PY2
fi

scripts/build-app.sh $tools

# Stop the running copy before replacing it.
pkill -x Grabbit 2>/dev/null || true
rm -rf "$app"
ditto build/Grabbit.app "$app"
# Tell macOS about the new copy, so notifications and Finder show the rabbit, not a blank icon.
lsregister=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister
"$lsregister" -u "$PWD/build/Grabbit.app" 2>/dev/null || true
"$lsregister" -f "$app" 2>/dev/null || true

# Older installs started Grabbit with a LaunchAgent. Grabbit now has "Start at login" in its settings.
domain="gui/$(id -u)"
for old in "$label" no.local.stilfangst; do
    plist="$HOME/Library/LaunchAgents/$old.plist"
    if [ -f "$plist" ]; then
        launchctl bootout "$domain/$old" 2>/dev/null || true
        rm -f "$plist"
    fi
done
rm -rf "$HOME/Applications/Stilfangst.app"

open "$app"
echo "Done. Grabbit is in the menu bar. Open Settings there to set the shortcut and folder."
