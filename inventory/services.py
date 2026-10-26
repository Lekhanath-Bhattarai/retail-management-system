"""
Inventory business operations. Views, admin actions, commands and any future
API or desktop client must go through these functions; the database triggers
are the final guarantee, these give clear error messages first.
"""

import re
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import connection
from django.db.models.functions import Now

from core.db import ledger_transaction, set_audit_user
from core.numbers import ZERO_QTY, is_whole, parse_money, parse_quantity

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
        return product, "SKU"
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


def auto_sku(name: str) -> str:
    """
    A SKU for a product saved without one (D17): the first word of the name
    that has English letters, plus a running number, e.g. PHILIPS-1001.
    Names without English letters (e.g. Nepali) get ITEM-1001.
    """
    prefix = "ITEM"
    for word in name.split():
        cleaned = re.sub(r"[^A-Z0-9]", "", word.upper())
        if re.search(r"[A-Z]", cleaned):
            prefix = cleaned[:SKU_PREFIX_MAX_LENGTH]
            break
    while True:
        with connection.cursor() as cursor:
            cursor.execute("SELECT nextval('inventory_product_sku_seq')")
            sku = f"{prefix}-{cursor.fetchone()[0]}"
        # Skip numbers someone already typed by hand (SKU, barcode or old code).
        if code_owner(sku) is None:
            return sku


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
        raise ValidationError("Sale and reversal movements are created only by the POS.")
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


def create_product(product: Product, *, opening_stock: Decimal = ZERO_QTY, created_by=None) -> Product:
    """Save a new product and, if given, its opening stock as the first ledger row."""
    if opening_stock and opening_stock > ZERO_QTY:
        validate_quantity_for_unit(product, opening_stock)
    with ledger_transaction():
        set_audit_user(getattr(created_by, "pk", None))
        if not (product.sku or "").strip():
            product.sku = auto_sku(product.name)
        product.save()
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


def update_product(product: Product, *, changed_by=None) -> Product:
    """Save edits to product details. Stock is never touched here."""
    if not product._state.adding and product.pk:
        original_unit = Product.objects.values_list("unit", flat=True).get(pk=product.pk)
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
