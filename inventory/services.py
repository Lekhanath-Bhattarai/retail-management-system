"""
Inventory business operations. Views, admin actions, commands and any future
API or desktop client must go through these functions; the database triggers
are the final guarantee, these give clear error messages first.
"""

import re
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import connection
from django.db.models import Q
from django.db.models.functions import Now

from core.db import ledger_transaction, set_audit_user
from core.numbers import MONEY_PLACES, ZERO_MONEY, ZERO_QTY, is_whole, parse_money, parse_quantity

from .models import Product, ProductOldCode, ProductPack, StockMovement

SKU_PREFIX_MAX_LENGTH = 12


# --- Product codes (D17): one code, one product -------------------------------
# A product answers to its SKU, its barcode and its active old codes (former
# SKUs on printed labels). The database trigger inventory_product_codes_check()
# enforces this; these give clear messages first.


def code_owner(code: str, *, exclude: Product | None = None) -> tuple[Product, str] | None:
    """The other product that uses `code` (any case) and how, e.g. (product, "old code")."""
    code = (code or "").strip()
    if not code:
        return None
    products = Product.objects.all()
    old_codes = ProductOldCode.objects.filter(removed_at__isnull=True).select_related("product")
    if exclude is not None and exclude.pk:
        products = products.exclude(pk=exclude.pk)
        old_codes = old_codes.exclude(product_id=exclude.pk)
    if product := products.filter(sku__iexact=code).first():
        return product, "system code"
    if product := products.filter(barcode__iexact=code).first():
        return product, "barcode"
    if old := old_codes.filter(code__iexact=code).first():
        return old.product, "old code"
    return None


def find_by_old_code(code: str) -> Product | None:
    """
    A scan of a former SKU (BARCODES["EXTRA_LOOKUP"], tried when no product has
    the code as SKU or barcode): the active product it still belongs to.
    """
    old = (
        ProductOldCode.objects.filter(code__iexact=(code or "").strip(), removed_at__isnull=True)
        .select_related("product")
        .first()
    )
    return old.product if old and old.product.is_active else None


def remove_old_code(old_code: ProductOldCode, *, removed_by=None) -> None:
    """Free a former SKU so another product may use it. Old labels with it stop scanning."""
    with ledger_transaction():
        set_audit_user(getattr(removed_by, "pk", None))
        updated = ProductOldCode.objects.filter(pk=old_code.pk, removed_at__isnull=True).update(
            removed_at=Now(), removed_by=removed_by
        )
    if not updated:
        raise ValidationError("This old code was already removed.")


def sku_name_part(text: str) -> str:
    """'Rijalco cpvc' -> 'RIJALCOCPVC': the name part of a SKU, English letters and digits only."""
    return re.sub(r"[^A-Z0-9]", "", (text or "").upper())[:SKU_PREFIX_MAX_LENGTH]


def sku_name_of(sku: str) -> str:
    """'RIJALCO-1012' -> 'RIJALCO' (for a new size of the same product)."""
    return sku_name_part(re.sub(r"-\d+$", "", sku or ""))


def auto_sku(name: str, name_part: str = "") -> str:
    """
    A new product's SKU (D17, D28): a name part plus a running number, e.g. PHILIPS-1001.
    The name part is the one typed, else the first word of the product name that has
    English letters; names without English letters (e.g. Nepali) get ITEM. The number
    comes from inventory_product_sku_seq and is never used twice, whatever the name part:
    numbers already at the end of any code are skipped.
    """
    prefix = sku_name_part(name_part)
    if not prefix:
        prefix = next((p for p in map(sku_name_part, name.split()) if re.search(r"[A-Z]", p)), "ITEM")
    while True:
        with connection.cursor() as cursor:
            cursor.execute("SELECT nextval('inventory_product_sku_seq')")
            number = cursor.fetchone()[0]
        ends_with_number = rf"-0*{number}$"
        used = (
            Product.objects.filter(Q(sku__regex=ends_with_number) | Q(barcode__regex=ends_with_number)).exists()
            or ProductOldCode.objects.filter(code__regex=ends_with_number).exists()
        )
        sku = f"{prefix}-{number}"
        if not used and code_owner(sku) is None:
            return sku


SHOP_BARCODE_PREFIX = "20"  # GS1 20-29: restricted to in-store use, never on a maker's product


