"""Barcode labels for shelves and products.

python-barcode does the encoding (bar patterns, check digits); we draw a compact SVG that
scales to any label size and prints sharp. A valid EAN-13 is printed as EAN-13, anything
else as Code 128. This module does not need Django.
"""

from html import escape

import barcode

QUIET_ZONE = 10  # blank modules each side; scanners need this margin


def is_valid_ean13(value):
    if len(value) != 13 or not value.isdigit():
        return False
    digits = [int(d) for d in value]
    total = sum(digits[0:12:2]) + 3 * sum(digits[1:12:2])
    return (10 - total % 10) % 10 == digits[12]


def symbology(value):
    return "ean13" if is_valid_ean13(value) else "code128"


def bar_pattern(value):
    """'1' = bar, '0' = space, one character per module. None if the value cannot be encoded."""
    try:
        return barcode.get(symbology(value), value).build()[0]
    except Exception:  # e.g. characters Code 128 cannot carry
        return None


def barcode_svg(value, module_px=None, height_px=None):
    """Inline SVG barcode (a str), or None. Width follows the label; bars stay sharp when printed.

    With module_px the barcode has a fixed size instead: every bar a whole number of screen
    pixels, so a scanner or phone camera reads it straight off the monitor.
    """
    pattern = bar_pattern(value)
    if not pattern:
        return None
    bars = []
    x = 0
    while x < len(pattern):
        if pattern[x] == "1":
            start = x
            while x < len(pattern) and pattern[x] == "1":
                x += 1
            bars.append(f'<rect x="{start + QUIET_ZONE}" width="{x - start}" height="1"/>')
        else:
            x += 1
    width = len(pattern) + 2 * QUIET_ZONE
    size = f'width="{width * module_px}" height="{height_px}" ' if module_px and height_px else ""
    return (
        f'<svg class="barcode" {size}viewBox="0 0 {width} 1" preserveAspectRatio="none" '
        f'shape-rendering="crispEdges" role="img" aria-label="Barcode {escape(value)}">'
        f'<rect width="{width}" height="1" fill="#fff"/><g fill="#000">{"".join(bars)}</g></svg>'
    )


# The shop's sticker roll (D47, D48): Xprinter XP-365B, 35 × 25 mm stickers, 2 side by side,
# 2 mm apart. One row of the roll is one printed page (72 × 25 mm), so the printer driver's
# paper is that row (PRINTERS.md). TO USE ANOTHER ROLL: change these numbers.
ROLL = {"kind": "roll", "cols": 2, "rows": 1, "w": 35, "h": 25, "gap": 2}
# "side": which sticker of each row is printed when only one is (the other stays empty).
LAYOUTS = {
    "both": {**ROLL, "title": "Both stickers", "detail": "Fills the left and right sticker of each row"},
    "left": {**ROLL, "title": "Left sticker only", "side": "left",
             "detail": "Only the left sticker of each row; the right one stays empty"},
    "right": {**ROLL, "title": "Right sticker only", "side": "right",
              "detail": "Only the right sticker of each row; the left one stays empty"},
}
OLD_LAYOUTS = {"single": "left"}  # older links and bookmarks
MAX_LABELS = 600
MAX_COPIES = 100


def roll_width(layout):
    """Width of one printed page on the roll: the stickers of a row and the gaps between them."""
    return layout["cols"] * layout["w"] + (layout["cols"] - 1) * layout["gap"]
