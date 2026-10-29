"""
Sales business operations: checkout, void, credit settlement (per bill, or one
payment from a customer spread over their bills).

Every operation runs in one ledger_transaction(). Locks are always taken in
the same order (per-bill advisory lock, then product rows by primary key),
so concurrent counters cannot deadlock. The database re-checks every rule
(see sales/migrations/0003_ledger_triggers.py).
"""

import re
import uuid
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import F
from django.utils import timezone

from core.db import advisory_lock, ledger_transaction, set_audit_user
from core.models import FiscalYear
from core.numbers import ZERO_MONEY, money, parse_money, parse_quantity
from inventory.models import StockMovement
from inventory.services import insert_movement, lock_products, validate_quantity_for_unit

from .models import Customer, Payment, Sale, SaleLineItem, SaleVoid

DEFAULT_CUSTOMER_NAME = "Walk-in Customer"
_PHONE_STRIP = re.compile(r"[\s\-().]")
_PHONE_VALID = re.compile(r"^\+?[0-9]{7,15}$")


class DuplicateCheckout(Exception):
    """The same cart was submitted twice; `sale` is the bill already created."""

    def __init__(self, sale: Sale):
        super().__init__(f"Cart already checked out as {sale.bill_number}")
        self.sale = sale


@dataclass(frozen=True)
class CartLine:
    """
    One line to bill. `quantity` is in the line's unit: the product's own, or with
    unit_name a pack holding unit_contains of the product's unit (D23).
    unit_price is per that unit; None means the product's normal price.
    """

    product_id: int
    quantity: Decimal
    unit_price: Decimal | None = None
    unit_name: str = ""
    unit_contains: Decimal = Decimal("1")
    description: str = ""


QTY_STEP = Decimal("0.001")


def _parse_lines(lines: list[CartLine]) -> dict[tuple, Decimal]:
    """{(product id, unit name, contains, price, description): quantity}; identical lines merge."""
    merged: dict[tuple, Decimal] = defaultdict(Decimal)
    for line in lines:
        unit_name = (line.unit_name or "").strip()
        contains = Decimal(str(line.unit_contains or 1)) if unit_name else Decimal("1")
        if contains <= 0:
            raise ValidationError(f"The size of '{unit_name}' must be more than 0.")
        price = None if line.unit_price is None else parse_money(line.unit_price, label="Price")
        description = (line.description or "").strip()[:200]
        merged[(int(line.product_id), unit_name, contains, price, description)] += parse_quantity(line.quantity)
    return merged


def normal_price(product, unit_name: str, contains: Decimal) -> Decimal:
    """The price per unit before anyone changes it: the saved pack's, else the product's times the size."""
    if unit_name:
        pack = product.packs.filter(is_active=True, name__iexact=unit_name, contains=contains).first()
        if pack:
            return pack.selling_price
    return money(product.selling_price * contains)


def _below_cost(cashier, product, price_per_unit: Decimal) -> bool:
    """A price lowered under the cost price needs a manager (D23). The normal price never does."""
    return (
        price_per_unit < product.cost_price
        and price_per_unit < product.selling_price
        and not cashier.has_perm("sales.sell_below_cost")
    )


def normalize_phone(raw: str) -> str:
    phone = _PHONE_STRIP.sub("", raw or "")
    if phone and not _PHONE_VALID.match(phone):
        raise ValidationError(f"'{raw}' is not a valid phone number (7-15 digits).")
    return phone


def _get_or_create_customer(name: str, phone: str) -> Customer:
    customer = Customer.objects.filter(phone=phone).first()
    if customer:
        return customer
    try:
        with ledger_transaction():
            return Customer.objects.create(name=name, phone=phone)
    except IntegrityError:
        return Customer.objects.get(phone=phone)


