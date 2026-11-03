"""
Sales business operations: checkout, void, credit settlement (per bill, or one
payment from a customer spread over their bills), returns and warranty
replacements on a bill (D31).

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
from inventory.services import insert_movement, lock_products

from .models import Customer, Payment, Sale, SaleLineItem, SaleReturn, SaleReturnLine, SaleVoid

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
    price_set_by_id: int | None = None  # who typed a changed rate (D39); default: the cashier


QTY_STEP = Decimal("0.001")


def _parse_lines(lines: list[CartLine]) -> tuple[dict[tuple, Decimal], dict[tuple, int | None]]:
    """
    {(product id, unit name, contains, price, description): quantity}; identical lines
    merge. Also who set each line's price, if anyone did.
    """
    merged: dict[tuple, Decimal] = defaultdict(Decimal)
    set_by: dict[tuple, int | None] = {}
    for line in lines:
        unit_name = (line.unit_name or "").strip()
        contains = Decimal(str(line.unit_contains or 1)) if unit_name else Decimal("1")
        if contains <= 0:
            raise ValidationError(f"The size of '{unit_name}' must be more than 0.")
        price = None if line.unit_price is None else parse_money(line.unit_price, label="Price")
        description = (line.description or "").strip()[:200]
        key = (int(line.product_id), unit_name, contains, price, description)
        merged[key] += parse_quantity(line.quantity)
        set_by[key] = set_by.get(key) or line.price_set_by_id
    return merged, set_by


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


def _get_or_create_customer(name: str, phone: str, address: str = "") -> Customer:
    customer = Customer.objects.filter(phone=phone).first()
    if customer:
        if address and customer.address != address:  # moved, or now known: the latest bill's address
            customer.address = address
            customer.save(update_fields=["address", "updated_at"])
        return customer
    try:
        with ledger_transaction():
            return Customer.objects.create(name=name, phone=phone, address=address)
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
    customer_address: str = "",
    notes: str = "",
    paid_now="",
    paid_now_method: str = Payment.Method.CASH,
    paid_now_split: dict | None = None,
) -> Sale:
    """
    Bill the lines. A credit (udharo) bill may be partly paid at the counter
    (D40): `paid_now` by `paid_now_method`, or split over several methods with
    `paid_now_split` ({"CASH": 200, "ESEWA": 300}); the rest stays due on the
    customer's account. Paid in full, it is a paid bill under the method that
    paid the most, with one payment per method.
    """
    if not lines:
        raise ValidationError("Cannot checkout an empty cart.")
    if payment_method not in Sale.PaymentMethod.values:
        raise ValidationError("Choose a valid payment method.")
    discount = parse_money(discount if str(discount).strip() else "0", label="Discount")
    customer_name = (customer_name or "").strip() or DEFAULT_CUSTOMER_NAME
    phone = normalize_phone(customer_phone)
    address = " ".join((customer_address or "").split())[:200]
    paid: dict[str, Decimal] = {}  # paid at the counter, by method
    if payment_method == Sale.PaymentMethod.CREDIT:
        split = paid_now_split if paid_now_split is not None else {paid_now_method: paid_now}
        for method, amount in split.items():
            amount = parse_money(amount if str(amount).strip() else "0", label="Paid now")
            if amount == ZERO_MONEY:
                continue
            if method not in Payment.Method.values:
                raise ValidationError("Choose how the amount paid now was paid: Cash, Wallet or Bank.")
            paid[method] = paid.get(method, ZERO_MONEY) + amount
    paid_now = sum(paid.values(), ZERO_MONEY)  # a cash, wallet or bank bill is paid in full below
    if payment_method == Sale.PaymentMethod.CREDIT and not phone:
        raise ValidationError("A credit (udharo) bill needs the customer's phone number.")

    merged, price_set_by = _parse_lines(lines)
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
                if product.current_stock < qty:
                    raise ValidationError(
                        f"Insufficient stock for '{product.name}'. Available: "
                        f"{product.current_stock.normalize():f} {product.unit}, requested: {qty.normalize():f}."
                    )

            priced = []
            subtotal = ZERO_MONEY
            for key, qty in merged.items():
                product_id, unit_name, contains, price, description = key
                product = products[product_id]
                normal = normal_price(product, unit_name, contains)
                unit_price = price if price is not None else normal
                changed = abs(unit_price - normal) >= Decimal("0.01")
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
                    "price_changed_by_id": (price_set_by.get(key) or cashier.pk) if changed else None,
                })

            if discount > subtotal:
                raise ValidationError(
                    f"Discount (NPR {discount}) cannot be more than the bill subtotal (NPR {subtotal})."
                )
            total = subtotal - discount
            if paid_now > total:
                raise ValidationError(
                    f"Paid now (NPR {paid_now}) is more than the bill total (NPR {total}). "
                    "Enter only what the shop keeps, and give the change."
                )
            if payment_method == Sale.PaymentMethod.CREDIT and total > ZERO_MONEY and paid_now == total:
                payment_method = max(paid, key=paid.get)  # paid in full: not udharo
            elif payment_method != Sale.PaymentMethod.CREDIT:
                paid = {payment_method: total} if total > ZERO_MONEY else {}

            customer = _get_or_create_customer(customer_name, phone, address) if phone else None

            sale = Sale.objects.create(
                fiscal_year=fiscal_year,
                checkout_token=checkout_token,
                cashier=cashier,
                customer=customer,
                customer_name=customer_name,
                customer_phone=phone,
                customer_address=address or None,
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

            if payment_method == Sale.PaymentMethod.CREDIT:  # udharo, part paid at the counter (D40)
                note = "Paid at the counter; the rest is udharo"
            else:
                note = "Split payment" if len(paid) > 1 else ""
            for method in Payment.Method.values:  # one payment per method, in a fixed order
                if method in paid:
                    Payment.objects.create(
                        sale=sale,
                        kind=Payment.Kind.SALE,
                        method=method,
                        amount=paid[method],
                        received_by=cashier,
                        notes=note,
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
        if SaleReturn.objects.filter(sale_id=sale.pk).exists():
            raise ValidationError(
                f"Bill #{sale.bill_number} has returns or replacements, so it cannot be voided. "
                "Return the remaining items instead."
            )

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
    _forget_money(sale)
    return void


def settle_credit(*, sale: Sale, received_by, method: str, amount=None, notes: str = "") -> Payment:
    """Record money received against a credit bill (full balance by default)."""
    if sale.payment_method_at_sale != Sale.PaymentMethod.CREDIT:
        raise ValidationError(f"Bill #{sale.bill_number} is not a credit bill.")
    if method not in Payment.Method.values:
        raise ValidationError("Choose Cash, Wallet or Bank for the settlement.")
    with ledger_transaction():
        set_audit_user(received_by.pk)
        advisory_lock("sale", sale.pk)
        if SaleVoid.objects.filter(sale_id=sale.pk).exists():
            raise ValidationError(f"Bill #{sale.bill_number} is voided.")
        _forget_money(sale)
        due = sale.amount_due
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
    _forget_money(sale)
    return payment


def open_credit_bills(customer: Customer):
    """The customer's credit bills with something still due, oldest first."""
    return (
        Sale.objects.with_payment_status()
        .filter(customer=customer, payment_method_at_sale=Sale.PaymentMethod.CREDIT, void__isnull=True)
        .filter(amount_paid__lt=F("total_amount") - F("amount_returned"))
        .order_by("created_at", "id")
    )


