from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_GET, require_POST

from . import conf, products, reader
from .labels import ACROSS_MAX, CUSTOM_MM, GAP_MM, LAYOUTS, MAX_COPIES, MAX_LABELS, barcode_svg, custom_layout, roll_width
from .templatetags.barcode_tags import money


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


def _number(text, low, high, default):
    """A number typed in the URL, kept between low and high."""
    try:
        value = float(text)
    except (TypeError, ValueError):
        return default
    return min(max(value, low), high) if value == value else default  # NaN is not a number


def _shown(request, name):
    """A sticker part (shop, name, price, code) is printed unless its box is unticked."""
    return request.GET.get(name, "1") == "1"


@login_required
@require_GET
def labels(request):
    """Printable barcode stickers for the chosen products (?ids=1,2,3), with a settings panel
    on the left and a preview of the real pages on the right. labels.js redraws the preview
    as settings change; this view draws the same pages for the first load and without JS."""
    if not conf.can_manage(request.user):
        return HttpResponseForbidden("You are not allowed to print labels.")
    get = request.GET
    ids = []
    for value in get.getlist("ids"):
        ids += [part.strip() for part in value.split(",") if part.strip().isdigit()]

    layout_key = get.get("layout") if get.get("layout") in [*LAYOUTS, "custom"] else "a4-24"
    custom = {
        "w": _number(get.get("cw"), *CUSTOM_MM["w"], 50),
        "h": _number(get.get("ch"), *CUSTOM_MM["h"], 25),
        "kind": "roll" if get.get("ckind") == "roll" else "sheet",
        "across": int(_number(get.get("across"), 1, ACROSS_MAX, 1)),
        "gap": _number(get.get("gap"), *GAP_MM, 2),
    }
    layout = custom_layout(**custom) if layout_key == "custom" else {"gap": 0, **LAYOUTS[layout_key]}
    layout["page_w"] = roll_width(layout)
    # A label printer driver that turns the page: the system turns it back (D47).
    turn = int(get.get("turn")) if get.get("turn") in ("90", "270") else 0
    per_page = layout["cols"] * layout["rows"]
    skip = int(_number(get.get("skip"), 0, per_page - 1, 0)) if layout["kind"] == "sheet" else 0

    stock_field = conf.get("STOCK_FIELD")
    price_field = conf.get("PRICE_FIELD")
    shop_name = conf.get("SHOP_NAME")
    mode = get.get("mode") if get.get("mode") in ("same", "stock", "each") else (
        "stock" if get.get("per_stock") == "1" else "same")  # per_stock: older links
    if mode == "stock" and not stock_field:
        mode = "same"
    copies = int(_number(get.get("copies"), 1, MAX_COPIES, 1))
    show = {
        "shop": bool(shop_name) and _shown(request, "shop"),
        "name": _shown(request, "name"),
        "price": bool(price_field) and _shown(request, "price"),
        "code": _shown(request, "code"),
    }

    by_id = products.model()._default_manager.in_bulk([int(i) for i in ids])
    chosen = [by_id[int(i)] for i in dict.fromkeys(ids) if int(i) in by_id]
    sheet, items, skipped = [], [], []
    for product in chosen:
        value = products.label_value(product)
        svg = barcode_svg(value) if value else None
        if svg is None:
            skipped.append(product)
            continue
        stock = max(int(getattr(product, stock_field) or 0), 0) if stock_field else None
        each = int(_number(get.get(f"q_{product.pk}"), 0, MAX_COPIES, copies))
        count = {"same": copies, "stock": min(max(stock or 0, 1), MAX_COPIES), "each": each}[mode]
        price = getattr(product, price_field) if price_field else None
        item = {
            "id": product.pk,
            "name": getattr(product, conf.get("NAME_FIELD")),
            "price": money(price) if price is not None else None,
            "value": value,
            "stock": stock,
            "each": each,
            "svg": mark_safe(svg),  # built by labels.barcode_svg, which escapes the value
        }
        items.append(item)
        sheet += [item] * count

    slots = [None] * skip + sheet[:MAX_LABELS]
    pages = [slots[start:start + per_page] for start in range(0, len(slots), per_page)]
    if pages:
        pages[-1] += [None] * (per_page - len(pages[-1]))  # empty stickers left on the last sheet or row
    back = conf.get("BACK_URL")
    return render(request, "barcodes/labels.html", {
        "pages": pages,
        "label_count": min(len(sheet), MAX_LABELS),
        "truncated": len(sheet) > MAX_LABELS,
        "max_labels": MAX_LABELS,
        "max_copies": MAX_COPIES,
        "skipped": [products.label_value(p) or str(p) for p in skipped],
        "products": chosen,
        "items": items,
        "items_json": [{k: v for k, v in item.items() if k != "each"} for item in items],
        "ids": ",".join(str(p.pk) for p in chosen),
        "layout_key": layout_key,
        "layout": layout,
        "layouts": LAYOUTS,
        "custom": custom,
        "custom_limits": CUSTOM_MM,
        "across_max": ACROSS_MAX,
        "turn": turn,
        "gap_limits": GAP_MM,
        "skip": skip,
        "slot_numbers": range(1, per_page + 1),
        "mode": mode,
        "copies": copies,
        "can_per_stock": bool(stock_field),
        "show": show,
        "can_show_price": bool(price_field),
        "big_text": get.get("text") == "big",
        "shop_name": shop_name,
        "back_url": reverse(back) if back else None,
    })
