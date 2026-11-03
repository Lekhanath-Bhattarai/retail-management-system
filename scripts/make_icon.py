"""
Desktop shortcut icon for Windows: the shop's first letter on the app's dark
header colour, as the phone home-screen icon (core/views.py). Run by
install_production.ps1 with the app's Python:

    python scripts/make_icon.py C:\\RMS\\app.ico "Bishal Electronics and Hardware"
"""

import sys

from PIL import Image, ImageDraw, ImageFont


def main(target: str, shop: str) -> None:
    size = 256
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=48, fill="#0f172a")  # slate-900, as the top bar
    try:
        font = ImageFont.truetype("arialbd.ttf", int(size * 0.6))
    except OSError:
        font = ImageFont.load_default(int(size * 0.6))
    draw.text((size / 2, size / 2), (shop.strip()[:1] or "R").upper(), font=font, fill="#ffffff", anchor="mm")
    image.save(target, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "")
