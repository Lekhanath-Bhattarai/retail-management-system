"""
The shared counter cart (D21). Every screen (the PC and phones scanning into it)
works on the same cart. Each change locks the cart row, so two screens adding at
the same moment both count, and a checkout bills exactly what is in the cart.

The cart is where a sale is adjusted before billing (D23): every line's quantity,
unit (the product's own, a saved pack such as "box of 100", or any other size),
price per that unit and description can be changed. A price lowered under the cost
price needs a manager or the owner, here and again at checkout.
"""

import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.db import ledger_transaction
from core.numbers import ZERO_MONEY, parse_money, parse_quantity
from inventory.models import Product, ProductPack
from inventory.services import validate_quantity_for_unit

from . import services
from .models import CounterCart, CounterCartLine, Sale

# A second "Complete Sale" this soon after the cart was billed is the same click twice.
DOUBLE_SUBMIT_WINDOW = timedelta(minutes=2)


@dataclass
class CartView:
    version: int
    items: list = field(default_factory=list)
    subtotal: Decimal = ZERO_MONEY
    removed: bool = False  # a product that is no longer available was dropped

    @property
    def count(self) -> int:
        return len(self.items)


def _locked() -> CounterCart:
    cart, _ = CounterCart.objects.get_or_create(pk=1)
    return CounterCart.objects.select_for_update().get(pk=cart.pk)


def _changed(cart: CounterCart) -> None:
    cart.version += 1
    cart.save(update_fields=["version", "checkout_token", "last_sale", "updated_at"])


def version() -> int:
    return CounterCart.objects.filter(pk=1).values_list("version", flat=True).first() or 0


normal_price = services.normal_price


def _check_quantity(product: Product, quantity: Decimal, contains: Decimal) -> None:
    base = quantity * contains
    if base != base.quantize(services.QTY_STEP):
        raise ValidationError("Quantity times size has more than 3 decimals. Round the quantity.")
    validate_quantity_for_unit(product, base)


def view() -> CartView:
    """Current cart, one entry per line, with what each line's editor needs."""
    lines = list(
        CounterCartLine.objects.filter(cart_id=1).select_related("product").prefetch_related("product__packs")
    )
    gone = [line.pk for line in lines if not line.product.is_active]
    if gone:
        with transaction.atomic():
            cart = _locked()
            CounterCartLine.objects.filter(pk__in=gone).delete()
            _changed(cart)
    result = CartView(version=version(), removed=bool(gone))
    in_cart: dict[int, Decimal] = {}
    for line in lines:
        if line.pk not in gone:
            in_cart[line.product_id] = in_cart.get(line.product_id, Decimal("0")) + line.base_quantity
    for line in lines:
        if line.pk in gone:
            continue
        product = line.product
        packs = [p for p in product.packs.all() if p.is_active]
        matching = next((p for p in packs if p.name.lower() == line.unit_name.lower() and p.contains == line.unit_contains), None)
        normal = normal_price(product, line.unit_name, line.unit_contains)
        per_unit = line.unit_price / line.unit_contains
        result.subtotal += line.line_total
        result.items.append({
            "line": line,
            "product": product,
            "packs": packs,
            "unit_value": "" if not line.unit_name else (f"pack:{matching.pk}" if matching else "custom"),
            "pack_id": matching.pk if matching else None,
            "normal_price": normal,
            "price_changed": abs(line.unit_price - normal) >= Decimal("0.01"),
            "below_cost": per_unit < product.cost_price,
            "short_of_stock": in_cart[product.pk] > product.current_stock,
            "line_total": line.line_total,
        })
    return result


def add(product: Product, quantity="1", pack: ProductPack | None = None) -> Decimal:
    """
    Add to the cart (a scan, or Add on a search result); returns the line's new
    quantity. Joins the newest line of this product in the same unit, keeping any
    price or description already set on it.
    """
    qty_add = parse_quantity(quantity)
    unit_name, contains = (pack.name, pack.contains) if pack else ("", Decimal("1"))
    with transaction.atomic():
        cart = _locked()
        line = (
            CounterCartLine.objects.filter(cart=cart, product=product, unit_name=unit_name, unit_contains=contains)
            .order_by("-added_at", "-id").first()
        )
        new_qty = (line.quantity if line else Decimal("0")) + qty_add
        _check_quantity(product, new_qty, contains)
        if line:
            line.quantity = new_qty
            line.save(update_fields=["quantity"])
        else:
            CounterCartLine.objects.create(
                cart=cart, product=product, quantity=new_qty, unit_name=unit_name, unit_contains=contains,
                unit_price=normal_price(product, unit_name, contains),
            )
        _changed(cart)
    return new_qty


