from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, ExpressionWrapper, F, Q, Sum
from django.db.models.fields import DecimalField
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from barcodes.products import find_product
from core.db import ledger_transaction, set_audit_user
from core.roles import permission_required

from . import services
from .forms import CategoryForm, ProductForm, StockAdjustmentForm
from .models import Category, Product, ProductOldCode, ProductPack, StockMovement
from .search import clean_query, search_products, word_match


@login_required
def dashboard(request):
    active_products = Product.objects.filter(is_active=True)

    stock_value_expr = ExpressionWrapper(
        F("current_stock") * F("cost_price"),
        output_field=DecimalField(max_digits=16, decimal_places=2),
    )
    summary = active_products.aggregate(
        total_products=Count("id"),
        low_stock_count=Count("id", filter=Q(current_stock__lte=F("reorder_threshold"))),
        out_of_stock_count=Count("id", filter=Q(current_stock=Decimal("0.000"))),
        total_inventory_cost=Sum(stock_value_expr),
    )

    low_stock_products = (
        active_products.select_related("category")
        .filter(current_stock__lte=F("reorder_threshold"))
        .order_by("current_stock", "name")[:8]
    )

    recent_movements = StockMovement.objects.select_related(
        "product", "performed_by"
    ).order_by("-created_at", "-id")[:10]

    context = {
        "total_products": summary["total_products"] or 0,
        "low_stock_count": summary["low_stock_count"] or 0,
        "out_of_stock_count": summary["out_of_stock_count"] or 0,
        "total_inventory_cost": summary["total_inventory_cost"] or Decimal("0.00"),
        "low_stock_products": low_stock_products,
        "recent_movements": recent_movements,
    }
    return render(request, "inventory/dashboard.html", context)


FILTERS = ("q", "category", "stock", "status")


def filtered_products(params):
    """The products the product list shows for these filters (search, category, stock, status)."""
    qs = Product.objects.select_related("category")
    active_filter = params.get("status", "active").strip()
    if active_filter == "active":
        qs = qs.filter(is_active=True)
    elif active_filter == "inactive":
        qs = qs.filter(is_active=False)
    qs = search_products(qs, clean_query(params.get("q", "")))
    category_id = params.get("category", "").strip()
    if category_id.isdigit():
        qs = qs.filter(category_id=int(category_id))
    stock_status = params.get("stock", "").strip()
    if stock_status == "low":
        qs = qs.filter(current_stock__lte=F("reorder_threshold"))
    elif stock_status == "out":
        qs = qs.filter(current_stock=Decimal("0.000"))
    elif stock_status == "in_stock":
        qs = qs.filter(current_stock__gt=Decimal("0.000"))
    return qs


@login_required
@permission_required("inventory.view_product")
def product_list(request):
    q = clean_query(request.GET.get("q", ""))
    category_id = request.GET.get("category", "").strip()
    stock_status = request.GET.get("stock", "").strip()
    active_filter = request.GET.get("status", "active").strip()

    if q:
        # A scanned (or exactly typed) barcode / SKU opens that product.
        scanned = find_product(q)
        if scanned:
            return redirect("inventory:product_detail", pk=scanned.pk)
    qs = filtered_products(request.GET)

    paginator = Paginator(qs, 50)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    categories = Category.objects.filter(is_active=True).order_by("name")

    context = {
        "page_obj": page_obj,
        "categories": categories,
        "q": q,
        "selected_category": category_id,
        "selected_stock": stock_status,
        "selected_status": active_filter,
        "total_matching": paginator.count,
        "filters_query": urlencode({k: v for k, v in request.GET.items() if k in FILTERS}),
    }
    return render(request, "inventory/product_list.html", context)


PRICE_PREVIEW_ROWS = 100


