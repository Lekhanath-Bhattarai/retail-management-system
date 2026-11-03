from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Now, Upper

from core.models import ChainedRecord


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(db_default=Now(), editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "Categories"

    def __str__(self) -> str:
        return self.name


class Product(models.Model):
    class Unit(models.TextChoices):
        PIECE = "pcs", "Pieces (pcs)"
        METRE = "m", "Metres (m)"
        ROLL = "roll", "Rolls"
        BOX = "box", "Boxes"
        PACKET = "pkt", "Packets"
        CARTON = "ctn", "Cartons"
        SET = "set", "Sets"
        PAIR = "pair", "Pairs"
        KILOGRAM = "kg", "Kilograms (kg)"

    # Units that may be sold in fractions. Must match inventory_movement_apply()
    # in inventory/migrations/0003_ledger_triggers.py.
    FRACTIONAL_UNITS = frozenset({Unit.METRE, Unit.KILOGRAM})

    # Columns the app may never write directly (see save()).
    SYSTEM_MANAGED_FIELDS = frozenset({"current_stock", "created_at"})

    name = models.CharField(max_length=200)
    sku = models.CharField(
        max_length=64,
        unique=True,
        verbose_name="SKU / Product Code",
        help_text="Unique product code: a name part and a running number, e.g. RIJALCO-1012. Fixed once saved (D28).",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
    )
    barcode = models.CharField(
        max_length=64,
        blank=True,
        default="",
        help_text="Barcode printed on the product (EAN/UPC). Leave empty if none; labels then use the SKU. "
                  "Fixed once filled in (D28).",
    )
    vendor_code = models.CharField(
        max_length=64,
        blank=True,
        default="",
        verbose_name="Vendor code",
        help_text="The supplier's own code for this item, found by search. Optional; may repeat.",
    )
    brand = models.CharField(max_length=100, blank=True)
    model_number = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    unit = models.CharField(
        max_length=16,
        choices=Unit.choices,
        default=Unit.PIECE,
        help_text="Cannot be changed once the product has stock history.",
    )

    cost_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Purchase cost per unit in NPR.",
    )
    selling_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Default selling price per unit in NPR.",
    )

    current_stock = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        db_default=Decimal("0.000"),
        editable=False,
        help_text="Maintained by the database from stock movements; never written by the app.",
    )
    reorder_threshold = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
        help_text="Low-stock alert threshold.",
    )

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(db_default=Now(), editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        permissions = [
            ("adjust_stock", "Can record stock adjustments and purchases"),
            ("print_labels", "Can print barcode labels"),
            ("generate_barcode", "Can give an item without a barcode a shop barcode"),
        ]
        indexes = [
            models.Index(fields=["name"], name="inv_prod_name_idx"),
            models.Index(fields=["brand", "model_number"], name="inv_prod_brand_model_idx"),
            models.Index(fields=["category", "is_active"], name="inv_prod_cat_active_idx"),
            models.Index(fields=["is_active", "current_stock"], name="inv_prod_active_stock_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(cost_price__gte=Decimal("0.00")),
                name="inv_prod_cost_price_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(selling_price__gte=Decimal("0.00")),
                name="inv_prod_selling_price_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(current_stock__gte=Decimal("0.000")),
                name="inv_prod_current_stock_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(reorder_threshold__gte=Decimal("0.000")),
                name="inv_prod_reorder_threshold_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(sku__regex=r"^[A-Z0-9][A-Z0-9._/-]*$"),
                name="inv_prod_sku_normalized",
            ),
            # A scan must find exactly one product (D16).
            models.UniqueConstraint(
                fields=["barcode"],
                condition=~Q(barcode=""),
                name="inv_prod_barcode_unique",
            ),
            models.CheckConstraint(
                condition=Q(barcode__regex=r"^[!-~]*$"),
                name="inv_prod_barcode_printable",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.sku})"

    def clean(self) -> None:
        super().clean()
        if self.sku:
            self.sku = self.sku.strip().upper()

    def save(self, *args, **kwargs) -> None:
        if self.sku:
            self.sku = self.sku.strip().upper()
        self.barcode = (self.barcode or "").strip()
        self.vendor_code = " ".join((self.vendor_code or "").split())
        if not self._state.adding and kwargs.get("update_fields") is None:
            # Never write current_stock from Python, even unchanged: a stale
            # in-memory value would otherwise overwrite a concurrent sale.
            kwargs["update_fields"] = [
                f.name
                for f in self._meta.concrete_fields
                if not f.primary_key and f.name not in self.SYSTEM_MANAGED_FIELDS
            ]
        super().save(*args, **kwargs)

    @property
    def is_low_stock(self) -> bool:
        return self.current_stock <= self.reorder_threshold

    @property
    def allows_fractional_quantity(self) -> bool:
        return self.unit in self.FRACTIONAL_UNITS

    def sku_at(self, when) -> str:
        """The SKU this product had at `when` (e.g. on an old bill)."""
        later_change = self.sku_history.filter(changed_at__gt=when).order_by("changed_at", "id").first()
        return later_change.old_sku if later_change else self.sku

    def record_stock_movement(self, **kwargs) -> "StockMovement":
        """Shortcut for inventory.services.record_movement(product=self, ...)."""
        from .services import record_movement

        return record_movement(product=self, **kwargs)


class ProductSkuHistory(models.Model):
    """
    Permanent log of every SKU change (D17), written by the database trigger
    inventory_product_sku_change() whenever a product's SKU changes, from any
    screen or tool. Append-only. Old bills show the SKU of their day from it.
    """

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="sku_history")
    old_sku = models.CharField(max_length=64)
    new_sku = models.CharField(max_length=64)
    changed_at = models.DateTimeField(db_default=Now(), editable=False)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        ordering = ["-changed_at", "-id"]
        verbose_name = "SKU change"
        indexes = [models.Index(Upper("old_sku"), name="inv_skuhist_old_sku_idx")]

    def __str__(self) -> str:
        return f"{self.old_sku} → {self.new_sku}"