def receive_customer_payment(*, customer: Customer, received_by, method: str, amount) -> list[Payment]:
    """
    One amount received from a customer, applied to their credit bills oldest
    first: one settlement per bill, the last one possibly partial. All or nothing.
    """
    if method not in Payment.Method.values:
        raise ValidationError("Choose Cash, Wallet or Bank for the payment.")
    amount = parse_money(amount, label="Amount received", allow_zero=False)
    with ledger_transaction():
        set_audit_user(received_by.pk)
        # One payment per customer at a time; then each bill, in a fixed order.
        advisory_lock("customer", customer.pk)
        for pk in sorted(open_credit_bills(customer).values_list("pk", flat=True)):
            advisory_lock("sale", pk)
        bills = list(open_credit_bills(customer))
        due = sum((bill.amount_due for bill in bills), ZERO_MONEY)
        if due <= ZERO_MONEY:
            raise ValidationError(f"{customer.name} has no udharo due.")
        if amount > due:
            raise ValidationError(f"NPR {amount} is more than {customer.name}'s total due (NPR {due}).")
        note = f"Customer payment of NPR {amount}"
        payments, left = [], amount
        for bill in bills:
            if left <= ZERO_MONEY:
                break
            part = min(left, bill.amount_due)
            payments.append(settle_credit(sale=bill, received_by=received_by, method=method, amount=part, notes=note))
            left -= part
    return payments