def ean13_check_digit(first12: str) -> str:
    total = sum(int(d) for d in first12[0::2]) + 3 * sum(int(d) for d in first12[1::2])
    return str((10 - total % 10) % 10)


def shop_barcode(product: Product) -> str:
    """The shop's own EAN-13 for a product: 20 + its fixed id in 10 digits + check digit (D37)."""
    first12 = f"{SHOP_BARCODE_PREFIX}{product.pk:010d}"
    return first12 + ean13_check_digit(first12)


def is_shop_barcode(code: str, product: Product) -> bool:
    """Is `code` this product's own shop barcode (which the maker's barcode may replace once)?"""
    return bool(product.pk) and code == shop_barcode(product)


def validate_quantity_for_unit(product: Product, quantity: Decimal) -> None:
    if not product.allows_fractional_quantity and not is_whole(quantity):
        raise ValidationError(
            f"'{product.name}' is sold in {product.get_unit_display()}; "
            f"quantity must be a whole number (got {quantity.normalize()})."
        )


def lock_products(product_ids) -> dict[int, Product]:
    """
    Lock product rows in primary-key order. Every service locks in this same
    order, so two counters can never deadlock on each other.
    """
    products = Product.objects.select_for_update().filter(pk__in=set(product_ids)).order_by("pk")
    return {p.pk: p for p in products}


def insert_movement(
    *,
    product: Product,
    movement_type: str,
    quantity_change: Decimal,
    reason: str,
    performed_by=None,
    reference: str = "",
    notes: str = "",
    sale=None,
) -> StockMovement:
    """
    Insert one ledger row. Caller must hold the product lock inside a
    ledger_transaction(). The trigger fills previous/new quantity and updates
    Product.current_stock; both come back via RETURNING.
    """
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("A reason is required for every stock movement.")
    if quantity_change == ZERO_QTY:
        raise ValidationError("Stock movement quantity change cannot be zero.")
    validate_quantity_for_unit(product, abs(quantity_change))
    if product.current_stock + quantity_change < ZERO_QTY:
        raise ValidationError(
            f"Insufficient stock for '{product.name}' ({product.sku}). "
            f"Available: {product.current_stock.normalize()} {product.unit}, "
            f"requested deduction: {abs(quantity_change).normalize()} {product.unit}."
        )
    movement = StockMovement.objects.create(
        product=product,
        movement_type=movement_type,
        quantity_change=quantity_change,
        reason=reason,
        reference=(reference or "").strip(),
        notes=(notes or "").strip(),
        performed_by=performed_by,
        sale=sale,
    )
    product.current_stock = movement.new_quantity
    return movement


def record_movement(
    *,
    product: Product,
    movement_type: str,
    quantity_change,
    reason: str,
    performed_by=None,
    reference: str = "",
    notes: str = "",
) -> StockMovement:
    """Record a manual stock movement (opening, purchase, adjustment, damage, return)."""
    if movement_type in StockMovement.SALE_LINKED_TYPES:
        raise ValidationError("Sale, reversal, return and replacement movements are created only with a bill.")
    quantity_change = Decimal(str(quantity_change))
    with ledger_transaction():
        set_audit_user(getattr(performed_by, "pk", None))
        locked = lock_products([product.pk])[product.pk]
        movement = insert_movement(
            product=locked,
            movement_type=movement_type,
            quantity_change=quantity_change,
            reason=reason,
            performed_by=performed_by,
            reference=reference,
            notes=notes,
        )
    product.current_stock = locked.current_stock
    return movement


