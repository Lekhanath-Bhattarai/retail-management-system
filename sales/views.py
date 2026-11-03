import datetime
import logging
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import DatabaseError
from django.db.models import Count, DecimalField, Exists, ExpressionWrapper, F, OuterRef, Q, Sum
from django.db.models.functions import Coalesce
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from barcodes.products import find_product
from core.numbers import ZERO_MONEY, money
from core.roles import permission_required
from inventory.models import Product
from inventory.search import clean_query, search_products, word_match

from . import counter, customers, services
from .chalan import amount_in_words, bs_date
from .models import Customer, Payment, Sale, SaleLineItem, SaleReturn, SaleReturnLine

logger = logging.getLogger(__name__)

def _error_messages(request, exc: ValidationError) -> None:
    for message in exc.messages:
        messages.error(request, message)


def _cart_context(cart: counter.CartView, request=None) -> dict:
    if cart.removed and request is not None:
        messages.warning(request, "A product that is no longer available was removed from the cart.")
    return {
        "cart_items": cart.items,
        "cart_version": cart.version,
        "subtotal": cart.subtotal,
        "discount": ZERO_MONEY,
        "grand_total": cart.subtotal,
    }


def _from_script(request) -> bool:
    """pos-counter.js sends this header and wants the cart panel back, not a page."""
    return request.headers.get("X-Requested-With") == "pos-counter"


def _panel(request, error: str = ""):
    response = render(request, "sales/_cart.html", {**_cart_context(counter.view()), "cart_error": error})
    response["Cache-Control"] = "no-store"
    return response


@login_required
def pos_counter(request):
    """
    POS counter screen: search or scan products into the shared counter cart (D21),
    adjust the cart (D23), check out in a review popup. Nothing is listed until
    something is searched, so the screen stays clean.
    """
    q = request.GET.get("q", "").strip()
    products = _search_products(q, 20) if q else []
    context = {"products": products, "q": q, **_cart_context(counter.view(), request)}
    return render(request, "sales/pos_counter.html", context)


@login_required
def pos_cart(request):
    """The cart panel, for screens that refresh it when another screen changed the cart."""
    try:
        since = int(request.GET.get("since", "-1"))
    except ValueError:
        since = -1
    if since == counter.version():
        return HttpResponse(status=204)
    return _panel(request)


def _search_products(q: str, limit: int):
    """Active products matching every word typed, the closest first (inventory.search)."""
    return list(search_products(Product.objects.filter(is_active=True), q).prefetch_related("packs")[:limit])


@login_required
def pos_search(request):
    """Matches while typing in the POS search box (pos-counter.js shows them as a list)."""
    q = clean_query(request.GET.get("q", ""))
    results = []
    for product in _search_products(q, 10) if q else []:
        results.append({
            "id": product.pk,
            "name": product.name,
            "sku": product.sku,
            "vendor_code": product.vendor_code,
            "brand": product.brand,
            "unit": product.unit,
            "price": f"{product.selling_price:.2f}",
            "stock": f"{product.current_stock.normalize():f}",
            "in_stock": product.current_stock > 0,
            "add_url": reverse("sales:pos_add_item", args=[product.pk]),
            "packs": [
                {"id": pack.pk, "name": pack.name, "contains": f"{pack.contains.normalize():f}",
                 "price": f"{pack.selling_price:.2f}", "in_stock": product.current_stock >= pack.contains}
                for pack in product.packs.all() if pack.is_active
            ],
        })
    return JsonResponse({"q": q, "results": results})


@login_required
@require_POST
def pos_add_item(request, product_id):
    product = get_object_or_404(Product, pk=product_id, is_active=True)
    pack = None
    if request.POST.get("pack", "").isdigit():
        pack = product.packs.filter(is_active=True, pk=request.POST["pack"]).first()
    if _from_script(request):  # picked from the list while typing: answer with the cart panel
        try:
            counter.add(product, request.POST.get("quantity", "1") or "1", pack)
        except ValidationError as exc:
            return _panel(request, " ".join(exc.messages))
        return _panel(request)
    _add_to_cart(request, product, request.POST.get("quantity", "1") or "1", pack)
    return redirect(f"{reverse('sales:pos_counter')}?{urlencode({'q': request.POST['q']})}"
                    if request.POST.get("q") else "sales:pos_counter")


