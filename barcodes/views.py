from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_GET, require_POST

from . import conf, products, reader
from .labels import LAYOUTS, MAX_COPIES, MAX_LABELS, barcode_svg


def _photo(request):
    uploaded = request.FILES.get("photo")
    if not uploaded:
        raise reader.PhotoError("No photo received.")
    return uploaded


@login_required
@require_POST
def photo_find(request):
    """Search by photo: a barcode in the photo finds the product directly; otherwise the
    printed text is used to find the closest products."""
    try:
        reading = reader.read_photo(_photo(request), want_text="auto")
    except reader.PhotoError as error:
        return JsonResponse({"error": str(error)}, status=400)
    for _kind, text in reading.barcodes:
        match = products.find_product(text)
        if match:
            return JsonResponse({"barcode": text, "match": products.to_json(match)})
    results = products.search_by_words(reading.words) if reading.words else []
    return JsonResponse({
        "barcode": reading.barcode,
        "match": None,
        "text": " · ".join(reading.lines[:6]),
        "count": len(results),
        "results": [products.to_json(p) for p in results],
        "ocr_available": reading.ocr_available,
    })


@login_required
@require_POST
def frame_find(request):
    """Live scanning where the browser cannot read barcodes itself (Windows, iPhone): the
    camera sends a frame a few times a second, and the first barcode read is the answer.
    Barcodes only, no text reading, so each frame takes a few hundredths of a second."""
    try:
        codes = reader.read_barcodes(reader.open_image(_photo(request)))
    except reader.PhotoError as error:
        return JsonResponse({"error": str(error)}, status=400)
    for _kind, text in codes:
        match = products.find_product(text)
        if match:
            return JsonResponse({"barcode": text, "match": products.to_json(match)})
    return JsonResponse({"barcode": codes[0][1] if codes else "", "match": None})


@login_required
@require_GET
def lookup(request):
    """A typed or USB-scanned code: the matching product, or 404."""
    product = products.find_product(request.GET.get("code", ""))
    if not product:
        return JsonResponse({"match": None}, status=404)
    return JsonResponse({"match": products.to_json(product)})


@login_required
@require_GET
def labels(request):
    """Printable barcode labels for the chosen products (?ids=1,2,3)."""
    if not conf.can_manage(request.user):
        return HttpResponseForbidden("You are not allowed to print labels.")
    ids = []
    for value in request.GET.getlist("ids"):
        ids += [part.strip() for part in value.split(",") if part.strip().isdigit()]
    layout_key = request.GET.get("layout") if request.GET.get("layout") in LAYOUTS else "a4-24"
    copies_text = request.GET.get("copies", "1")
    stock_field = conf.get("STOCK_FIELD")
    per_stock = bool(stock_field) and request.GET.get("per_stock") == "1"
    price_field = conf.get("PRICE_FIELD")
    show_price = bool(price_field) and request.GET.get("price", "1") == "1"
    copies = min(max(int(copies_text), 1), MAX_COPIES) if copies_text.isdigit() else 1

    by_id = products.model()._default_manager.in_bulk([int(i) for i in ids])
    chosen = [by_id[int(i)] for i in dict.fromkeys(ids) if int(i) in by_id]
    sheet, skipped = [], []
    for product in chosen:
        value = products.label_value(product)
        svg = barcode_svg(value) if value else None
        if svg is None:
            skipped.append(product)
            continue
        count = copies
        if per_stock:
            whole = int(getattr(product, stock_field) or 0)
            count = min(max(whole, 1), MAX_COPIES)
        item = {
            "name": getattr(product, conf.get("NAME_FIELD")),
            "price": getattr(product, price_field) if show_price else None,
            "value": value,
            "svg": mark_safe(svg),  # built by labels.barcode_svg, which escapes the value
        }
        sheet += [item] * count
    back = conf.get("BACK_URL")
    return render(request, "barcodes/labels.html", {
        "labels": sheet[:MAX_LABELS],
        "truncated": len(sheet) > MAX_LABELS,
        "skipped": [products.label_value(p) or str(p) for p in skipped],
        "products": chosen,
        "ids": ",".join(str(p.pk) for p in chosen),
        "layout_key": layout_key,
        "layout": LAYOUTS[layout_key],
        "layouts": LAYOUTS,
        "copies": copies,
        "per_stock": per_stock,
        "can_per_stock": bool(stock_field),
        "show_price": show_price,
        "can_show_price": bool(price_field),
        "shop_name": conf.get("SHOP_NAME"),
        "currency": conf.get("CURRENCY"),
        "back_url": reverse(back) if back else None,
    })