def checkout(
    *,
    cashier,
    lines: list[CartLine],
    checkout_token: uuid.UUID,
    payment_method: str,
    discount="0",
    customer_name: str = "",
    customer_phone: str = "",
    notes: str = "",
) -> Sale:
    if not lines:
        raise ValidationError("Cannot checkout an empty cart.")
    if payment_method not in Sale.PaymentMethod.values:
        raise ValidationError("Choose a valid payment method.")
    discount = parse_money(discount if str(discount).strip() else "0", label="Discount")
    customer_name = (customer_name or "").strip() or DEFAULT_CUSTOMER_NAME
    phone = normalize_phone(customer_phone)
    if payment_method == Sale.PaymentMethod.CREDIT and not phone:
        raise ValidationError("A credit (udharo) bill needs the customer's phone number.")

    merged = _parse_lines(lines)
    quantities: dict[int, Decimal] = defaultdict(Decimal)  # per product, in its own unit
    for (product_id, _, contains, _, _), qty in merged.items():
        base = qty * contains
        if base != base.quantize(QTY_STEP):
            raise ValidationError("A quantity times its size has more than 3 decimals. Round the quantity.")
        quantities[product_id] += base

    fiscal_year = FiscalYear.objects.ensure_for(timezone.localdate())

    try:
        with ledger_transaction():
            set_audit_user(cashier.pk)
            products = lock_products(quantities)

            for product_id, qty in sorted(quantities.items()):
                product = products.get(product_id)
                if product is None or not product.is_active:
                    raise ValidationError("A product in the cart is no longer available. Remove it and try again.")
                validate_quantity_for_unit(product, qty)
                if product.current_stock < qty:
                    raise ValidationError(
                        f"Insufficient stock for '{product.name}'. Available: "
                        f"{product.current_stock.normalize()} {product.unit}, requested: {qty.normalize()}."
                    )

            priced = []
            subtotal = ZERO_MONEY
            for (product_id, unit_name, contains, price, description), qty in merged.items():
                product = products[product_id]
                normal = normal_price(product, unit_name, contains)
                unit_price = price if price is not None else normal
                line_total = money(qty * unit_price)
                if _below_cost(cashier, product, unit_price / contains):
                    raise ValidationError(
                        f"'{product.name}' at NPR {unit_price} per {unit_name or product.unit} is below its cost "
                        "price. A manager or the owner must complete this sale."
                    )
                subtotal += line_total
                priced.append({
                    "product": product,
                    "quantity": qty * contains,
                    "unit_selling_price": money(unit_price / contains) if unit_name else unit_price,
                    "line_total": line_total,
                    "list_price": normal,
                    "sold_unit": unit_name or None,
                    "sold_unit_contains": contains if unit_name else None,
                    "sold_quantity": qty if unit_name else None,
                    "sold_unit_price": unit_price if unit_name else None,
                    "description": description or None,
                })

            if discount > subtotal:
                raise ValidationError(
                    f"Discount (NPR {discount}) cannot be more than the bill subtotal (NPR {subtotal})."
                )
            total = subtotal - discount

            customer = _get_or_create_customer(customer_name, phone) if phone else None

            sale = Sale.objects.create(
                fiscal_year=fiscal_year,
                checkout_token=checkout_token,
                cashier=cashier,
                customer=customer,
                customer_name=customer_name,
                customer_phone=phone,
                subtotal=subtotal,
                discount_amount=discount,
                total_amount=total,
                payment_method_at_sale=payment_method,
                notes=(notes or "").strip(),
            )

            for line in priced:
                product = line["product"]
                movement = insert_movement(
                    product=product,
                    movement_type=StockMovement.MovementType.SALE,
                    quantity_change=-line["quantity"],
                    reason=f"Counter Sale #{sale.bill_number}",
                    reference=sale.bill_number,
                    performed_by=cashier,
                    sale=sale,
                )
                SaleLineItem.objects.create(
                    sale=sale, stock_movement=movement, unit_cost_price=product.cost_price, **line
                )

            if payment_method != Sale.PaymentMethod.CREDIT and total > ZERO_MONEY:
                Payment.objects.create(
                    sale=sale,
                    kind=Payment.Kind.SALE,
                    method=payment_method,
                    amount=total,
                    received_by=cashier,
                )
    except IntegrityError:
        existing = Sale.objects.filter(checkout_token=checkout_token).first()
        if existing:
            raise DuplicateCheckout(existing)
        raise
    return sale


