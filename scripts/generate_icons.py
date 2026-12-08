"""Generate multi-resolution Windows (.ico) and macOS (.icns) app icons from assets/logo.png."""

from __future__ import annotations

from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
LOGO_PNG = ROOT / "assets" / "logo.png"
ICON_ICO = ROOT / "assets" / "icon.ico"
ICON_ICNS = ROOT / "assets" / "icon.icns"

ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def generate_icons(src: Path = LOGO_PNG, ico_out: Path = ICON_ICO, icns_out: Path = ICON_ICNS) -> None:
    if not src.is_file():
        raise FileNotFoundError(f"Source logo not found: {src}")

    img = Image.open(src).convert("RGBA")
    # Pad to square if needed while keeping centered aspect ratio
    side = max(img.width, img.height)
    if img.width != img.height:
        square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        square.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
        img = square

    ico_out.parent.mkdir(parents=True, exist_ok=True)
    img.save(ico_out, format="ICO", sizes=ICO_SIZES)
    img.save(icns_out, format="ICNS")
    print(f"Generated {ico_out} ({ico_out.stat().st_size} bytes)")
    print(f"Generated {icns_out} ({icns_out.stat().st_size} bytes)")


if __name__ == "__main__":
    generate_icons()
