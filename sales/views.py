import logging
import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import DatabaseError
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.numbers import ZERO_MONEY, parse_quantity
from core.roles import permission_required
from inventory.models import Product
from inventory.services import validate_quantity_for_unit

from . import services
from .models import Sale, SaleLineItem

logger = logging.getLogger(__name__)

CART_KEY = "pos_cart"
CART_TOKEN_KEY = "pos_cart_token"


def _cart(request) -> dict:
    return request.session.get(CART_KEY, {})


def _cart_token(request) -> uuid.UUID:
    token = request.session.get(CART_TOKEN_KEY)
    if not token:
        token = str(uuid.uuid4())
        request.session[CART_TOKEN_KEY] = token
    return uuid.UUID(token)


def _reset_cart(request) -> None:
    request.session[CART_KEY] = {}
    request.session["pos_discount"] = "0.00"
    request.session[CART_TOKEN_KEY] = str(uuid.uuid4())


def _error_messages(request, exc: ValidationError) -> None:
    for message in exc.messages:
        messages.error(request, message)


@login_required
def pos_counter(request):
    """
    POS counter screen where cashiers search products, manage cart in session,
    and complete counter sales. Prices shown are always the current prices.
    """
    cart = _cart(request)
    _cart_token(request)
    products_qs = Product.objects.filter(is_active=True).order_by("name")

    q = request.GET.get("q", "").strip()
    if q:
        products_qs = products_qs.filter(
            Q(name__icontains=q)
            | Q(sku__icontains=q)
            | Q(brand__icontains=q)
        )[:15]
    else:
        products_qs = products_qs[:12]  # Default quick-select items

    cart_products = Product.objects.in_bulk([int(pid) for pid in cart if pid.isdigit()])
    cart_items = []
    subtotal = ZERO_MONEY
    removed = []
    for pid, item in list(cart.items()):
        product = cart_products.get(int(pid)) if pid.isdigit() else None
        if product is None or not product.is_active:
            removed.append(pid)
            continue
        qty = Decimal(str(item["quantity"]))
        line_total = qty * product.selling_price
        subtotal += line_total
        cart_items.append({
            "product": product,
            "quantity": qty,
            "selling_price": product.selling_price,
            "line_total": line_total,
        })
    if removed:
        for pid in removed:
            cart.pop(pid, None)
        request.session[CART_KEY] = cart
        messages.warning(request, "A product that is no longer available was removed from the cart.")

    discount = Decimal(str(request.session.get("pos_discount", "0.00")))
    if discount > subtotal:
        discount = subtotal
    grand_total = subtotal - discount

    context = {
        "products": products_qs,
        "cart_items": cart_items,
        "subtotal": subtotal,
        "discount": discount,
        "grand_total": grand_total,
        "q": q,
    }
    return render(request, "sales/pos_counter.html", context)


@login_required
@require_POST
def pos_add_item(request, product_id):
    product = get_object_or_404(Product, pk=product_id, is_active=True)
    try:
        qty_add = parse_quantity(request.POST.get("quantity", "1") or "1")
        cart = _cart(request)
        pid = str(product.pk)
        new_qty = Decimal(cart.get(pid, {}).get("quantity", "0")) + qty_add
        validate_quantity_for_unit(product, new_qty)
    except ValidationError as exc:
        _error_messages(request, exc)
        return redirect("sales:pos_counter")

    cart[pid] = {"quantity": str(new_qty)}
    request.session[CART_KEY] = cart
    _cart_token(request)
    if new_qty > product.current_stock:
        messages.warning(
            request,
            f"Only {product.current_stock.normalize()} {product.unit} of {product.name} in stock.",
        )
    messages.success(request, f"Added {product.name} to cart.")
    return redirect("sales:pos_counter")


@login_required
@require_POST
def pos_update_item(request, product_id):
    cart = _cart(request)
    pid = str(product_id)
    if pid in cart:
        if request.POST.get("action") == "remove":
            del cart[pid]
        else:
            try:
                new_qty = parse_quantity(request.POST.get("quantity", "1"))
                validate_quantity_for_unit(get_object_or_404(Product, pk=product_id), new_qty)
                cart[pid] = {"quantity": str(new_qty)}
            except ValidationError as exc:
                _error_messages(request, exc)
        request.session[CART_KEY] = cart
    return redirect("sales:pos_counter")


@login_required
@require_POST
def pos_clear_cart(request):
    _reset_cart(request)
    return redirect("sales:pos_counter")


@login_required
@require_POST
@permission_required("sales.add_sale")
def pos_checkout(request):
    cart = _cart(request)
    lines = [
        services.CartLine(product_id=int(pid), quantity=Decimal(str(item["quantity"])))
        for pid, item in cart.items()
        if pid.isdigit()
    ]
    try:
        sale = services.checkout(
            cashier=request.user,
            lines=lines,
            checkout_token=_cart_token(request),
            payment_method=request.POST.get("payment_method", Sale.PaymentMethod.CASH),
            discount=request.POST.get("discount_amount", "0"),
            customer_name=request.POST.get("customer_name", ""),
            customer_phone=request.POST.get("customer_phone", ""),
            notes=request.POST.get("notes", ""),
        )
    except services.DuplicateCheckout as dup:
        _reset_cart(request)
        messages.info(request, f"This cart was already billed as #{dup.sale.bill_number}.")
        return redirect("sales:sale_detail", pk=dup.sale.pk)
    except ValidationError as exc:
        _error_messages(request, exc)
        return redirect("sales:pos_counter")
    except DatabaseError as exc:
        logger.exception("Checkout refused by database")
        messages.error(request, f"The database refused this sale, nothing was saved: {str(exc).splitlines()[0]}")
        return redirect("sales:pos_counter")

    _reset_cart(request)
    messages.success(request, f"Sale completed successfully! Bill #{sale.bill_number} generated.")
    return redirect("sales:sale_detail", pk=sale.pk)


