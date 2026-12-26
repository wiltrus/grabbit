"""Makes the menu-bar icon from the app icon: the whole rabbit, without the rounded square behind it.
And a large one, for when it is pulled out of the menu bar.

Run from the repo:  uv run --with pillow --with scipy --with numpy python scripts/menubar-icon.py
Writes assets/menubar.png (20 pt high), assets/menubar@2x.png and assets/rabbit.png.
"""
import numpy as np
from PIL import Image
from scipy import ndimage

HEIGHT = 20  # points. The menu bar is 24.

im = Image.open("assets/icon-1024.png").convert("RGBA")


def cut_out(box):
    """The rabbit and its file, nothing cut."""
    c = np.asarray(im.crop(box)).copy()
    # Background: light pixels connected to the edge. The rabbit's outline keeps its inside white.
    labels, _ = ndimage.label(c[..., :3].mean(axis=2) > 200)
    edge = set(labels[0, :]) | set(labels[-1, :]) | set(labels[:, 0]) | set(labels[:, -1])
    c[np.isin(labels, [l for l in edge if l]), 3] = 0
    return Image.fromarray(c)


rabbit = cut_out((205, 155, 820, 870))
for scale, name in ((1, "menubar.png"), (2, "menubar@2x.png")):
    height = HEIGHT * scale
    rabbit.resize((round(rabbit.width * height / rabbit.height), height), Image.LANCZOS).save(f"assets/{name}")
# With room around it. Sources/Heist.swift knows where in this square the ears and the middle are.
cut_out((100, 100, 924, 924)).resize((336, 336), Image.LANCZOS).save("assets/rabbit.png")
