#!/usr/bin/env python3
"""Makes the icons for Windows (.ico) and macOS (.icns) from the three drawings. Needed only after a drawing has changed.

    sudo apt install librsvg2-bin && pip install pillow
    python3 scripts/icons.py
"""

import io
import subprocess
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "desktop/resources"
DRAWINGS = {"studio": ROOT / "ui/public/icon.svg", "runner": OUT / "runner.svg", "animator": OUT / "animator.svg"}


def draw(svg: Path, size: int, share: float = 1.0) -> Image.Image:
    """The drawing on a clear square; `share` is how much of the square it fills."""
    n = round(size * share / 2) * 2
    png = subprocess.run(["rsvg-convert", "-w", str(n), "-h", str(n), str(svg)], capture_output=True, check=True).stdout
    im = Image.new("RGBA", (size, size))
    im.paste(Image.open(io.BytesIO(png)).convert("RGBA"), ((size - n) // 2, (size - n) // 2))
    return im


for name, svg in DRAWINGS.items():
    for folder in ("win", "mac"):
        (OUT / folder).mkdir(exist_ok=True)
    sizes = [draw(svg, n) for n in (256, 128, 64, 48, 40, 32, 24, 20, 16)]
    sizes[0].save(OUT / f"win/{name}.ico", sizes=[i.size for i in sizes], append_images=sizes[1:])
    sizes = [draw(svg, n, 824 / 1024) for n in (1024, 512, 256, 128, 64, 32)]  # macOS leaves some air around an icon
    sizes[0].save(OUT / f"mac/{name}.icns", append_images=sizes[1:])
    print(name, *(f"{f.name} {f.stat().st_size // 1024} KB" for f in (OUT / f"win/{name}.ico", OUT / f"mac/{name}.icns")))