def void_sale(*, sale: Sale, voided_by, reason: str = "") -> SaleVoid:
    """Cancel a whole bill: stock comes back, money paid is refunded by method."""
    reason = (reason or "").strip() or "Voided from bill screen"
    with ledger_transaction():
        set_audit_user(voided_by.pk)
        advisory_lock("sale", sale.pk)
        if SaleVoid.objects.filter(sale_id=sale.pk).exists():
            raise ValidationError(f"Bill #{sale.bill_number} is already voided.")

        items = list(sale.items.all())
        products = lock_products(item.product_id for item in items)
        void = SaleVoid.objects.create(sale=sale, voided_by=voided_by, reason=reason)

        for item in items:
            insert_movement(
                product=products[item.product_id],
                movement_type=StockMovement.MovementType.REVERSAL,
                quantity_change=item.quantity,
                reason=f"Voided Sale #{sale.bill_number}",
                reference=sale.bill_number,
                performed_by=voided_by,
                sale=sale,
            )

        net_by_method: dict[str, Decimal] = defaultdict(Decimal)
        for method, amount in sale.payments.values_list("method", "amount"):
            net_by_method[method] += amount
        for method, net in sorted(net_by_method.items()):
            if net > ZERO_MONEY:
                Payment.objects.create(
                    sale=sale,
                    kind=Payment.Kind.REFUND,
                    method=method,
                    amount=-net,
                    received_by=voided_by,
                    notes=f"Refund for void of {sale.bill_number}",
                )
    sale.void = void  # refresh the cached reverse relation used by is_voided
    sale.__dict__.pop("amount_paid", None)
    sale.__dict__.pop("current_payment_method", None)
    return void


def settle_credit(*, sale: Sale, received_by, method: str, amount=None, notes: str = "") -> Payment:
    """Record money received against a credit bill (full balance by default)."""
    if sale.payment_method_at_sale != Sale.PaymentMethod.CREDIT:
        raise ValidationError(f"Bill #{sale.bill_number} is not a credit bill.")
    if method not in Payment.Method.values:
        raise ValidationError("Choose Cash, eSewa or Bank for the settlement.")
    with ledger_transaction():
        set_audit_user(received_by.pk)
        advisory_lock("sale", sale.pk)
        if SaleVoid.objects.filter(sale_id=sale.pk).exists():
            raise ValidationError(f"Bill #{sale.bill_number} is voided.")
        sale.__dict__.pop("amount_paid", None)
        due = sale.total_amount - sale.amount_paid
        if due <= ZERO_MONEY:
            raise ValidationError(f"Bill #{sale.bill_number} is already fully paid.")
        amount = due if amount is None else parse_money(amount, label="Settlement amount", allow_zero=False)
        if amount > due:
            raise ValidationError(f"Settlement (NPR {amount}) is more than the amount due (NPR {due}).")
        payment = Payment.objects.create(
            sale=sale,
            kind=Payment.Kind.SETTLEMENT,
            method=method,
            amount=amount,
            received_by=received_by,
            notes=notes[:255],
        )
    sale.__dict__.pop("amount_paid", None)
    sale.__dict__.pop("current_payment_method", None)
    return payment


def open_credit_bills(customer: Customer):
    """The customer's credit bills with something still due, oldest first."""
    return (
        Sale.objects.with_payment_status()
        .filter(customer=customer, payment_method_at_sale=Sale.PaymentMethod.CREDIT, void__isnull=True)
        .filter(amount_paid__lt=F("total_amount"))
        .order_by("created_at", "id")
    )


def receive_customer_payment(*, customer: Customer, received_by, method: str, amount) -> list[Payment]:
    """
    One amount received from a customer, applied to their credit bills oldest
    first: one settlement per bill, the last one possibly partial. All or nothing.
    """
    if method not in Payment.Method.values:
        raise ValidationError("Choose Cash, eSewa or Bank for the payment.")
    amount = parse_money(amount, label="Amount received", allow_zero=False)
    with ledger_transaction():
        set_audit_user(received_by.pk)
        # One payment per customer at a time; then each bill, in a fixed order.
        advisory_lock("customer", customer.pk)
        for pk in sorted(open_credit_bills(customer).values_list("pk", flat=True)):
            advisory_lock("sale", pk)
        bills = list(open_credit_bills(customer))
        due = sum((bill.total_amount - bill.amount_paid for bill in bills), ZERO_MONEY)
        if due <= ZERO_MONEY:
            raise ValidationError(f"{customer.name} has no udharo due.")
        if amount > due:
            raise ValidationError(f"NPR {amount} is more than {customer.name}'s total due (NPR {due}).")
        note = f"Customer payment of NPR {amount}"
        payments, left = [], amount
        for bill in bills:
            if left <= ZERO_MONEY:
                break
            part = min(left, bill.total_amount - bill.amount_paid)
            payments.append(settle_credit(sale=bill, received_by=received_by, method=method, amount=part, notes=note))
            left -= part
    return payments
