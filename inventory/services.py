"""
Inventory business operations. Views, admin actions, commands and any future
API or desktop client must go through these functions; the database triggers
are the final guarantee, these give clear error messages first.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError

from core.db import ledger_transaction, set_audit_user
from core.numbers import ZERO_QTY, is_whole

from .models import Product, StockMovement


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
