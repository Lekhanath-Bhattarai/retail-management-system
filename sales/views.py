from datetime import timedelta
from decimal import Decimal
import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from inventory.models import Product, StockMovement
from .models import Sale, SaleLineItem


@login_required
def pos_counter(request):
    """
    POS counter screen where cashiers search products, manage cart in session,
    and complete counter sales.
    """
    cart = request.session.get("pos_cart", {})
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

    # Calculate cart totals
    cart_items = []
    subtotal = Decimal("0.00")

    for product_id_str, item_data in cart.items():
        try:
            product = Product.objects.get(pk=int(product_id_str), is_active=True)
            qty = Decimal(str(item_data["quantity"]))
            price = Decimal(str(item_data["selling_price"]))
            line_total = qty * price
            subtotal += line_total
            cart_items.append({
                "product": product,
                "quantity": qty,
                "selling_price": price,
                "line_total": line_total,
            })
        except (Product.DoesNotExist, KeyError, ValueError):
            continue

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
def pos_add_item(request, product_id):
    product = get_object_or_404(Product, pk=product_id, is_active=True)
    cart = request.session.get("pos_cart", {})
    pid_str = str(product.pk)

    try:
        qty_add = Decimal(request.POST.get("quantity", "1"))
        if qty_add <= 0:
            qty_add = Decimal("1")
    except (ValueError, TypeError):
        qty_add = Decimal("1")

    if pid_str in cart:
        current_qty = Decimal(str(cart[pid_str]["quantity"]))
        cart[pid_str]["quantity"] = str(current_qty + qty_add)
    else:
        cart[pid_str] = {
            "quantity": str(qty_add),
            "selling_price": str(product.selling_price),
        }

    request.session["pos_cart"] = cart
    messages.success(request, f"Added {product.name} to cart.")
    return redirect("sales:pos_counter")


@login_required
def pos_update_item(request, product_id):
    cart = request.session.get("pos_cart", {})
    pid_str = str(product_id)

    if pid_str in cart:
        if request.method == "POST":
            action = request.POST.get("action")
            if action == "remove":
                del cart[pid_str]
            else:
                try:
                    new_qty = Decimal(request.POST.get("quantity", "1"))
                    if new_qty > 0:
                        cart[pid_str]["quantity"] = str(new_qty)
                    else:
                        del cart[pid_str]
                except (ValueError, TypeError):
                    pass
        request.session["pos_cart"] = cart
    return redirect("sales:pos_counter")


@login_required
def pos_clear_cart(request):
    request.session["pos_cart"] = {}
    request.session["pos_discount"] = "0.00"
    return redirect("sales:pos_counter")


@login_required
@transaction.atomic
def pos_checkout(request):
    cart = request.session.get("pos_cart", {})
    if not cart:
        messages.error(request, "Cannot checkout an empty cart.")
        return redirect("sales:pos_counter")

    customer_name = request.POST.get("customer_name", "Walk-in Customer").strip() or "Walk-in Customer"
    customer_phone = request.POST.get("customer_phone", "").strip()
    payment_method = request.POST.get("payment_method", Sale.PaymentMethod.CASH)
    notes = request.POST.get("notes", "").strip()

    try:
        discount_amount = Decimal(request.POST.get("discount_amount", "0.00"))
        if discount_amount < 0:
            discount_amount = Decimal("0.00")
    except (ValueError, TypeError):
        discount_amount = Decimal("0.00")

    subtotal = Decimal("0.00")
    line_items_data = []

    for product_id_str, item_data in cart.items():
        product = get_object_or_404(Product.objects.select_for_update(), pk=int(product_id_str), is_active=True)
        qty = Decimal(str(item_data["quantity"]))
        
        if product.current_stock < qty:
            messages.error(request, f"Insufficient stock for '{product.name}'. Available: {product.current_stock} {product.unit}, Requested: {qty}.")
            return redirect("sales:pos_counter")

        price = product.selling_price
        line_total = qty * price
        subtotal += line_total

        line_items_data.append({
            "product": product,
            "quantity": qty,
            "selling_price": price,
            "cost_price": product.cost_price,
            "line_total": line_total,
        })

    if discount_amount > subtotal:
        discount_amount = subtotal
    total_amount = subtotal - discount_amount

    date_str = timezone_now_str()
    unique_suffix = uuid.uuid4().hex[:4].upper()
    bill_number = f"BILL-{date_str}-{unique_suffix}"

    sale = Sale.objects.create(
        bill_number=bill_number,
        cashier=request.user,
        customer_name=customer_name,
        customer_phone=customer_phone,
        subtotal=subtotal,
        discount_amount=discount_amount,
        total_amount=total_amount,
        payment_method=payment_method,
        notes=notes,
    )

    for item in line_items_data:
        SaleLineItem.objects.create(
            sale=sale,
            product=item["product"],
            quantity=item["quantity"],
            unit_selling_price=item["selling_price"],
            unit_cost_price=item["cost_price"],
            line_total=item["line_total"],
        )

        item["product"].record_stock_movement(
            movement_type=StockMovement.MovementType.SALE,
            quantity_change=-item["quantity"],
            reason=f"Counter Sale #{sale.bill_number}",
            reference=sale.bill_number,
            performed_by=request.user,
        )

    request.session["pos_cart"] = {}
    request.session["pos_discount"] = "0.00"

    messages.success(request, f"Sale completed successfully! Bill #{sale.bill_number} generated.")
    return redirect("sales:sale_detail", pk=sale.pk)