def update_line(line_id: int, *, user, quantity=None, unit=None, unit_name="", unit_contains=None,
                price=None, description=None) -> None:
    """
    Change one line. `unit`: "" = the product's own unit, "pack:<id>" = a saved
    pack, "other" = unit_name / unit_contains typed at the counter. Changing the
    unit sets the normal price of the new unit; a price sent with it wins.
    """
    with transaction.atomic():
        cart = _locked()
        line = CounterCartLine.objects.select_related("product").filter(cart=cart, pk=line_id).first()
        if line is None:
            raise ValidationError("That item is no longer in the cart (another screen changed it).")
        product = line.product
        if unit is not None and unit != "custom":  # "custom": keep the unit typed earlier
            if unit == "":
                new_unit = ("", Decimal("1"))
            elif unit.startswith("pack:"):
                pack_id = unit.split(":", 1)[1]
                pack = product.packs.filter(is_active=True, pk=pack_id).first() if pack_id.isdigit() else None
                if pack is None:
                    raise ValidationError("That pack size is no longer available.")
                new_unit = (pack.name, pack.contains)
            elif unit == "other":
                name = " ".join((unit_name or "").split())[:20]
                if not name:
                    raise ValidationError("Type the unit name, e.g. roll or dozen.")
                if name.lower() == product.unit.lower():
                    raise ValidationError(f"'{name}' is the product's own unit; choose it from the list.")
                new_unit = (name, parse_quantity(unit_contains, label=f"Size of one {name}"))
            else:
                raise ValidationError("Choose a unit from the list.")
            # Every save sends the unit; only a real change sets the new unit's normal price.
            if (new_unit[0].lower(), new_unit[1]) != (line.unit_name.lower(), line.unit_contains):
                line.unit_name, line.unit_contains = new_unit
                line.unit_price = normal_price(product, line.unit_name, line.unit_contains)
                price = None
        if quantity is not None:
            line.quantity = parse_quantity(quantity)
        if price is not None and str(price).strip() != "":
            new_price = parse_money(price, label="Price")
            if new_price != line.unit_price:
                line.unit_price = new_price
                line.price_set_by = user  # whoever typed the rate last (D39)
        if abs(line.unit_price - normal_price(product, line.unit_name, line.unit_contains)) < Decimal("0.01"):
            line.price_set_by = None  # back at the normal price
        if description is not None:
            line.description = " ".join(description.split())[:200]
        _check_quantity(product, line.quantity, line.unit_contains)
        if services._below_cost(user, product, line.unit_price / line.unit_contains):
            raise ValidationError(
                f"NPR {line.unit_price} per {line.unit_label} is below the cost price of {product.name}. "
                "Only a manager or the owner can sell it that low."
            )
        line.save()
        _changed(cart)


def remove(line_id: int) -> None:
    with transaction.atomic():
        cart = _locked()
        CounterCartLine.objects.filter(cart=cart, pk=line_id).delete()
        _changed(cart)


def clear() -> None:
    with transaction.atomic():
        cart = _locked()
        cart.lines.all().delete()
        cart.checkout_token = uuid.uuid4()
        _changed(cart)


class AlreadyBilled(Exception):
    """The cart was billed a moment ago (the same Complete Sale pressed twice)."""

    def __init__(self, sale: Sale):
        super().__init__(sale.bill_number)
        self.sale = sale


def checkout(*, cashier, **bill) -> Sale:
    """
    Bill everything in the cart, exactly as adjusted, and empty it, in one
    transaction. A screen that presses Complete Sale while another screen is
    billing waits, then finds the cart empty: within DOUBLE_SUBMIT_WINDOW that is
    reported as AlreadyBilled.
    """
    with ledger_transaction():
        cart = _locked()
        lines = [
            services.CartLine(
                product_id=line.product_id, quantity=line.quantity, unit_price=line.unit_price,
                unit_name=line.unit_name, unit_contains=line.unit_contains, description=line.description,
                price_set_by_id=line.price_set_by_id,
            )
            for line in cart.lines.all()
        ]
        if not lines:
            last = cart.last_sale
            if last and timezone.now() - last.created_at < DOUBLE_SUBMIT_WINDOW:
                raise AlreadyBilled(last)
            raise ValidationError("Cannot checkout an empty cart.")
        sale = services.checkout(cashier=cashier, lines=lines, checkout_token=cart.checkout_token, **bill)
        cart.lines.all().delete()
        cart.checkout_token = uuid.uuid4()
        cart.last_sale = sale
        _changed(cart)
    return sale
