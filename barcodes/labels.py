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


LAYOUTS = {
    "a4-24": {"label": "A4 sheet · 24 labels (3 × 8, 70 × 37 mm)", "page": "A4", "cols": 3, "w": 70, "h": 37},
    "a4-40": {"label": "A4 sheet · 40 labels (4 × 10, 52.5 × 29.7 mm)", "page": "A4", "cols": 4, "w": 52.5, "h": 29.7},
    "roll-50x25": {"label": "Label printer roll · 50 × 25 mm", "page": "50mm 25mm", "cols": 1, "w": 50, "h": 25},
    "roll-38x25": {"label": "Label printer roll · 38 × 25 mm", "page": "38mm 25mm", "cols": 1, "w": 38, "h": 25},
}
MAX_LABELS = 600
MAX_COPIES = 100