def timezone_now_str():
    return timezone.now().strftime("%Y%m%d")


@login_required
def sale_list(request):
    qs = Sale.objects.select_related("cashier").order_by("-created_at", "-id")
    
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(
            Q(bill_number__icontains=q)
            | Q(customer_name__icontains=q)
            | Q(customer_phone__icontains=q)
        )

    payment_method = request.GET.get("payment", "").strip()
    if payment_method:
        qs = qs.filter(payment_method=payment_method)

    filtered_total = qs.filter(is_voided=False).aggregate(
        total=Coalesce(Sum("total_amount"), Decimal("0.00"))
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
def sale_detail(request, pk):
    sale = get_object_or_404(Sale.objects.select_related("cashier").prefetch_related("items__product"), pk=pk)
    return render(request, "sales/sale_detail.html", {"sale": sale})


@login_required
@transaction.atomic
def sale_void(request, pk):
    sale = get_object_or_404(Sale.objects.select_for_update(), pk=pk)
    if request.method == "POST" and not sale.is_voided:
        for item in sale.items.select_related("product"):
            product = Product.objects.select_for_update().get(pk=item.product.pk)
            product.record_stock_movement(
                movement_type=StockMovement.MovementType.RETURN,
                quantity_change=item.quantity,
                reason=f"Voided Sale #{sale.bill_number}",
                reference=sale.bill_number,
                performed_by=request.user,
            )
        sale.is_voided = True
        sale.save(update_fields=["is_voided"])
        messages.warning(request, f"Bill #{sale.bill_number} has been voided and all items restored to stock.")
    return redirect("sales:sale_detail", pk=sale.pk)


@login_required
@transaction.atomic
def sale_settle_credit(request, pk):
    sale = get_object_or_404(Sale.objects.select_for_update(), pk=pk)
    if request.method == "POST" and sale.payment_method == Sale.PaymentMethod.CREDIT and not sale.is_voided:
        new_method = request.POST.get("payment_method", Sale.PaymentMethod.CASH)
        if new_method in [Sale.PaymentMethod.CASH, Sale.PaymentMethod.ESEWA, Sale.PaymentMethod.BANK]:
            sale.payment_method = new_method
            sale.notes = (sale.notes + f"\n[Credit settled via {sale.get_payment_method_display()} on {timezone_now_str()}]").strip()
            sale.save(update_fields=["payment_method", "notes"])
            messages.success(request, f"Credit Bill #{sale.bill_number} marked as paid via {sale.get_payment_method_display()}.")
    return redirect("sales:sale_detail", pk=sale.pk)


def _calculate_period_metrics(sales_qs):
    agg = sales_qs.aggregate(
        revenue=Coalesce(Sum("total_amount"), Decimal("0.00")),
        discounts=Coalesce(Sum("discount_amount"), Decimal("0.00")),
        bill_count=Count("id"),
    )
    cost_expr = ExpressionWrapper(
        F("quantity") * F("unit_cost_price"),
        output_field=DecimalField(max_digits=14, decimal_places=2),
    )
    cogs = SaleLineItem.objects.filter(sale__in=sales_qs).aggregate(
        total_cost=Coalesce(Sum(cost_expr), Decimal("0.00"))
    )["total_cost"]

    gross_profit = agg["revenue"] - cogs
    return {
        "revenue": agg["revenue"],
        "discounts": agg["discounts"],
        "bill_count": agg["bill_count"],
        "cogs": cogs,
        "gross_profit": gross_profit,
    }


@login_required
def sales_report(request):
    now = timezone.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    thirty_days_ago = today_start - timedelta(days=30)

    all_sales = Sale.objects.filter(is_voided=False)
    today_sales = all_sales.filter(created_at__gte=today_start)
    month_sales = all_sales.filter(created_at__gte=thirty_days_ago)

    today_metrics = _calculate_period_metrics(today_sales)
    month_metrics = _calculate_period_metrics(month_sales)
    all_time_metrics = _calculate_period_metrics(all_sales)

    payment_Summary = []
    for code, label in Sale.PaymentMethod.choices:
        method_qs = all_sales.filter(payment_method=code)
        total = method_qs.aggregate(val=Coalesce(Sum("total_amount"), Decimal("0.00")))["val"]
        count = method_qs.count()
        payment_Summary.append({
            "code": code,
            "label": label,
            "total": total,
            "count": count,
        })

    cost_expr = ExpressionWrapper(
        F("quantity") * F("unit_cost_price"),
        output_field=DecimalField(max_digits=14, decimal_places=2),
    )
    top_products = (
        SaleLineItem.objects.filter(sale__is_voided=False)
        .values(
            "product__id",
            "product__sku",
            "product__name",
            "product__unit",
        )
        .annotate(
            total_qty=Coalesce(Sum("quantity"), Decimal("0.000")),
            total_revenue=Coalesce(Sum("line_total"), Decimal("0.00")),
            total_cost=Coalesce(Sum(cost_expr), Decimal("0.00")),
        )
        .order_by("-total_revenue")[:10]
    )

    for item in top_products:
        item["profit"] = item["total_revenue"] - item["total_cost"]

    context = {
        "today": today_metrics,
        "month": month_metrics,
        "all_time": all_time_metrics,
        "payment_summary": payment_Summary,
        "top_products": top_products,
    }
    return render(request, "sales/reports.html", context)