@login_required
@require_POST
def pos_line_update(request, line_id):
    """Save one cart line's quantity, unit, price or description."""
    fields = {
        name: request.POST[name]
        for name in ("quantity", "unit", "unit_contains", "price", "description")
        if name in request.POST
    }
    error = ""
    try:
        counter.update_line(line_id, user=request.user, unit_name=request.POST.get("unit_name", ""), **fields)
    except ValidationError as exc:
        error = " ".join(exc.messages)
    if _from_script(request):
        return _panel(request, error)
    if error:
        messages.error(request, error)
    return redirect("sales:pos_counter")


@login_required
@require_POST
def pos_line_remove(request, line_id):
    counter.remove(line_id)
    if _from_script(request):
        return _panel(request)
    return redirect("sales:pos_counter")


@login_required
@require_POST
def pos_scan(request):
    """
    The POS search box. A scanned (or exactly typed) barcode / SKU adds one of
    that product to the cart; anything else is a normal search.
    """
    q = request.POST.get("q", "").strip()
    product = find_product(q)
    if product is None:
        return redirect(f"{reverse('sales:pos_counter')}?{urlencode({'q': q})}" if q else "sales:pos_counter")
    _add_to_cart(request, product, "1")
    return redirect("sales:pos_counter")


@login_required
@require_POST
def pos_scan_live(request):
    """One code from the phone's live camera scanner: add one to the cart, answer in JSON."""
    code = request.POST.get("code", "").strip()
    product = find_product(code) if code else None
    if product is None or not product.is_active:
        return JsonResponse({"error": f"{code} is not in the system."}, status=404)
    try:
        quantity = counter.add(product)
    except ValidationError as exc:
        return JsonResponse({"error": " ".join(exc.messages)}, status=400)
    cart = counter.view()
    return JsonResponse({
        "name": product.name,
        "quantity": f"{quantity.normalize():f}",
        "unit": product.unit,
        "low_stock": any(i["short_of_stock"] for i in cart.items if i["product"].pk == product.pk),
        "count": cart.count,
        "total": f"{cart.subtotal:.2f}",
    })


def _add_to_cart(request, product, quantity: str, pack=None) -> None:
    try:
        new_qty = counter.add(product, quantity, pack)
    except ValidationError as exc:
        _error_messages(request, exc)
        return
    if new_qty * (pack.contains if pack else 1) > product.current_stock:
        messages.warning(
            request,
            f"Only {product.current_stock.normalize():f} {product.unit} of {product.name} in stock.",
        )
    messages.success(request, f"Added {product.name} to cart.")


@login_required
@require_POST
def pos_clear_cart(request):
    counter.clear()
    return redirect("sales:pos_counter")


@login_required
@require_POST
@permission_required("sales.add_sale")
def pos_checkout(request):
    try:
        sale = counter.checkout(
            cashier=request.user,
            payment_method=request.POST.get("payment_method", Sale.PaymentMethod.CASH),
            discount=request.POST.get("discount_amount", "0"),
            customer_name=request.POST.get("customer_name", ""),
            customer_phone=request.POST.get("customer_phone", ""),
            customer_address=request.POST.get("customer_address", ""),
            notes=request.POST.get("notes", ""),
            paid_now=request.POST.get("paid_now", ""),
            paid_now_method=request.POST.get("paid_now_method", Payment.Method.CASH),
            # Udharo paid now, split by method: paid_now_CASH, paid_now_ESEWA, paid_now_BANK.
            paid_now_split={
                method: request.POST[f"paid_now_{method}"]
                for method in Payment.Method.values if f"paid_now_{method}" in request.POST
            } or None,
        )
    except (counter.AlreadyBilled, services.DuplicateCheckout) as dup:
        messages.info(request, f"This cart was already billed as #{dup.sale.bill_number}.")
        return redirect("sales:sale_detail", pk=dup.sale.pk)
    except ValidationError as exc:
        _error_messages(request, exc)
        return redirect("sales:pos_counter")
    except DatabaseError as exc:
        logger.exception("Checkout refused by database")
        messages.error(request, f"The database refused this sale, nothing was saved: {str(exc).splitlines()[0]}")
        return redirect("sales:pos_counter")

    messages.success(request, f"Sale completed successfully! Bill #{sale.bill_number} generated.")
    # The chalani bill prints straight away (D25).
    return redirect(f"{reverse('sales:sale_detail', args=[sale.pk])}?print=1")


