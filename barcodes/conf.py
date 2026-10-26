"""Settings. Put a BARCODES dict in the host project's settings.py, for example:

    BARCODES = {
        "PRODUCT_MODEL": "inventory.Product",
        "PRICE_FIELD": "selling_price",
        "BRAND_FIELD": "brand",
        "DETAIL_URL": "inventory:product_detail",
        "SHOP_NAME": "My Shop",
    }

Only PRODUCT_MODEL is required; everything else has a default below.
"""

from django.conf import settings
from django.utils.module_loading import import_string

DEFAULTS = {
    "PRODUCT_MODEL": None,       # "app_label.ModelName" of the products
    "BARCODE_FIELD": "barcode",  # printed/manufacturer barcode
    "CODE_FIELD": "code",        # shop's own product code (matched ignoring case); None if there is none
    "NAME_FIELD": "name",
    "PRICE_FIELD": None,         # shown on labels, e.g. "selling_price"
    "BRAND_FIELD": None,         # helps text reading guess the brand, e.g. "brand"
    "STOCK_FIELD": None,         # enables "one label per item in stock", e.g. "stock_quantity"
    "SEARCH_FIELDS": None,       # searched with text read from a photo; default: name, code, barcode, brand
    "ACTIVE_FILTER": {},         # only these products are found by scans, e.g. {"is_active": True}
    "DETAIL_URL": None,          # URL name that takes the product pk, e.g. "inventory:product_detail"
    "BACK_URL": None,            # URL name for the "← Back" link on the label page
    "SHOP_NAME": "",             # printed at the top of each label
    "CURRENCY": "Rs",
    "CAN_MANAGE": None,          # dotted path to f(user) -> bool; default: staff or superuser
    "EXTRA_LOOKUP": None,        # dotted path to f(code) -> product or None, tried when no product has the code
}


def get(name):
    return getattr(settings, "BARCODES", {}).get(name, DEFAULTS[name])


def can_manage(user):
    """May this user print labels?"""
    check = get("CAN_MANAGE")
    if check:
        return bool(import_string(check)(user))
    return user.is_active and (user.is_staff or user.is_superuser)