@login_required
@permission_required("inventory.change_product")
def price_change(request):
    """
    Change the prices of the products the product list shows (its filters come along),
    e.g. Berger +5% after a supplier price rise, or selling = cost + 15% (D28).
    First a preview of the new prices, then Apply.
    """
    params = request.POST if request.method == "POST" else request.GET
    products = list(filtered_products(params))
    filters = {k: params.get(k, "") for k in FILTERS}
    choice = {
        "mode": params.get("mode", "change"),
        "target": params.get("target", "selling"),
        "percent": params.get("percent", "").strip(),
        "amount": params.get("amount", "").strip(),
        "round_to": params.get("round_to", ""),
        "packs": params.get("packs", "on" if "mode" not in params else "") == "on",
    }
    preview, error = [], ""
    if choice["percent"] or choice["amount"]:
        try:
            percent = parse_signed(choice["percent"], "Percent")
            amount = parse_signed(choice["amount"], "Amount")
            if request.method == "POST" and params.get("apply") == "1":
                changed = services.change_prices(
                    products, mode=choice["mode"], percent=percent, amount=amount, target=choice["target"],
                    round_to=choice["round_to"], packs=choice["packs"], changed_by=request.user,
                )
                messages.success(request, f"New prices saved for {changed} product(s).")
                return redirect(f"{reverse('inventory:product_list')}?{urlencode(filters)}")
            for product in products:
                selling, cost = services.new_prices(
                    product, mode=choice["mode"], percent=percent, amount=amount,
                    target=choice["target"], round_to=choice["round_to"],
                )
                if (selling, cost) != (product.selling_price, product.cost_price):
                    preview.append((product, selling, cost))
        except ValidationError as exc:
            error = " ".join(exc.messages)
    category = filters["category"]
    return render(request, "inventory/price_change.html", {
        "products_count": len(products),
        "filters": filters,
        "filters_query": urlencode(filters),
        "category": Category.objects.filter(pk=category).first() if category.isdigit() else None,
        "choice": choice,
        "preview": preview[:PRICE_PREVIEW_ROWS],
        "preview_count": len(preview),
        "preview_rows": PRICE_PREVIEW_ROWS,
        "error": error,
        "targets": services.PRICE_TARGETS,
        "round_options": services.ROUND_UP_TO,
    })


def parse_signed(raw: str, label: str) -> Decimal:
    """'5', '-2.5', '' -> Decimal; a clear message otherwise."""
    if not raw:
        return Decimal("0")
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise ValidationError(f"{label}: type a number, e.g. 5 or -5.") from None
    if not value.is_finite() or abs(value) > 1_000_000:
        raise ValidationError(f"{label}: type a number, e.g. 5 or -5.")
    return value


@login_required
@permission_required("inventory.view_product")
def product_search(request):
    """Matches while typing in a product search box (static/js/product-search.js)."""
    q = clean_query(request.GET.get("q", ""))
    products = search_products(Product.objects.filter(is_active=True), q)[:10] if q else []
    results = [
        {
            "name": product.name,
            "sku": product.sku,
            "vendor_code": product.vendor_code,
            "brand": product.brand,
            "unit": product.unit,
            "price": f"{product.selling_price:.2f}",
            "stock": f"{product.current_stock.normalize():f}",
            "in_stock": product.current_stock > 0,
            "url": reverse("inventory:product_detail", args=[product.pk]),
        }
        for product in products
    ]
    return JsonResponse({"q": q, "results": results})