def create_product(
    product: Product, *, opening_stock: Decimal = ZERO_QTY, created_by=None, sku_name: str = "",
    units_from: Product | None = None,
) -> Product:
    """
    Save a new product and, if given, its opening stock as the first ledger row.
    Without a SKU it gets one: `sku_name` (or the first word of its name) plus a
    running number. The SKU is fixed from then on (D28). `units_from`: a duplicated
    product's selling units (box, carton...) are copied, scaled to the new price (D38).
    """
    if opening_stock and opening_stock > ZERO_QTY:
        validate_quantity_for_unit(product, opening_stock)
    with ledger_transaction():
        set_audit_user(getattr(created_by, "pk", None))
        if not (product.sku or "").strip():
            product.sku = auto_sku(product.name, sku_name)
        product.save()
        if not product.barcode and code_owner(shop_barcode(product)) is None:
            # Every product has a barcode to print and scan (D37); the maker's may replace it later.
            product.barcode = shop_barcode(product)
            product.save(update_fields=["barcode", "updated_at"])
        if units_from is not None and units_from.pk != product.pk:
            for pack in units_from.packs.filter(is_active=True).order_by("pk"):
                if pack.name.lower() == product.unit.lower() or (
                    not product.allows_fractional_quantity and not is_whole(pack.contains)
                ):
                    continue  # the copy's own unit now, or it is counted in whole units
                price = pack.selling_price
                if units_from.selling_price and product.selling_price != units_from.selling_price:
                    price = (price * product.selling_price / units_from.selling_price).quantize(MONEY_PLACES, ROUND_HALF_UP)
                ProductPack.objects.create(product=product, name=pack.name, contains=pack.contains, selling_price=price)
        if opening_stock and opening_stock > ZERO_QTY:
            insert_movement(
                product=lock_products([product.pk])[product.pk],
                movement_type=StockMovement.MovementType.OPENING,
                quantity_change=opening_stock,
                reason="Opening stock recorded at product creation",
                performed_by=created_by,
            )
            product.refresh_from_db(fields=["current_stock"])
    return product


def product_history(product: Product) -> str:
    """Why the product can never be deleted ("" if it can): bills, stock or codes point at it (D41)."""
    if product.stock_movements.exists():
        return "it has stock history"
    if product.sale_items.exists():
        return "it is on bills"
    if product.old_codes.exists() or product.sku_history.exists():
        return "labels with its old codes are in use"
    return ""


def delete_product(product: Product, *, deleted_by=None) -> None:
    """
    Delete a product that was never used: no stock, bills or old codes (D41). One with
    history is turned off instead, so old bills and the stock ledger stay complete;
    the database refuses the delete anyway (PROTECT foreign keys). Audited.
    """
    with ledger_transaction():
        set_audit_user(getattr(deleted_by, "pk", None))
        locked = Product.objects.select_for_update().get(pk=product.pk)
        reason = product_history(locked)
        if reason:
            raise ValidationError(f"{locked.name} cannot be deleted because {reason}. Turn it off instead.")
        locked.packs.all().delete()
        from sales.models import CounterCartLine  # the cart may hold it; nothing else does

        CounterCartLine.objects.filter(product=locked).delete()
        locked.delete()


def set_active(product: Product, active: bool, *, changed_by=None) -> None:
    """Turn a product off (gone from the POS and searches; bills keep it) or back on."""
    with ledger_transaction():
        set_audit_user(getattr(changed_by, "pk", None))
        product.is_active = active
        product.save(update_fields=["is_active", "updated_at"])


def update_product(product: Product, *, changed_by=None) -> Product:
    """Save edits to product details. Stock is never touched here; SKU and barcode are fixed (D28)."""
    if not product._state.adding and product.pk:
        original_unit, original_sku, original_barcode = Product.objects.values_list(
            "unit", "sku", "barcode"
        ).get(pk=product.pk)
        if (product.sku or "").strip().upper() != original_sku:
            raise ValidationError(f"The system code {original_sku} is fixed; it cannot be changed.")
        new_barcode = (product.barcode or "").strip()
        if original_barcode and new_barcode != original_barcode and not (
            is_shop_barcode(original_barcode, product) and new_barcode
        ):
            raise ValidationError(f"The barcode {original_barcode} is fixed; it cannot be changed.")
        if original_unit != product.unit and product.stock_movements.exists():
            raise ValidationError(
                "The unit cannot be changed after the product has stock history. "
                "Create a new product for the new unit instead."
            )
    with ledger_transaction():
        set_audit_user(getattr(changed_by, "pk", None))
        product.save()
    return product