def _forget_money(sale: Sale) -> None:
    """Drop cached payment figures so the next read comes from the database."""
    for name in ("amount_paid", "amount_returned", "current_payment_method"):
        sale.__dict__.pop(name, None)


@dataclass(frozen=True)
class ReturnLine:
    """One bill line to return or replace: `quantity` in the unit the bill shows (boxes for a box line)."""

    sale_line_id: int
    quantity: Decimal | str  # as typed; empty or 0 = leave this line out
    condition: str


def line_values(sale: Sale, items) -> dict[int, Decimal]:
    """
    What each line of the bill was really paid: its total less its share of the bill
    discount. The shares add up to the bill total exactly (the last line takes the
    rounding).
    """
    items = sorted(items, key=lambda item: item.pk)
    if sale.subtotal == ZERO_MONEY:
        return {item.pk: ZERO_MONEY for item in items}
    values, left = {}, sale.total_amount
    for item in items[:-1]:
        values[item.pk] = money(item.line_total * sale.total_amount / sale.subtotal)
        left -= values[item.pk]
    values[items[-1].pk] = left
    return values


def returned_quantities(sale: Sale) -> dict[int, Decimal]:
    """Per bill line: how much has been returned (replacements do not count)."""
    totals: dict[int, Decimal] = defaultdict(Decimal)
    rows = SaleReturnLine.objects.filter(sale_return__sale=sale, sale_return__kind=SaleReturn.Kind.RETURN)
    for line_id, quantity in rows.values_list("sale_line_id", "quantity"):
        totals[line_id] += quantity
    return totals


RETURN_CONDITIONS = {
    SaleReturn.Kind.RETURN: (SaleReturnLine.Condition.GOOD, SaleReturnLine.Condition.DAMAGED),
    SaleReturn.Kind.REPLACEMENT: (SaleReturnLine.Condition.CLAIM, SaleReturnLine.Condition.WRITE_OFF),
}


