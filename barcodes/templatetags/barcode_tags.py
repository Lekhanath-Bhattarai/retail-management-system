"""{% load barcode_tags %}

{% barcode_svg product.barcode %}   inline SVG barcode (EAN-13 or Code 128), or nothing
{{ price|money }}                   "Rs 1,199.00" (currency from BARCODES["CURRENCY"])
"""

from decimal import Decimal, InvalidOperation

from django import template
from django.utils.safestring import mark_safe

from .. import conf, labels

register = template.Library()


@register.simple_tag
def barcode_svg(value):
    svg = labels.barcode_svg(str(value or "").strip()) if value else None
    return mark_safe(svg) if svg else ""


@register.simple_tag
def barcode_screen(value):
    """A barcode to scan off the screen: 2 px per bar module, 80 px tall."""
    svg = labels.barcode_svg(str(value or "").strip(), module_px=2, height_px=80) if value else None
    return mark_safe(svg) if svg else ""


@register.filter
def money(value):
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        return value
    return f"{conf.get('CURRENCY')} {amount:,.2f}"