class ProductOldCode(models.Model):
    """
    A former SKU that still finds its product, so printed labels keep scanning
    (D17). Created by the database when a SKU changes. While active, no other
    product may use the code; a manager removes it to free the code (recorded,
    never deleted).
    """

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="old_codes")
    code = models.CharField(max_length=64)
    created_at = models.DateTimeField(db_default=Now(), editable=False)
    removed_at = models.DateTimeField(null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "old product code"
        constraints = [
            # An active old code belongs to exactly one product.
            models.UniqueConstraint(
                Upper("code"),
                condition=Q(removed_at__isnull=True),
                name="inv_oldcode_active_unique",
            ),
        ]

    def __str__(self) -> str:
        return self.code

    @property
    def is_active(self) -> bool:
        return self.removed_at is None


# Movement-type groups (also used by the CHECK constraints below).
_INCREASING_TYPES = ("OPENING", "PURCHASE", "RETURN", "REVERSAL", "SALE_RETURN")
_DECREASING_TYPES = ("SALE", "DAMAGED", "REPLACEMENT")
# Written only by the sales services, always with the bill (D31 added the last two).
_SALE_LINKED_TYPES = ("SALE", "REVERSAL", "SALE_RETURN", "REPLACEMENT")


class StockMovement(ChainedRecord):
    """
    The stock ledger (D3). Append-only and hash-chained.

    previous_quantity and new_quantity are computed by the database trigger
    inventory_movement_apply(), which also updates Product.current_stock in
    the same statement, so the cached balance can never drift from the ledger.
    """

    class MovementType(models.TextChoices):
        OPENING = "OPENING", "Opening Stock"
        PURCHASE = "PURCHASE", "Purchase / Stock Receipt"
        SALE = "SALE", "Sale"
        RETURN = "RETURN", "Customer Return"
        REVERSAL = "REVERSAL", "Sale Cancellation / Reversal"
        ADJUSTMENT = "ADJUSTMENT", "Manual Adjustment"
        DAMAGED = "DAMAGED", "Damaged / Lost Stock"
        SALE_RETURN = "SALE_RETURN", "Returned on a Bill"
        REPLACEMENT = "REPLACEMENT", "Warranty Replacement"

    INCREASING_TYPES = _INCREASING_TYPES
    DECREASING_TYPES = _DECREASING_TYPES
    SALE_LINKED_TYPES = _SALE_LINKED_TYPES

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="stock_movements",
    )
    movement_type = models.CharField(
        max_length=20,
        choices=MovementType.choices,
    )
    quantity_change = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        help_text="Positive for stock additions, negative for stock deductions.",
    )
    previous_quantity = models.DecimalField(
        max_digits=12, decimal_places=3, db_default=Decimal("0.000"), editable=False
    )
    new_quantity = models.DecimalField(
        max_digits=12, decimal_places=3, db_default=Decimal("0.000"), editable=False
    )
    reason = models.CharField(max_length=255)
    reference = models.CharField(
        max_length=100,
        blank=True,
        help_text="Related bill number, purchase reference, or adjustment code.",
    )
    notes = models.TextField(blank=True)
    sale = models.ForeignKey(
        "sales.Sale",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_movements",
        help_text="Set for movements written with a bill: sale, reversal, return, replacement.",
    )
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    created_at = models.DateTimeField(db_default=Now(), editable=False)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["product", "-created_at"], name="inv_move_prod_date_idx"),
            models.Index(fields=["movement_type", "-created_at"], name="inv_move_type_date_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~Q(quantity_change=Decimal("0.000")),
                name="inv_move_qty_change_non_zero",
            ),
            models.CheckConstraint(
                condition=Q(previous_quantity__gte=Decimal("0.000")),
                name="inv_move_prev_qty_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(new_quantity__gte=Decimal("0.000")),
                name="inv_move_new_qty_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(new_quantity=F("previous_quantity") + F("quantity_change")),
                name="inv_move_balance_math_valid",
            ),
            models.CheckConstraint(
                condition=Q(reason__regex=r"\S"),
                name="inv_move_reason_required",
            ),
            models.CheckConstraint(
                condition=(
                    Q(movement_type__in=_INCREASING_TYPES, quantity_change__gt=0)
                    | Q(movement_type__in=_DECREASING_TYPES, quantity_change__lt=0)
                    | Q(movement_type="ADJUSTMENT")
                ),
                name="inv_move_sign_matches_type",
            ),
            models.CheckConstraint(
                condition=(
                    Q(movement_type__in=_SALE_LINKED_TYPES, sale__isnull=False)
                    | (~Q(movement_type__in=_SALE_LINKED_TYPES) & Q(sale__isnull=True))
                ),
                name="inv_move_sale_link_matches_type",
            ),
        ]

    def __str__(self) -> str:
        sign = "+" if self.quantity_change > 0 else ""
        return f"{self.product.sku}: {sign}{self.quantity_change} ({self.get_movement_type_display()})"

    def get_related_sale(self):
        """The bill this movement belongs to (sale, reversal, return, replacement), if any."""
        return self.sale