@login_required
@permission_required("sales.view_sale")
def sale_list(request):
    qs = Sale.objects.with_payment_status().select_related("cashier", "void").order_by("-created_at", "-id")

    q = clean_query(request.GET.get("q", ""))
    for word in q.split():
        # Every word must match the bill, the customer or a product on the bill.
        sold = SaleLineItem.objects.filter(word_match(word, "product__"), sale=OuterRef("pk"))
        qs = qs.filter(
            Q(bill_number__icontains=word)
            | Q(customer_name__icontains=word)
            | Q(customer_phone__icontains=word)
            | Exists(sold)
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
        .prefetch_related("items__product", "returns__lines__sale_line__product"),
        pk=pk,
    )
    issued = timezone.localtime(sale.created_at)
    context = {
        "sale": sale,
        "bs_date": bs_date(issued.date()),
        "issued": issued,
        "amount_words": amount_in_words(sale.total_amount),
        # Printed twice: the customer takes one, the shop keeps the signed one.
        "copies": ["Customer Copy", "Shop Copy"],
        "print_now": request.GET.get("print") == "1",
        "returns": sale.returns.all(),
        "account": customers.bill_account(sale),
    }
    return render(request, "sales/sale_detail.html", context)


@login_required
@permission_required("sales.add_salereturn")
def sale_return(request, pk):
    """Return or replace items of one bill (D31): the bill stays as it is."""
    sale = get_object_or_404(Sale.objects.with_payment_status().select_related("void"), pk=pk)
    if sale.is_voided:
        messages.error(request, f"Bill #{sale.bill_number} is voided: nothing can be returned on it.")
        return redirect("sales:sale_detail", pk=sale.pk)
    items = list(sale.items.select_related("product"))
    done = services.returned_quantities(sale)
    values = services.line_values(sale, items)
    for item in items:
        contains = item.sold_unit_contains if item.sold_unit else 1
        item.left = (item.quantity - done[item.pk]) / contains
        item.paid_each = values[item.pk] / item.bill_quantity
        item.typed = request.POST.get(f"qty_{item.pk}", "")  # kept when the form comes back with an error
        item.condition_typed = request.POST.get(f"condition_{item.pk}", "")
    kind = request.POST.get("kind", SaleReturn.Kind.RETURN)
    if request.method == "POST":
        lines = [
            services.ReturnLine(item.pk, request.POST.get(f"qty_{item.pk}", ""), request.POST.get(f"condition_{item.pk}", ""))
            for item in items
        ]
        try:
            sale_return = services.process_return(
                sale=sale, kind=kind, lines=lines, reason=request.POST.get("reason", ""),
                processed_by=request.user, refund_method=request.POST.get("refund_method", ""),
            )
        except ValidationError as exc:
            _error_messages(request, exc)
        except DatabaseError as exc:
            logger.exception("Return refused by database")
            messages.error(request, f"The database refused this, nothing was saved: {str(exc).splitlines()[0]}")
        else:
            refunded = f" Refund NPR {sale_return.refund_amount} by {sale_return.get_refund_method_display()}." \
                if sale_return.refund_amount else ""
            messages.success(request, f"{sale_return.get_kind_display()} {sale_return.return_number} saved.{refunded}")
            return redirect(f"{reverse('sales:return_detail', args=[sale_return.pk])}?print=1")
    return render(request, "sales/sale_return.html", {
        "sale": sale,
        "items": items,
        "kind": kind,
        "reason": request.POST.get("reason", ""),
        "kinds": SaleReturn.Kind.choices,
        "conditions": SaleReturnLine.Condition.choices,
        "payment_methods": Payment.Method.choices,
        "default_refund": "" if sale.payment_method_at_sale == Sale.PaymentMethod.CREDIT else sale.payment_method_at_sale,
    })


@login_required
@permission_required("sales.view_sale")
def return_detail(request, pk):
    """The printed return or replacement slip, customer and shop copy."""
    sale_return = get_object_or_404(
        SaleReturn.objects.select_related("sale", "processed_by").prefetch_related("lines__sale_line__product"), pk=pk
    )
    issued = timezone.localtime(sale_return.created_at)
    value = sum((line.amount for line in sale_return.lines.all()), ZERO_MONEY)
    return render(request, "sales/return_detail.html", {
        "sale_return": sale_return,
        "sale": sale_return.sale,
        "issued": issued,
        "bs_date": bs_date(issued.date()),
        "value": value,
        "off_udharo": value - sale_return.refund_amount,
        "copies": ["Customer Copy", "Shop Copy"],
        "print_now": request.GET.get("print") == "1",
    })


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
            amount=request.POST.get("amount", "").strip() or None,  # empty: everything due
        )
    except ValidationError as exc:
        _error_messages(request, exc)
    except DatabaseError as exc:
        logger.exception("Settlement refused by database")
        messages.error(request, f"The database refused this payment, nothing was saved: {str(exc).splitlines()[0]}")
    else:
        due = sale.amount_due
        messages.success(
            request,
            f"NPR {payment.amount} received for Bill #{sale.bill_number} via {payment.get_method_display()}. "
            + (f"Still due: NPR {due}." if due > 0 else "The bill is fully paid."),
        )
    return redirect("sales:sale_detail", pk=sale.pk)


