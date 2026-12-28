"""Lays out the disk image's window: the picture behind the icons, and where each icon goes.

Usage: layout.py <mounted disk image>
The places match the picture in background.html, so change both together.
"""
import sys
from pathlib import Path

from ds_store import DSStore
from mac_alias import Alias

volume = Path(sys.argv[1])
icons = {"Grabbit.app": (150, 177), "Applications": (440, 177), "How to open Grabbit.txt": (662, 177),
         "Privacy & Security.inetloc": (337, 408)}
missing = [name for name in icons if not (volume / name).exists()]
if missing:
    sys.exit(f"Not on the disk image: {missing}")

# Only the alias. With a bookmark (pBBk) as well, which dmgbuild also writes, Finder on macOS 26 shows
# no picture at all.
picture = Alias.for_file(str(volume / ".background" / "background.tiff")).to_bytes()
with DSStore.open(str(volume / ".DS_Store"), "w+") as store:
    window = store["."]
    window["vSrn"] = ("long", 1)
    window["icvl"] = ("type", b"icnv")
    # Tall enough for people who have Finder's path bar on. It takes 28 points of this.
    window["bwsp"] = {
        "WindowBounds": "{{220, 120}, {780, 615}}", "ShowToolbar": False, "ShowSidebar": False,
        "ContainerShowSidebar": False, "ShowStatusBar": False, "ShowPathbar": False, "ShowTabView": False,
        "PreviewPaneVisibility": False, "SidebarWidth": 180,
    }
    window["icvp"] = {
        "viewOptionsVersion": 1, "arrangeBy": "none", "iconSize": 104.0, "textSize": 12.0,
        "gridSpacing": 100.0, "gridOffsetX": 0.0, "gridOffsetY": 0.0, "scrollPositionX": 0.0,
        "scrollPositionY": 0.0, "labelOnBottom": True, "showIconPreview": False, "showItemInfo": False,
        "backgroundType": 2, "backgroundImageAlias": picture,
        "backgroundColorRed": 1.0, "backgroundColorGreen": 1.0, "backgroundColorBlue": 1.0,
    }
    for name, place in icons.items():
        store[name]["Iloc"] = place
