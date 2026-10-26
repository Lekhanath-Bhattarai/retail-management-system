"""
Sales business operations: checkout, void, credit settlement.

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
    product_id: int
    quantity: Decimal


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

    quantities: dict[int, Decimal] = defaultdict(Decimal)
    for line in lines:
        quantities[int(line.product_id)] += parse_quantity(line.quantity)

    fiscal_year = FiscalYear.objects.ensure_for(timezone.localdate())

    try:
        with ledger_transaction():
            set_audit_user(cashier.pk)
            products = lock_products(quantities)

            priced = []
            subtotal = ZERO_MONEY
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
                line_total = money(qty * product.selling_price)
                subtotal += line_total
                priced.append((product, qty, line_total))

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

            for product, qty, line_total in priced:
                movement = insert_movement(
                    product=product,
                    movement_type=StockMovement.MovementType.SALE,
                    quantity_change=-qty,
                    reason=f"Counter Sale #{sale.bill_number}",
                    reference=sale.bill_number,
                    performed_by=cashier,
                    sale=sale,
                )
                SaleLineItem.objects.create(
                    sale=sale,
                    product=product,
                    stock_movement=movement,
                    quantity=qty,
                    unit_selling_price=product.selling_price,
                    unit_cost_price=product.cost_price,
                    line_total=line_total,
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


def settle_credit(*, sale: Sale, received_by, method: str, amount=None) -> Payment:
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
        )
    sale.__dict__.pop("amount_paid", None)
    sale.__dict__.pop("current_payment_method", None)
    return payment