@login_required
@permission_required("sales.view_customer")
def customer_list(request):
    """Every customer with a phone on their bills; who owes the most first."""
    qs = customers.with_totals()
    q = clean_query(request.GET.get("q", ""))
    for word in q.split():
        qs = qs.filter(Q(name__icontains=word) | Q(phone__icontains=word.replace("-", "")))
    only_due = request.GET.get("due") == "1"
    if only_due:
        qs = qs.filter(due__gt=0)
    total_due = customers.with_totals().filter(due__gt=0).aggregate(total=Coalesce(Sum("due"), ZERO_MONEY))["total"]
    page_obj = Paginator(qs.order_by("-due", "name", "pk"), 50).get_page(request.GET.get("page"))
    return render(request, "sales/customer_list.html", {
        "page_obj": page_obj, "q": q, "only_due": only_due, "total_due": total_due,
    })


def _date(raw: str) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(raw.strip())
    except ValueError:
        return None


@login_required
@permission_required("sales.view_customer")
def customer_detail(request, pk):
    """A customer's account: their bills, or the khata statement with a running balance."""
    customer = get_object_or_404(customers.with_totals(), pk=pk)
    view = "statement" if request.GET.get("view") == "statement" else "bills"
    context = {"customer": customer, "view": view, "payment_methods": Payment.Method.choices}
    if view == "statement":
        start, end = _date(request.GET.get("from", "")), _date(request.GET.get("to", ""))
        context.update(statement=customers.statement(customer, start, end), start=start, end=end,
                       printed=timezone.localtime())
    else:
        bills = customer.sales.with_payment_status().select_related("void").order_by("-created_at", "-id")
        page_obj = Paginator(bills, 25).get_page(request.GET.get("page"))
        for sale in page_obj:
            sale.bs = bs_date(timezone.localtime(sale.created_at).date())
        context["page_obj"] = page_obj
    return render(request, "sales/customer_detail.html", context)


