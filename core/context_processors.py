from django.conf import settings


def shop(request):
    """The store's name, address and PAN for every page and the bill (SHOP_NAME / SHOP_ADDRESS / SHOP_PHONE / SHOP_PAN in .env)."""
    return {
        "shop_name": settings.BARCODES.get("SHOP_NAME") or "Retail Management",
        "shop_address": settings.SHOP_ADDRESS,
        "shop_phone": settings.SHOP_PHONE,
        "shop_pan": settings.SHOP_PAN,
        "bill_paper": settings.BILL_PAPER,
    }


def https(request):
    """The https port for phones (D22), 0 when off; base.html uses it to switch phones over."""
    return {"https_port": settings.HTTPS_PORT}


def backups(request):
    """The owner sees a warning on every page when the newest backup is over a day old (D32)."""
    from . import backups as bk

    user = getattr(request, "user", None)
    if not (user and user.has_perm("core.manage_backups") and bk.enabled()):
        return {}
    return {"backup_overdue": bk.overdue(bk.newest_backup_age_hours())}