def process_return(
    *, sale: Sale, kind: str, lines: list[ReturnLine], reason: str, processed_by, refund_method: str = ""
) -> SaleReturn:
    """
    Goods coming back on a bill (D31); the bill itself never changes.

    RETURN: good items go back in stock; damaged ones are recorded as returned and
    written off. The customer is owed what the items were paid (their share of any
    discount taken off): it comes off what a credit bill still owes, and anything
    already paid beyond the new total is refunded by `refund_method`.
    REPLACEMENT: a good item leaves stock in exchange for a faulty one, which never
    enters stock (claimed from the supplier or written off). No money moves.
    """
    if kind not in SaleReturn.Kind.values:
        raise ValidationError("Choose Return or Warranty replacement.")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Write why the goods came back, e.g. 'Extra pipes' or 'TV screen faulty'.")
    wanted = [line for line in lines if str(line.quantity or "").strip() not in ("", "0")]
    if not wanted:
        raise ValidationError("Enter a quantity for at least one item.")
    label = "returned" if kind == SaleReturn.Kind.RETURN else "replaced"
    fiscal_year = FiscalYear.objects.ensure_for(timezone.localdate())

    with ledger_transaction():
        set_audit_user(processed_by.pk)
        advisory_lock("sale", sale.pk)
        if SaleVoid.objects.filter(sale_id=sale.pk).exists():
            raise ValidationError(f"Bill #{sale.bill_number} is voided.")
        items = {item.pk: item for item in sale.items.select_related("product")}
        done = returned_quantities(sale)
        values = line_values(sale, items.values())

        planned, value = [], ZERO_MONEY
        for line in wanted:
            item = items.get(int(line.sale_line_id))
            if item is None:
                raise ValidationError("An item is not on this bill.")
            if line.condition not in RETURN_CONDITIONS[kind]:
                raise ValidationError(f"Choose what happens to the {label} {item.product.name}.")
            bill_quantity = parse_quantity(line.quantity, label=f"{item.product.name} quantity")
            quantity = bill_quantity * (item.sold_unit_contains if item.sold_unit else 1)
            if quantity != quantity.quantize(QTY_STEP):
                raise ValidationError(f"{item.product.name}: the quantity has more than 3 decimals. Round it.")
            left = item.quantity - done[item.pk]
            if quantity > left:
                raise ValidationError(
                    f"{item.product.name}: only {_in_bill_unit(item, left)} {item.bill_unit} "
                    f"can still be {label} on this bill."
                )
            amount = ZERO_MONEY
            if kind == SaleReturn.Kind.RETURN:
                # The share of the line's value for these units, rounded so a line
                # returned in parts adds up to exactly the line's value.
                before, after = done[item.pk], done[item.pk] + quantity
                amount = money(values[item.pk] * after / item.quantity) - money(values[item.pk] * before / item.quantity)
                done[item.pk] = after
            planned.append((item, quantity, line.condition, amount))
            value += amount

        _forget_money(sale)
        refund = max(sale.amount_paid - (sale.net_total - value), ZERO_MONEY)
        if refund > ZERO_MONEY and refund_method not in Payment.Method.values:
            raise ValidationError(f"Choose how the NPR {refund} is refunded: Cash, Wallet or Bank.")

        products = lock_products(item.product_id for item, *_ in planned)
        sale_return = SaleReturn.objects.create(
            fiscal_year=fiscal_year,
            sale=sale,
            kind=kind,
            processed_by=processed_by,
            reason=reason[:255],
            refund_amount=refund,
            refund_method=refund_method if refund > ZERO_MONEY else "",
        )
        number = sale_return.return_number  # set by the database (RETURNING)
        for item, quantity, condition, amount in planned:
            product = products[item.product_id]
            if kind == SaleReturn.Kind.RETURN:
                movement = insert_movement(
                    product=product, movement_type=StockMovement.MovementType.SALE_RETURN, quantity_change=quantity,
                    reason=f"Returned on Bill #{sale.bill_number}: {reason}"[:255], reference=number,
                    performed_by=processed_by, sale=sale,
                )
                damage = None
                if condition == SaleReturnLine.Condition.DAMAGED:
                    damage = insert_movement(
                        product=product, movement_type=StockMovement.MovementType.DAMAGED, quantity_change=-quantity,
                        reason=f"Returned damaged on Bill #{sale.bill_number}"[:255], reference=number,
                        performed_by=processed_by,
                    )
            else:
                movement = insert_movement(
                    product=product, movement_type=StockMovement.MovementType.REPLACEMENT, quantity_change=-quantity,
                    reason=f"Warranty replacement on Bill #{sale.bill_number}: {reason}"[:255], reference=number,
                    performed_by=processed_by, sale=sale,
                )
                damage = None
            SaleReturnLine.objects.create(
                sale_return=sale_return, sale_line=item, quantity=quantity, amount=amount, condition=condition,
                stock_movement=movement, damage_movement=damage,
            )
        if refund > ZERO_MONEY:
            Payment.objects.create(
                sale=sale, kind=Payment.Kind.RETURN, method=refund_method, amount=-refund,
                received_by=processed_by, notes=f"Refund for {number}",
            )
    _forget_money(sale)
    return sale_return


def _in_bill_unit(item: SaleLineItem, quantity: Decimal) -> str:
    shown = quantity / item.sold_unit_contains if item.sold_unit else quantity
    return f"{shown.normalize():f}"