class ProductPack(models.Model):
    """
    Another unit a product is sold in, e.g. 1 box = 100 pcs or 1 roll = 90 m, with
    its own price (D23). Stock always stays in the product's own unit: selling
    2 boxes takes 200 pcs out of stock. Turned off, never deleted (old bills keep
    their own copy of the unit and size).
    """

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="packs")
    name = models.CharField(max_length=20, help_text="e.g. box, carton, roll, dozen")
    contains = models.DecimalField(
        max_digits=12, decimal_places=3, validators=[MinValueValidator(Decimal("0.001"))],
        help_text="How many of the product's unit are in one",
    )
    selling_price = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Normal price for one",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(db_default=Now(), editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["contains", "id"]
        constraints = [
            models.UniqueConstraint(
                "product", Upper("name"), condition=Q(is_active=True), name="inv_pack_one_active_per_name"
            ),
            models.CheckConstraint(condition=Q(contains__gt=0), name="inv_pack_contains_positive"),
            models.CheckConstraint(condition=Q(selling_price__gte=0), name="inv_pack_price_non_negative"),
            models.CheckConstraint(condition=Q(name__regex=r"\S"), name="inv_pack_name_required"),
        ]

    def __str__(self) -> str:
        return f"1 {self.name} = {self.contains.normalize():f} {self.product.unit}"