@login_required
@require_POST
@permission_required("sales.add_payment")
def customer_receive_payment(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    try:
        payments = services.receive_customer_payment(
            customer=customer,
            received_by=request.user,
            method=request.POST.get("payment_method", ""),
            amount=request.POST.get("amount", ""),
        )
    except ValidationError as exc:
        _error_messages(request, exc)
    except DatabaseError as exc:
        logger.exception("Customer payment refused by database")
        messages.error(request, f"The database refused this payment, nothing was saved: {str(exc).splitlines()[0]}")
    else:
        total = sum(p.amount for p in payments)
        bills = ", ".join(p.sale.bill_number for p in payments)
        messages.success(request, f"NPR {total} received from {customer.name}, applied to {bills}.")
    return redirect("sales:customer_detail", pk=customer.pk)


@login_required
@permission_required("sales.view_customer")
def pos_customer(request):
    """The customer with this phone, for the POS checkout (name and udharo while typing)."""
    try:
        phone = services.normalize_phone(request.GET.get("phone", ""))
    except ValidationError:
        phone = ""
    customer = customers.with_totals().filter(phone=phone).first() if phone else None
    if customer is None:
        return JsonResponse({"found": False})
    return JsonResponse({
        "found": True,
        "name": customer.name,
        "address": customer.address,
        "due": f"{customer.due:.2f}",
        "url": reverse("sales:customer_detail", args=[customer.pk]),
    })


def changed_price_lines():
    """
    Bill lines sold at another rate than the normal price (D23, D39), newest first, on
    bills that were not voided. Bills from before D23 have no list_price and are left out.
    """
    return (
        SaleLineItem.objects.filter(sale__void__isnull=True, list_price__isnull=False)
        .exclude(sold_unit__isnull=True, unit_selling_price=F("list_price"))
        .exclude(sold_unit__isnull=False, sold_unit_price=F("list_price"))
        .select_related("sale__cashier", "product", "price_changed_by")
        .order_by("-created_at", "-id")
    )


@login_required
@permission_required("sales.view_reports")
def price_changes(request):
    """Every rate changed at the counter: who, when, which bill, from what to what (D39)."""
    lines = changed_price_lines()
    start, end = _date(request.GET.get("from", "")), _date(request.GET.get("to", ""))
    if start:
        lines = lines.filter(sale__created_at__date__gte=start)
    if end:
        lines = lines.filter(sale__created_at__date__lte=end)
    person = request.GET.get("by", "")
    if person.isdigit():
        # Who typed the rate; bills from before D39 only know the cashier.
        lines = lines.filter(Q(price_changed_by_id=person) | Q(price_changed_by__isnull=True, sale__cashier_id=person))
    q = clean_query(request.GET.get("q", ""))
    for word in q.split():
        lines = lines.filter(Q(sale__bill_number__icontains=word) | word_match(word, "product__"))

    totals = {"lower": ZERO_MONEY, "higher": ZERO_MONEY}
    for item in lines.select_related(None).only(
        "quantity", "unit_selling_price", "list_price", "sold_unit", "sold_quantity", "sold_unit_price"
    ):
        difference = (item.bill_price - item.list_price) * item.bill_quantity
        totals["lower" if difference < 0 else "higher"] += difference
    page_obj = Paginator(lines, 50).get_page(request.GET.get("page"))
    for item in page_obj:
        item.difference = (item.bill_price - item.list_price) * item.bill_quantity
        item.changed_by = item.price_changed_by or item.sale.cashier
    people = (
        get_user_model().objects.filter(is_superuser=False) if not request.user.is_superuser
        else get_user_model().objects.all()
    )
    people = (
        people.filter(
            Q(pk__in=SaleLineItem.objects.filter(price_changed_by__isnull=False).values("price_changed_by"))
            | Q(pk__in=Sale.objects.values("cashier"))
        ).order_by("username")
    )
    return render(request, "sales/price_changes.html", {
        "page_obj": page_obj,
        "totals": totals,
        "people": people,
        "filters": {"from": request.GET.get("from", ""), "to": request.GET.get("to", ""), "by": person, "q": q},
        "filters_query": urlencode({k: v for k, v in request.GET.items() if k in ("from", "to", "by", "q")}),
    })


def _calculate_period_metrics(sales_qs):
    """
    Figures for the bills in sales_qs, less what came back on them (D31): returned
    goods' value comes off revenue; goods returned in good condition come off the
    cost of goods (they are back in stock); a replacement written off adds the
    cost of the good item given.
    """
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
    return_lines = SaleReturnLine.objects.filter(sale_return__sale__in=sales_qs)
    line_cost = ExpressionWrapper(
        F("quantity") * F("sale_line__unit_cost_price"), output_field=DecimalField(max_digits=14, decimal_places=2)
    )
    back = return_lines.aggregate(
        returned=Coalesce(Sum("amount"), ZERO_MONEY),
        restocked=Coalesce(Sum(line_cost, filter=Q(condition=SaleReturnLine.Condition.GOOD)), ZERO_MONEY),
        written_off=Coalesce(Sum(line_cost, filter=Q(condition=SaleReturnLine.Condition.WRITE_OFF)), ZERO_MONEY),
    )
    revenue = agg["revenue"] - back["returned"]
    cogs = money(cogs - back["restocked"] + back["written_off"])

    return {
        "revenue": revenue,
        "returned": back["returned"],
        "discounts": agg["discounts"],
        "bill_count": agg["bill_count"],
        "cogs": cogs,
        "gross_profit": revenue - cogs,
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
        .annotate(
            total=Coalesce(Sum("total_amount"), ZERO_MONEY),
            count=Count("id"),
            # Credit bills may be part paid (D40): what is still owed on them.
            due=Coalesce(Sum(F("total_amount") - F("amount_returned") - F("amount_paid")), ZERO_MONEY),
        )
    )
    by_method = {row["current_payment_method"]: row for row in status}
    payment_summary = [
        {
            "code": code,
            "label": label,
            "total": by_method.get(code, {}).get("total", ZERO_MONEY),
            "count": by_method.get(code, {}).get("count", 0),
            "due": by_method.get(code, {}).get("due", ZERO_MONEY),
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

    # Lines sold at another price than the normal one (D23), last 30 days; all of them
    # on the Price Changes page (D39).
    changed_prices = list(changed_price_lines().filter(sale__created_at__gte=thirty_days_ago)[:100])
    for item in changed_prices:
        item.difference = (item.bill_price - item.list_price) * item.bill_quantity

    context = {
        "changed_prices": changed_prices,
        "today": _calculate_period_metrics(today_sales),
        "month": _calculate_period_metrics(month_sales),
        "all_time": _calculate_period_metrics(all_sales),
        "payment_summary": payment_summary,
        "top_products": top_products,
    }
    return render(request, "sales/reports.html", context)
