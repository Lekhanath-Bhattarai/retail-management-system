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


# "sheet": stickers on an A4 page (cols × rows of them); "roll": a label printer, one row of the
# roll per page: `cols` stickers side by side with `gap` mm between them (D47).
LAYOUTS = {
    "a4-24": {"title": "A4 sheet, 24 stickers", "detail": "3 across, 8 down · each 70 × 37 mm",
              "kind": "sheet", "cols": 3, "rows": 8, "w": 70, "h": 37},
    "a4-40": {"title": "A4 sheet, 40 stickers", "detail": "4 across, 10 down · each 52.5 × 29.7 mm",
              "kind": "sheet", "cols": 4, "rows": 10, "w": 52.5, "h": 29.7},
    "roll-50x25": {"title": "Label printer, 50 × 25 mm", "detail": "A roll of single stickers",
                   "kind": "roll", "cols": 1, "rows": 1, "w": 50, "h": 25},
    "roll-38x25": {"title": "Label printer, 38 × 25 mm", "detail": "A roll of small single stickers",
                   "kind": "roll", "cols": 1, "rows": 1, "w": 38, "h": 25},
}
A4_MM = (210, 297)
CUSTOM_MM = {"w": (20, 210), "h": (10, 297)}  # smallest and largest custom sticker
ACROSS_MAX = 4  # stickers side by side on a roll
GAP_MM = (0, 10)  # space between them
MAX_LABELS = 600
MAX_COPIES = 100


def custom_layout(w, h, kind, across=1, gap=0):
    """A sticker size typed by the user. On A4 as many fit as the page allows, centred.
    On a roll: `across` stickers side by side (a 2-across roll), `gap` mm apart."""
    w = min(max(w, CUSTOM_MM["w"][0]), CUSTOM_MM["w"][1])
    h = min(max(h, CUSTOM_MM["h"][0]), CUSTOM_MM["h"][1])
    if kind == "roll":
        across = int(min(max(across, 1), ACROSS_MAX))
        gap = min(max(gap, GAP_MM[0]), GAP_MM[1]) if across > 1 else 0
        return {"title": "My own size", "kind": "roll", "cols": across, "rows": 1, "w": w, "h": h, "gap": gap}
    return {"title": "My own size", "kind": "sheet", "w": w, "h": h, "gap": 0,
            "cols": max(int((A4_MM[0] + .01) // w), 1), "rows": max(int((A4_MM[1] + .01) // h), 1)}


def roll_width(layout):
    """Width of one printed page on a roll: the stickers of a row and the gaps between them."""
    return layout["cols"] * layout["w"] + (layout["cols"] - 1) * layout.get("gap", 0)
