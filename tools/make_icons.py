"""Regenerate Dobby's icon/logo assets from docs/DobbyLogo-source.png (dev-only; needs Pillow)."""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ACCENT, BG = (78, 156, 255), (30, 31, 34)

src = Image.open(ROOT / "docs" / "DobbyLogo-source.png").convert("L")
mask = src.point(lambda v: 255 if v < 128 else 0)          # black silhouette -> opaque
mask = mask.crop(mask.getbbox())
side = int(max(mask.size) * 1.12)
sq = Image.new("L", (side, side), 0)
sq.paste(mask, ((side - mask.width) // 2, (side - mask.height) // 2))


def tinted(color, size):
    m = sq.resize((size, size), Image.NEAREST if size >= 256 else Image.LANCZOS)
    img = Image.new("RGBA", (size, size), color + (0,))
    img.putalpha(m)
    return img


assets = ROOT / "dobby" / "assets"
assets.mkdir(exist_ok=True)
tinted((255, 255, 255), 512).save(assets / "logo_light.png")    # for dark backgrounds
tinted((20, 20, 20), 512).save(ROOT / "docs" / "logo_dark.png")  # for light backgrounds (README)
tinted((255, 255, 255), 512).save(ROOT / "docs" / "logo_light.png")

icon = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
ImageDraw.Draw(icon).rounded_rectangle((0, 0, 511, 511), radius=110, fill=BG + (255,))
icon.alpha_composite(tinted(ACCENT, 400), (56, 64))
icon.save(assets / "icon.png")
icon.save(assets / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("assets written")
