from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, ExpressionWrapper, F, Q, Sum
from django.db.models.fields import DecimalField
from django.shortcuts import get_object_or_404, redirect, render

from sales.models import Sale
from .forms import CategoryForm, ProductForm, StockAdjustmentForm
from .models import Category, Product, StockMovement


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


@login_required
def product_list(request):
    qs = Product.objects.select_related("category")

    q = request.GET.get("q", "").strip()
    category_id = request.GET.get("category", "").strip()
    stock_status = request.GET.get("stock", "").strip()
    active_filter = request.GET.get("status", "active").strip()

    if active_filter == "active":
        qs = qs.filter(is_active=True)
    elif active_filter == "inactive":
        qs = qs.filter(is_active=False)

    if q:
        qs = qs.filter(
            Q(name__icontains=q)
            | Q(sku__icontains=q)
            | Q(brand__icontains=q)
            | Q(model_number__icontains=q)
        )

    if category_id.isdigit():
        qs = qs.filter(category_id=int(category_id))

    if stock_status == "low":
        qs = qs.filter(current_stock__lte=F("reorder_threshold"))
    elif stock_status == "out":
        qs = qs.filter(current_stock=Decimal("0.000"))
    elif stock_status == "in_stock":
        qs = qs.filter(current_stock__gt=Decimal("0.000"))

    qs = qs.order_by("name")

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
    }
    return render(request, "inventory/product_list.html", context)


@login_required
def product_detail(request, pk):
    product = get_object_or_404(Product.objects.select_related("category"), pk=pk)
    
    movements_qs = product.stock_movements.select_related("performed_by").order_by(
        "-created_at", "-id"
    )

    movement_type = request.GET.get("type", "").strip()
    if movement_type:
        movements_qs = movements_qs.filter(movement_type=movement_type)

    paginator = Paginator(movements_qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    bill_refs = [m.reference for m in page_obj if m.reference and m.reference.startswith("BILL-")]
    sales_map = {s.bill_number: s.pk for s in Sale.objects.filter(bill_number__in=bill_refs)}

    for m in page_obj:
        m.related_sale_pk = sales_map.get(m.reference) if m.reference else None

    context = {
        "product": product,
        "page_obj": page_obj,
        "movement_types": StockMovement.MovementType.choices,
        "selected_type": movement_type,
    }
    return render(request, "inventory/product_detail.html", context)


@login_required
def product_create(request):
    if request.method == "POST":
        form = ProductForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                product = form.save()
                opening_stock = form.cleaned_data.get("opening_stock") or Decimal("0.000")
                if opening_stock > Decimal("0.000"):
                    product.record_stock_movement(
                        movement_type=StockMovement.MovementType.OPENING,
                        quantity_change=opening_stock,
                        reason="Opening stock recorded at product creation",
                        performed_by=request.user,
                    )
            messages.success(
                request,
                f"Product '{product.name}' ({product.sku}) created successfully.",
            )
            return redirect("inventory:product_detail", pk=product.pk)
    else:
        form = ProductForm()

    return render(
        request,
        "inventory/product_form.html",
        {"form": form, "is_edit": False},
    )


@login_required
def product_edit(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == "POST":
        form = ProductForm(request.POST, instance=product)
        if form.is_valid():
            product = form.save()
            messages.success(
                request,
                f"Product '{product.name}' ({product.sku}) updated successfully.",
            )
            return redirect("inventory:product_detail", pk=product.pk)
    else:
        form = ProductForm(instance=product)

    return render(
        request,
        "inventory/product_form.html",
        {"form": form, "product": product, "is_edit": True},
    )


@login_required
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
                return redirect("inventory:product_detail", pk=product.pk)
            except ValidationError as exc:
                form.add_error(None, exc.message if hasattr(exc, "message") else "; ".join(exc.messages))
    else:
        form = StockAdjustmentForm()

    return render(
        request,
        "inventory/stock_adjust.html",
        {"product": product, "form": form},
    )


@login_required
def category_list(request):
    if request.method == "POST":
        form = CategoryForm(request.POST)
        if form.is_valid():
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
def movement_list(request):
    qs = StockMovement.objects.select_related("product", "performed_by").order_by("-created_at", "-id")

    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(
            Q(product__name__icontains=q)
            | Q(product__sku__icontains=q)
            | Q(reason__icontains=q)
            | Q(reference__icontains=q)
        )

    movement_type = request.GET.get("type", "").strip()
    if movement_type:
        qs = qs.filter(movement_type=movement_type)

    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    bill_refs = [m.reference for m in page_obj if m.reference and m.reference.startswith("BILL-")]
    sales_map = {s.bill_number: s.pk for s in Sale.objects.filter(bill_number__in=bill_refs)}

    for m in page_obj:
        m.related_sale_pk = sales_map.get(m.reference) if m.reference else None

    context = {
        "page_obj": page_obj,
        "q": q,
        "movement_types": StockMovement.MovementType.choices,
        "selected_type": movement_type,
    }
    return render(request, "inventory/movement_list.html", context)