@login_required
@permission_required("inventory.view_product")
def product_detail(request, pk):
    product = get_object_or_404(Product.objects.select_related("category"), pk=pk)
    
    movements_qs = product.stock_movements.select_related("performed_by", "sale").order_by(
        "-created_at", "-id"
    )

    movement_type = request.GET.get("type", "").strip()
    if movement_type:
        movements_qs = movements_qs.filter(movement_type=movement_type)

    paginator = Paginator(movements_qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    for m in page_obj:
        m.related_sale_pk = m.sale_id

    context = {
        "product": product,
        "shop_barcode": services.is_shop_barcode(product.barcode, product),
        "history": services.product_history(product),  # "" = it may be deleted (D41)
        "page_obj": page_obj,
        "movement_types": StockMovement.MovementType.choices,
        "selected_type": movement_type,
    }
    return render(request, "inventory/product_detail.html", context)


@login_required
@permission_required("inventory.add_product")
def product_create(request):
    # Duplicate: ?copy=<id> fills the form from that product, its selling units come
    # along on save (D28, D30, D38). The name is filled in as it is; the form refuses it
    # until it is changed, so the result is a new product with its own name.
    source = None
    copy_id = request.POST.get("copy_units_from", "") if request.method == "POST" else request.GET.get("copy", "")
    if copy_id.isdigit():
        source = Product.objects.filter(pk=copy_id).first()
    if request.method == "POST":
        form = ProductForm(request.POST)
        if form.is_valid():
            product = services.create_product(
                form.save(commit=False),
                opening_stock=form.cleaned_data.get("opening_stock") or Decimal("0.000"),
                created_by=request.user,
                sku_name=form.cleaned_data.get("sku_name", ""),
                units_from=source,
            )
            messages.success(
                request,
                f"Product '{product.name}' ({product.sku}) created successfully.",
            )
            return redirect("inventory:product_detail", pk=product.pk)
    elif source:
        form = ProductForm(initial={
            "name": source.name, "sku_name": services.sku_name_of(source.sku),
            "category": source.category_id, "brand": source.brand, "model_number": source.model_number,
            "vendor_code": source.vendor_code, "unit": source.unit,
            "cost_price": source.cost_price, "selling_price": source.selling_price,
            "reorder_threshold": source.reorder_threshold, "description": source.description, "is_active": True,
        })
    else:
        form = ProductForm()

    return render(
        request,
        "inventory/product_form.html",
        {"form": form, "is_edit": False, "source": source},
    )


@login_required
@require_POST
@permission_required("inventory.delete_product")
def product_delete(request, pk):
    """Delete a product that was never used (D41); the page offers Turn Off for the others."""
    product = get_object_or_404(Product, pk=pk)
    try:
        services.delete_product(product, deleted_by=request.user)
    except ValidationError as exc:
        for message in exc.messages:
            messages.error(request, message)
        return redirect("inventory:product_detail", pk=pk)
    messages.success(request, f"Product '{product.name}' ({product.sku}) deleted.")
    return redirect("inventory:product_list")


@login_required
@require_POST
@permission_required("inventory.change_product")
def product_status(request, pk):
    """Turn a product off or on. Off: not sold, not found by search or scan; its bills stay."""
    product = get_object_or_404(Product, pk=pk)
    active = request.POST.get("active") == "1"
    services.set_active(product, active, changed_by=request.user)
    messages.success(request, f"'{product.name}' is turned {'on' if active else 'off'}.")
    return redirect("inventory:product_detail", pk=pk)


@login_required
@permission_required("inventory.change_product")
@require_POST
def old_code_remove(request, pk, code_pk):
    """Free a former SKU so another product may use it (D17). Recorded, never deleted."""
    old_code = get_object_or_404(ProductOldCode, pk=code_pk, product_id=pk)
    try:
        services.remove_old_code(old_code, removed_by=request.user)
    except ValidationError as exc:
        for message in exc.messages:
            messages.error(request, message)
    else:
        messages.success(
            request,
            f"Old code {old_code.code} removed. Labels with it no longer scan; another product may use it now.",
        )
    return redirect("inventory:product_detail", pk=pk)


@login_required
@require_POST
@permission_required("inventory.change_product")
def pack_save(request, pk, pack_pk=None):
    """Add a selling unit such as 'box of 100', or change one (D23)."""
    product = get_object_or_404(Product, pk=pk)
    pack = get_object_or_404(ProductPack, pk=pack_pk, product=product, is_active=True) if pack_pk else None
    try:
        pack = services.save_pack(
            product, name=request.POST.get("name", ""), contains=request.POST.get("contains", ""),
            selling_price=request.POST.get("selling_price", ""), changed_by=request.user, pack=pack,
        )
    except ValidationError as exc:
        for message in exc.messages:
            messages.error(request, message)
    else:
        messages.success(request, f"Saved: {pack} at NPR {pack.selling_price}.")
    return redirect(f"{reverse('inventory:product_detail', args=[pk])}#packs")


@login_required
@require_POST
@permission_required("inventory.change_product")
def pack_remove(request, pk, pack_pk):
    pack = get_object_or_404(ProductPack, pk=pack_pk, product_id=pk, is_active=True)
    services.turn_off_pack(pack, changed_by=request.user)
    messages.success(request, f"'{pack.name}' is no longer offered for {pack.product.name}. Old bills keep it.")
    return redirect(f"{reverse('inventory:product_detail', args=[pk])}#packs")


def _popup(request) -> bool:
    """Edit and Adjust Stock opened over the page (static/js/popup-form.js): the form alone,
    and on success an empty reply; the page then reloads and shows the message."""
    return request.headers.get("X-Popup") == "1"


@login_required
@permission_required("inventory.change_product")
def product_edit(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == "POST":
        form = ProductForm(request.POST, instance=product)
        if form.is_valid():
            product = services.update_product(form.save(commit=False), changed_by=request.user)
            messages.success(
                request,
                f"Product '{product.name}' ({product.sku}) updated successfully.",
            )
            if _popup(request):
                return HttpResponse(status=204)
            return redirect("inventory:product_detail", pk=product.pk)
    else:
        form = ProductForm(instance=product)

    return render(
        request,
        "inventory/_product_form.html" if _popup(request) else "inventory/product_form.html",
        {"form": form, "product": product, "is_edit": True},
    )


@login_required
@permission_required("inventory.adjust_stock")
def stock_adjust(request, pk):
    product = get_object_or_404(Product.objects.select_related("category"), pk=pk)
    if request.method == "POST":
        form = StockAdjustmentForm(request.POST)
        if form.is_valid():
            movement_type, signed_qty = form.get_movement_type_and_signed_quantity()
            try:
                movement = product.record_stock_movement(
                    movement_type=movement_type,
                    quantity_change=signed_qty,
                    reason=form.cleaned_data["reason"],
                    reference=form.cleaned_data.get("reference", ""),
                    notes=form.cleaned_data.get("notes", ""),
                    performed_by=request.user,
                )
                messages.success(
                    request,
                    f"Stock updated for {product.sku}: {movement.previous_quantity} -> "
                    f"{movement.new_quantity} {product.unit}.",
                )
                if _popup(request):
                    return HttpResponse(status=204)
                return redirect("inventory:product_detail", pk=product.pk)
            except ValidationError as exc:
                form.add_error(None, exc.message if hasattr(exc, "message") else "; ".join(exc.messages))
    else:
        form = StockAdjustmentForm()

    return render(
        request,
        "inventory/_stock_adjust_form.html" if _popup(request) else "inventory/stock_adjust.html",
        {"product": product, "form": form},
    )


@login_required
def category_list(request):
    if request.method == "POST":
        if not request.user.has_perm("inventory.add_category"):
            messages.error(request, "You do not have permission to do that. Ask a manager.")
            return redirect("inventory:category_list")
        form = CategoryForm(request.POST)
        if form.is_valid():
            with ledger_transaction():
                set_audit_user(request.user.pk)
                category = form.save()
            messages.success(request, f"Category '{category.name}' added.")
            return redirect("inventory:category_list")
    else:
        form = CategoryForm()

    categories = Category.objects.annotate(product_count=Count("products")).order_by("name")
    return render(
        request,
        "inventory/category_list.html",
        {"categories": categories, "form": form},
    )


@login_required
@require_POST
@permission_required("inventory.change_category")
def category_status(request, pk):
    """The Status dropdown on Categories: an inactive category is hidden when choosing one for a product."""
    category = get_object_or_404(Category, pk=pk)
    active = request.POST.get("is_active") == "1"
    if category.is_active != active:
        with ledger_transaction():
            set_audit_user(request.user.pk)
            category.is_active = active
            category.save(update_fields=["is_active", "updated_at"])
        messages.success(request, f"Category '{category.name}' is now {'active' if active else 'inactive'}.")
    return redirect("inventory:category_list")


@login_required
@require_POST
@permission_required("inventory.delete_category")
def category_delete(request, pk):
    """Remove a category with no products; one with products is moved off first, or set Inactive."""
    category = get_object_or_404(Category, pk=pk)
    count = category.products.count()
    if count:
        messages.error(
            request,
            f"'{category.name}' still has {count} product{'s' if count != 1 else ''}. Move them to another "
            "category first, or set it to Inactive instead.",
        )
        return redirect("inventory:category_list")
    with ledger_transaction():
        set_audit_user(request.user.pk)
        category.delete()
    messages.success(request, f"Category '{category.name}' removed.")
    return redirect("inventory:category_list")


@login_required
@require_POST
def category_quick_add(request):
    """
    Add a category from the product form without leaving it (searchable
    Category box). Returns the category as JSON; an existing one with the same
    name (any case) is returned instead of a duplicate.
    """
    if not request.user.has_perm("inventory.add_category"):
        return JsonResponse({"error": "You do not have permission to add categories. Ask a manager."}, status=403)
    name = " ".join(request.POST.get("name", "").split())
    existing = Category.objects.filter(name__iexact=name).first()
    if existing:
        if not existing.is_active:
            return JsonResponse(
                {"error": f"Category '{existing.name}' exists but is turned off. Turn it on in Categories."},
                status=400,
            )
        return JsonResponse({"id": existing.pk, "name": existing.name, "created": False})
    form = CategoryForm({"name": name, "description": "", "is_active": True})
    if not form.is_valid():
        return JsonResponse({"error": " ".join(form.errors.get("name", ["Enter a category name."]))}, status=400)
    with ledger_transaction():
        set_audit_user(request.user.pk)
        category = form.save()
    return JsonResponse({"id": category.pk, "name": category.name, "created": True}, status=201)


@login_required
@permission_required("inventory.view_stockmovement")
def movement_list(request):
    qs = StockMovement.objects.select_related("product", "performed_by", "sale").order_by("-created_at", "-id")

    q = clean_query(request.GET.get("q", ""))
    scanned = find_product(q) if q else None
    if scanned:  # a scanned or picked product code: exactly that product's movements
        qs = qs.filter(product=scanned)
    else:
        for word in q.split():  # every word must match the product, the reason or the reference
            qs = qs.filter(word_match(word, "product__") | Q(reason__icontains=word) | Q(reference__icontains=word))

    movement_type = request.GET.get("type", "").strip()
    if movement_type:
        qs = qs.filter(movement_type=movement_type)

    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    for m in page_obj:
        m.related_sale_pk = m.sale_id

    context = {
        "page_obj": page_obj,
        "q": q,
        "movement_types": StockMovement.MovementType.choices,
        "selected_type": movement_type,
    }
    return render(request, "inventory/movement_list.html", context)