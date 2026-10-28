"""Pages for the system as a whole: opening it on phones (D18, D22)."""

import json
import sys
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import segno
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.views.decorators.cache import cache_control
from PIL import Image, ImageDraw, ImageFont

from .network import lan_addresses, local_name, site_url

ICON_SIZES = (180, 192, 512)


def shop_name() -> str:
    return settings.BARCODES.get("SHOP_NAME") or "Retail Management"


def _qr(url: str, scale: int) -> str:
    # Made on this PC (segno), no internet. make_qr: always a normal QR code
    # (phone cameras do not read the smaller "Micro QR").
    return mark_safe(segno.make_qr(url, error="m").svg_inline(scale=scale, border=2))


def _addresses(request) -> dict:
    """
    The name address first (never changes), then the number address (any phone).
    Always the http ones: they open on every phone; phones with the shop
    certificate then switch to https by themselves (D22).
    """
    port = (settings.HTTP_PORT or 80) if request.is_secure() else request.get_port()
    numbers = [site_url(address, port) for address in lan_addresses()]
    name = local_name()
    addresses = lan_addresses()
    secure_host = name or (addresses[0] if addresses else None)
    return {
        "name_url": site_url(name, port) if name and numbers else None,
        "number_url": numbers[0] if numbers else None,
        "other_urls": numbers[1:],
        "port": port,
        "secure_url": site_url(secure_host, settings.HTTPS_PORT, "https")
        if settings.HTTPS_PORT and secure_host and numbers else None,
    }


@login_required
def mobile_access(request):
    """'Use on Mobile': QR codes and three simple steps."""
    context = _addresses(request)
    main_url = context["name_url"] or context["number_url"]
    context.update(
        enabled=settings.MOBILE_ACCESS,
        on_mac=sys.platform == "darwin",
        main_url=main_url,
        qr=_qr(main_url, 7) if main_url else None,
        backup_qr=_qr(context["number_url"], 4) if context["name_url"] else None,
    )
    return render(request, "core/mobile_access.html", context)


@login_required
def mobile_card(request):
    """A printable card for the counter: scan with the phone camera to open the system."""
    context = _addresses(request)
    if not context["number_url"]:
        raise Http404("This computer is not connected to a network.")
    main_url = context["name_url"] or context["number_url"]
    context.update(
        shop_name=shop_name(),
        main_url=main_url,
        qr=_qr(main_url, 10),
        backup_qr=_qr(context["number_url"], 5) if context["name_url"] else None,
    )
    return render(request, "core/mobile_card.html", context)


@login_required
def mobile_certificate(request):
    """The shop certificate (public part only) that each phone installs once for https (D22)."""
    path = Path(settings.TLS_DIR or ".", "ca.crt")
    if not settings.TLS_DIR or not path.exists():
        raise Http404("https for phones is not set up on this computer.")
    response = HttpResponse(path.read_bytes(), content_type="application/x-x509-ca-cert")
    response["Content-Disposition"] = 'attachment; filename="shop-certificate.crt"'
    return response


@cache_control(max_age=3600)
def web_manifest(request):
    """Lets 'Add to Home screen' make an app icon with the shop's name."""
    name = shop_name()
    manifest = {
        "name": name,
        "short_name": name,
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#f8fafc",
        "theme_color": "#0f172a",
        "icons": [
            {"src": reverse("app_icon", args=[size]), "sizes": f"{size}x{size}", "type": "image/png"}
            for size in ICON_SIZES if size != 180
        ],
    }
    return HttpResponse(json.dumps(manifest), content_type="application/manifest+json")


@cache_control(max_age=86400)
def app_icon(request, size: int):
    """Home-screen icon: the shop's first letter on the app's dark header colour."""
    if size not in ICON_SIZES:
        raise Http404
    return HttpResponse(_icon_png(size, shop_name()[:1].upper()), content_type="image/png")


@lru_cache(maxsize=8)
def _icon_png(size: int, letter: str) -> bytes:
    image = Image.new("RGB", (size, size), "#0f172a")  # slate-900, as the top bar
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("arialbd.ttf", int(size * 0.58))
    except OSError:
        font = ImageFont.load_default(int(size * 0.58))
    draw.text((size / 2, size / 2), letter, font=font, fill="#ffffff", anchor="mm")
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()