def save_pack(product: Product, *, name: str, contains, selling_price, changed_by=None, pack: ProductPack | None = None) -> ProductPack:
    """
    Add a selling unit (1 box = 100 pcs) or change one's size or price (D23).
    Bills already made keep their own copy, so a change only affects new sales.
    """
    name = " ".join((name or "").split())[:20]
    if not name:
        raise ValidationError("Type the unit name, e.g. box, carton, roll or dozen.")
    if name.lower() == product.unit.lower():
        raise ValidationError(f"'{name}' is already this product's own unit.")
    contains = parse_quantity(contains, label="How many in one")
    if not product.allows_fractional_quantity and not is_whole(contains):
        raise ValidationError(f"{product.name} is counted in whole {product.unit}; one {name} must hold a whole number.")
    price = parse_money(selling_price, label="Price")
    clash = product.packs.filter(is_active=True, name__iexact=name).exclude(pk=getattr(pack, "pk", None))
    if clash.exists():
        raise ValidationError(f"{product.name} already has a '{name}'. Change that one instead.")
    with ledger_transaction():
        set_audit_user(getattr(changed_by, "pk", None))
        pack = pack or ProductPack(product=product)
        pack.name, pack.contains, pack.selling_price = name, contains, price
        pack.save()
    return pack


def turn_off_pack(pack: ProductPack, *, changed_by=None) -> None:
    with ledger_transaction():
        set_audit_user(getattr(changed_by, "pk", None))
        pack.is_active = False
        pack.save(update_fields=["is_active", "updated_at"])


# --- Price changes (D28): a supplier raises prices, or a markup on dealer prices ----

PRICE_TARGETS = {"selling": "Selling price", "cost": "Cost price", "both": "Selling and cost price"}
ROUND_UP_TO = {"": "No rounding (paisa)", "1": "Whole rupees", "5": "Nearest 5 up", "10": "Nearest 10 up"}


def _round_up(value: Decimal, step: str) -> Decimal:
    if not step:
        return value.quantize(MONEY_PLACES, rounding=ROUND_HALF_UP)
    unit = Decimal(step)
    return ((value / unit).to_integral_value(rounding=ROUND_CEILING) * unit).quantize(MONEY_PLACES)


def new_prices(product: Product, *, mode: str, percent: Decimal, amount: Decimal, target: str, round_to: str):
    """
    (new selling, new cost) for one product, without saving.
    mode "change": the chosen price(s) + percent% + amount (e.g. +5% when a supplier raises prices).
    mode "markup": selling = cost + percent% + amount; cost stays.
    A price of 0 means "not set yet" and stays 0 (markup needs a cost price).
    """
    factor = 1 + percent / 100
    selling, cost = product.selling_price, product.cost_price
    if mode == "markup":
        if cost:
            selling = _round_up(cost * factor + amount, round_to)
    else:
        if target in ("selling", "both") and selling:
            selling = _round_up(selling * factor + amount, round_to)
        if target in ("cost", "both") and cost:
            cost = _round_up(cost * factor + amount, round_to)
    if selling < ZERO_MONEY or cost < ZERO_MONEY:
        raise ValidationError(f"{product.name} would get a price below 0. Use a smaller decrease.")
    return selling, cost


def change_prices(
    products, *, mode: str, percent, amount, target: str = "selling", round_to: str = "",
    packs: bool = True, changed_by=None,
) -> int:
    """
    Change the prices of many products at once, all or nothing; every change is audited.
    With `packs`, each selling unit (box, ctn...) moves with its product's selling price
    in the same proportion, so a pack discount is kept. Returns how many products changed.
    """
    percent = Decimal(str(percent or 0))
    amount = Decimal(str(amount or 0))
    if mode not in ("change", "markup") or target not in PRICE_TARGETS or round_to not in ROUND_UP_TO:
        raise ValidationError("Choose what to change.")
    changed = 0
    with ledger_transaction():
        set_audit_user(getattr(changed_by, "pk", None))
        for product in Product.objects.select_for_update().filter(pk__in=[p.pk for p in products]).order_by("pk"):
            selling, cost = new_prices(product, mode=mode, percent=percent, amount=amount, target=target, round_to=round_to)
            if (selling, cost) == (product.selling_price, product.cost_price):
                continue
            if packs and selling != product.selling_price:
                for pack in product.packs.filter(is_active=True):
                    if product.selling_price:
                        pack.selling_price = _round_up(pack.selling_price * selling / product.selling_price, round_to)
                    else:
                        pack.selling_price = _round_up(pack.contains * selling, round_to)
                    pack.save(update_fields=["selling_price", "updated_at"])
            product.selling_price, product.cost_price = selling, cost
            product.save(update_fields=["selling_price", "cost_price", "updated_at"])
            changed += 1
    return changed
