from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import F, Q


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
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

    name = models.CharField(max_length=200)
    sku = models.CharField(
        max_length=64,
        unique=True,
        verbose_name="SKU / Product Code",
        help_text="Unique product code (automatically normalized to uppercase).",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
    )
    brand = models.CharField(max_length=100, blank=True)
    model_number = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    unit = models.CharField(
        max_length=16,
        choices=Unit.choices,
        default=Unit.PIECE,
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
        validators=[MinValueValidator(Decimal("0.000"))],
        help_text="Cached stock balance updated atomically via StockMovement.",
    )
    reorder_threshold = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
        help_text="Low-stock alert threshold.",
    )

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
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
        super().save(*args, **kwargs)

    @property
    def is_low_stock(self) -> bool:
        return self.current_stock <= self.reorder_threshold

    @transaction.atomic
    def record_stock_movement(
        self,
        *,
        movement_type: str,
        quantity_change: Decimal,
        reason: str,
        performed_by=None,
        reference: str = "",
        notes: str = "",
    ) -> "StockMovement":
        """
        Atomically locks this product row, validates the resulting stock,
        updates current_stock, and records an auditable StockMovement row.
        """
        quantity_change = Decimal(str(quantity_change))
        if quantity_change == Decimal("0.000"):
            raise ValidationError("Stock movement quantity change cannot be zero.")
        if not reason or not reason.strip():
            raise ValidationError("A reason is required for every stock movement.")

        locked_product = Product.objects.select_for_update().get(pk=self.pk)
        previous_qty = locked_product.current_stock
        new_qty = previous_qty + quantity_change

        if new_qty < Decimal("0.000"):
            raise ValidationError(
                f"Insufficient stock for '{locked_product.name}' ({locked_product.sku}). "
                f"Available: {previous_qty} {locked_product.unit}, "
                f"requested deduction: {abs(quantity_change)} {locked_product.unit}."
            )

        locked_product.current_stock = new_qty
        locked_product.save(update_fields=["current_stock", "updated_at"])

        # Keep in-memory instance synchronized
        self.current_stock = new_qty

        return StockMovement.objects.create(
            product=locked_product,
            movement_type=movement_type,
            quantity_change=quantity_change,
            previous_quantity=previous_qty,
            new_quantity=new_qty,
            reason=reason.strip(),
            reference=reference.strip(),
            notes=notes.strip(),
            performed_by=performed_by,
        )


class StockMovement(models.Model):
    class MovementType(models.TextChoices):
        OPENING = "OPENING", "Opening Stock"
        PURCHASE = "PURCHASE", "Purchase / Stock Receipt"
        SALE = "SALE", "Sale"
        RETURN = "RETURN", "Customer Return"
        REVERSAL = "REVERSAL", "Sale Cancellation / Reversal"
        ADJUSTMENT = "ADJUSTMENT", "Manual Adjustment"
        DAMAGED = "DAMAGED", "Damaged / Lost Stock"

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
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    new_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    reason = models.CharField(max_length=255)
    reference = models.CharField(
        max_length=100,
        blank=True,
        help_text="Related bill number, purchase reference, or adjustment code.",
    )
    notes = models.TextField(blank=True)
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    def __str__(self):
        return f"{self.product.sku} | {self.get_movement_type_display()} | Change: {self.quantity_change}"

    def get_related_sale(self):
        """Returns the Sale object if the movement reference matches a bill number."""
        if self.reference and self.reference.startswith("BILL-"):
            from sales.models import Sale
            return Sale.objects.filter(bill_number=self.reference).first()
        return None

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
        ]

    def __str__(self) -> str:
        sign = "+" if self.quantity_change > 0 else ""
        return f"{self.product.sku}: {sign}{self.quantity_change} ({self.get_movement_type_display()})"
