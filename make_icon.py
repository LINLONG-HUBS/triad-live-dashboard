# -*- coding: utf-8 -*-
"""Generate a clean multi-resolution icon for Triad Live Dashboard."""
from pathlib import Path
import math
from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent / "icon.ico"

S = 512
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
draw = ImageDraw.Draw(img)

# Rounded dark card background
pad = 28
draw.rounded_rectangle(
    [pad, pad, S - pad, S - pad],
    radius=112,
    fill=(17, 22, 36, 255),
    outline=(58, 74, 110, 255),
    width=10,
)

# Subtle inner ring glow
ring_layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
rd = ImageDraw.Draw(ring_layer)
cx, cy, r = S // 2, S // 2, 132
rd.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(138, 156, 212, 150), width=14)
img = Image.alpha_composite(img, ring_layer.filter(ImageFilter.GaussianBlur(10)))
img = Image.alpha_composite(img, ring_layer)

# Four constellation orbs: Agent A (Amber), Agent B (Purple), Agent C (Blue), Human Owner (Crimson)
orbs = [
    (-90, (245, 196, 81)),
    (0, (181, 123, 255)),
    (90, (77, 184, 255)),
    (180, (255, 92, 124)),
]
glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
gd = ImageDraw.Draw(glow)
core = Image.new("RGBA", (S, S), (0, 0, 0, 0))
cd = ImageDraw.Draw(core)

for deg, rgb in orbs:
    rad = math.radians(deg)
    ox = cx + int(r * math.cos(rad))
    oy = cy + int(r * math.sin(rad))
    gd.ellipse([ox - 54, oy - 54, ox + 54, oy + 54], fill=rgb + (180,))
    cd.ellipse(
        [ox - 36, oy - 36, ox + 36, oy + 36],
        fill=rgb + (255,),
        outline=(255, 255, 255, 220),
        width=5,
    )

# Center diamond star
star_pts = [(cx, cy - 36), (cx + 28, cy), (cx, cy + 36), (cx - 28, cy)]
gd.polygon(star_pts, fill=(240, 244, 255, 160))
cd.polygon(star_pts, fill=(240, 245, 255, 245))

img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(18)))
img = Image.alpha_composite(img, core)

img.save(OUT, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
print(f"ICON_OK: {OUT} ({OUT.stat().st_size} B)")