@login_required
@permission_required("sales.view_sale")
def sale_list(request):
    qs = Sale.objects.with_payment_status().select_related("cashier", "void").order_by("-created_at", "-id")

    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(
            Q(bill_number__icontains=q)
            | Q(customer_name__icontains=q)
            | Q(customer_phone__icontains=q)
        )

    payment_method = request.GET.get("payment", "").strip()
    if payment_method:
        qs = qs.filter(current_payment_method=payment_method)

    filtered_total = qs.filter(void__isnull=True).aggregate(
        total=Coalesce(Sum("total_amount"), ZERO_MONEY)
    )["total"]

    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    context = {
        "page_obj": page_obj,
        "q": q,
        "selected_payment": payment_method,
        "payment_methods": Sale.PaymentMethod.choices,
        "filtered_total": filtered_total,
    }
    return render(request, "sales/sale_list.html", context)


@login_required
@permission_required("sales.view_sale")
def sale_detail(request, pk):
    sale = get_object_or_404(
        Sale.objects.with_payment_status()
        .select_related("cashier", "void")
        .prefetch_related("items__product"),
        pk=pk,
    )
    return render(request, "sales/sale_detail.html", {"sale": sale})


@login_required
@require_POST
@permission_required("sales.void_sale")
def sale_void(request, pk):
    sale = get_object_or_404(Sale, pk=pk)
    try:
        services.void_sale(sale=sale, voided_by=request.user, reason=request.POST.get("reason", ""))
    except ValidationError as exc:
        _error_messages(request, exc)
    except DatabaseError as exc:
        logger.exception("Void refused by database")
        messages.error(request, f"The database refused this void, nothing was changed: {str(exc).splitlines()[0]}")
    else:
        messages.warning(request, f"Bill #{sale.bill_number} has been voided and all items restored to stock.")
    return redirect("sales:sale_detail", pk=sale.pk)


@login_required
@require_POST
@permission_required("sales.add_payment")
def sale_settle_credit(request, pk):
    sale = get_object_or_404(Sale, pk=pk)
    try:
        payment = services.settle_credit(
            sale=sale,
            received_by=request.user,
            method=request.POST.get("payment_method", ""),
        )
    except ValidationError as exc:
        _error_messages(request, exc)
    except DatabaseError as exc:
        logger.exception("Settlement refused by database")
        messages.error(request, f"The database refused this payment, nothing was saved: {str(exc).splitlines()[0]}")
    else:
        messages.success(
            request,
            f"Credit Bill #{sale.bill_number} marked as paid via {payment.get_method_display()}.",
        )
    return redirect("sales:sale_detail", pk=sale.pk)


def _calculate_period_metrics(sales_qs):
    agg = sales_qs.aggregate(
        revenue=Coalesce(Sum("total_amount"), ZERO_MONEY),
        discounts=Coalesce(Sum("discount_amount"), ZERO_MONEY),
        bill_count=Count("id"),
    )
    cost_expr = ExpressionWrapper(
        F("quantity") * F("unit_cost_price"),
        output_field=DecimalField(max_digits=14, decimal_places=2),
    )
    cogs = SaleLineItem.objects.filter(sale__in=sales_qs).aggregate(
        total_cost=Coalesce(Sum(cost_expr), ZERO_MONEY)
    )["total_cost"]

    return {
        "revenue": agg["revenue"],
        "discounts": agg["discounts"],
        "bill_count": agg["bill_count"],
        "cogs": cogs,
        "gross_profit": agg["revenue"] - cogs,
    }


@login_required
@permission_required("sales.view_reports")
def sales_report(request):
    # Day boundaries in Nepal time, not UTC.
    today_start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    thirty_days_ago = today_start - timedelta(days=30)

    all_sales = Sale.objects.active()
    today_sales = all_sales.filter(created_at__gte=today_start)
    month_sales = all_sales.filter(created_at__gte=thirty_days_ago)

    status = (
        all_sales.with_payment_status()
        .values("current_payment_method")
        .annotate(total=Coalesce(Sum("total_amount"), ZERO_MONEY), count=Count("id"))
    )
    by_method = {row["current_payment_method"]: row for row in status}
    payment_summary = [
        {
            "code": code,
            "label": label,
            "total": by_method.get(code, {}).get("total", ZERO_MONEY),
            "count": by_method.get(code, {}).get("count", 0),
        }
        for code, label in Sale.PaymentMethod.choices
    ]

    cost_expr = ExpressionWrapper(
        F("quantity") * F("unit_cost_price"),
        output_field=DecimalField(max_digits=14, decimal_places=2),
    )
    top_products = list(
        SaleLineItem.objects.filter(sale__void__isnull=True)
        .values(
            "product__id",
            "product__sku",
            "product__name",
            "product__unit",
        )
        .annotate(
            total_qty=Coalesce(Sum("quantity"), Decimal("0.000")),
            total_revenue=Coalesce(Sum("line_total"), ZERO_MONEY),
            total_cost=Coalesce(Sum(cost_expr), ZERO_MONEY),
        )
        .order_by("-total_revenue")[:10]
    )
    for item in top_products:
        item["profit"] = item["total_revenue"] - item["total_cost"]

    context = {
        "today": _calculate_period_metrics(today_sales),
        "month": _calculate_period_metrics(month_sales),
        "all_time": _calculate_period_metrics(all_sales),
        "payment_summary": payment_summary,
        "top_products": top_products,
    }
    return render(request, "sales/reports.html", context)
