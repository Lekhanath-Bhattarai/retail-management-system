import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Case, F, OuterRef, Q, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce, Now, Round

from core.models import ChainedRecord, FiscalYear
from inventory.models import Product, StockMovement

MONEY = {"max_digits": 12, "decimal_places": 2}
QTY = {"max_digits": 12, "decimal_places": 3}


class Customer(models.Model):
    """A named customer, required for credit (udharo) sales."""

    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=30, unique=True)
    address = models.CharField(max_length=200, blank=True, help_text="Where the customer lives or the site; printed on bills.")
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(db_default=Now(), editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(phone__regex=r"^\+?[0-9]{7,15}$"),
                name="sales_customer_phone_normalized",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.phone})"


class PaymentMethod(models.TextChoices):
    """Ways money can actually be received."""

    CASH = "CASH", "Cash"
    ESEWA = "ESEWA", "Wallet"
    BANK = "BANK", "Bank Transfer / Card"


class SaleQuerySet(models.QuerySet):
    def active(self):
        return self.filter(void__isnull=True)

    def voided(self):
        return self.filter(void__isnull=False)

    def with_payment_status(self):
        """
        Annotate amount_paid, amount_returned and current_payment_method (the
        same rules as on Sale, computed in SQL so lists can filter on them).
        """
        paid = (
            Payment.objects.filter(sale=OuterRef("pk"))
            .values("sale")
            .annotate(total=Sum("amount"))
            .values("total")
        )
        returned = (
            SaleReturnLine.objects.filter(sale_return__sale=OuterRef("pk"))
            .values("sale_return__sale")
            .annotate(total=Sum("amount"))
            .values("total")
        )
        last_settlement = (
            Payment.objects.filter(sale=OuterRef("pk"), kind=Payment.Kind.SETTLEMENT)
            .order_by("-chain_seq")
            .values("method")[:1]
        )
        qs = self.annotate(
            amount_paid=Coalesce(Subquery(paid), Value(Decimal("0.00")), output_field=models.DecimalField(**MONEY)),
            amount_returned=Coalesce(
                Subquery(returned), Value(Decimal("0.00")), output_field=models.DecimalField(**MONEY)
            ),
            settled_via=Subquery(last_settlement),
        )
        return qs.annotate(
            current_payment_method=Case(
                When(~Q(payment_method_at_sale=Sale.PaymentMethod.CREDIT), then=F("payment_method_at_sale")),
                When(void__isnull=False, then=Value(Sale.PaymentMethod.CREDIT)),
                When(amount_paid__gte=F("total_amount") - F("amount_returned"), settled_via__isnull=False,
                     then=F("settled_via")),
                default=Value(Sale.PaymentMethod.CREDIT),
                output_field=models.CharField(),
            )
        )


class Sale(ChainedRecord):
    """
    A completed bill. Append-only and hash-chained: once saved, no column can
    change. A void is a separate SaleVoid row; a credit settlement is a
    separate Payment row.

    bill_number / bill_seq are assigned by the sales_sale_assign_number()
    trigger from a gapless per-fiscal-year counter.
    """

    class PaymentMethod(models.TextChoices):
        CASH = "CASH", "Cash"
        ESEWA = "ESEWA", "Wallet"
        BANK = "BANK", "Bank Transfer / Card"
        CREDIT = "CREDIT", "Credit / Due"

    fiscal_year = models.ForeignKey(FiscalYear, on_delete=models.PROTECT, related_name="sales")
    bill_seq = models.PositiveIntegerField(db_default=0, editable=False)
    bill_number = models.CharField(max_length=64, unique=True, db_default="", editable=False)
    checkout_token = models.UUIDField(
        unique=True,
        editable=False,
        help_text="One per POS cart; makes a double-submitted checkout create only one bill.",
    )
    cashier = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sales",
    )
    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT, null=True, blank=True, related_name="sales"
    )
    # Snapshot of what was typed on the bill (the customer record may change later).
    customer_name = models.CharField(max_length=150, default="Walk-in Customer")
    customer_phone = models.CharField(max_length=30, blank=True)
    # Null, not "", when not given: chained rows hash without nulls, so bills made
    # before this column existed keep their hashes.
    customer_address = models.CharField(max_length=200, blank=True, null=True)

    subtotal = models.DecimalField(**MONEY, validators=[MinValueValidator(Decimal("0.00"))])
    discount_amount = models.DecimalField(
        **MONEY, default=Decimal("0.00"), validators=[MinValueValidator(Decimal("0.00"))]
    )
    total_amount = models.DecimalField(**MONEY, validators=[MinValueValidator(Decimal("0.00"))])
    payment_method_at_sale = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
        default=PaymentMethod.CASH,
        help_text="How the bill was paid at the counter. Never changes; see payment_method.",
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(db_default=Now(), editable=False)

    objects = SaleQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]
        permissions = [
            ("void_sale", "Can void a bill"),
            ("view_reports", "Can view sales reports and profit"),
            ("sell_below_cost", "Can sell an item below its cost price"),
        ]
        indexes = [
            models.Index(fields=["-created_at"], name="sales_sale_date_idx"),
            models.Index(fields=["payment_method_at_sale"], name="sales_sale_pay_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["fiscal_year", "bill_seq"], name="sales_sale_fy_seq_uniq"),
            models.CheckConstraint(condition=Q(subtotal__gte=0), name="sales_sale_subtotal_non_negative"),
            models.CheckConstraint(condition=Q(discount_amount__gte=0), name="sales_sale_discount_non_negative"),
            models.CheckConstraint(
                condition=Q(discount_amount__lte=F("subtotal")), name="sales_sale_discount_within_subtotal"
            ),
            models.CheckConstraint(
                condition=Q(total_amount=F("subtotal") - F("discount_amount")),
                name="sales_sale_total_math_valid",
            ),
            models.CheckConstraint(
                condition=~Q(payment_method_at_sale="CREDIT") | Q(customer__isnull=False),
                name="sales_sale_credit_needs_customer",
            ),
        ]

    def __str__(self) -> str:
        return f"Bill #{self.bill_number} (NPR {self.total_amount})"

    @property
    def is_voided(self) -> bool:
        return hasattr(self, "void")

    @property
    def amount_paid(self) -> Decimal:
        if "amount_paid" in self.__dict__:
            return self.__dict__["amount_paid"]
        return self.payments.aggregate(total=Coalesce(Sum("amount"), Decimal("0.00")))["total"]

    @amount_paid.setter
    def amount_paid(self, value):
        # Lets SaleQuerySet.with_payment_status() annotate this attribute.
        self.__dict__["amount_paid"] = value

    @property
    def amount_returned(self) -> Decimal:
        """What the goods returned on this bill were worth (D31); the customer no longer owes it."""
        if "amount_returned" in self.__dict__:
            return self.__dict__["amount_returned"]
        return SaleReturnLine.objects.filter(sale_return__sale=self).aggregate(
            total=Coalesce(Sum("amount"), Decimal("0.00")))["total"]

    @amount_returned.setter
    def amount_returned(self, value):
        self.__dict__["amount_returned"] = value

    @property
    def net_total(self) -> Decimal:
        """The bill total less what was returned."""
        return self.total_amount - self.amount_returned

    @property
    def amount_due(self) -> Decimal:
        if self.is_voided:
            return Decimal("0.00")
        return self.net_total - self.amount_paid

    @property
    def payment_method(self) -> str:
        """
        Current payment status shown on screens: the counter method, or for a
        credit bill CREDIT while anything is due and afterwards the method of
        its last settlement.
        """
        if "current_payment_method" in self.__dict__:
            return self.__dict__["current_payment_method"]
        if self.payment_method_at_sale != self.PaymentMethod.CREDIT:
            return self.payment_method_at_sale
        if self.is_voided or self.amount_due > 0:
            return self.PaymentMethod.CREDIT
        last = self.payments.filter(kind=Payment.Kind.SETTLEMENT).order_by("-chain_seq").first()
        return last.method if last else self.PaymentMethod.CREDIT

    def get_payment_method_display(self) -> str:
        return self.PaymentMethod(self.payment_method).label


class SaleLineItem(ChainedRecord):
    """
    One line of a bill. `quantity` and `unit_selling_price` are in the product's own
    unit (stock moves by `quantity`). Since D23 a line may be sold in another unit
    (2 box of 100 pcs): then sold_unit / sold_unit_contains / sold_quantity /
    sold_unit_price hold what the bill shows, and the total is sold_quantity x
    sold_unit_price. list_price is the normal price of the unit sold (the pack's
    price for a pack) at the moment of sale, so price changes made at the counter
    show on the bill screen and in reports.
    New columns are nullable: older rows keep their hash (D8).
    """

    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="sale_items")
    stock_movement = models.OneToOneField(
        StockMovement, on_delete=models.PROTECT, related_name="sale_line"
    )
    quantity = models.DecimalField(**QTY, validators=[MinValueValidator(Decimal("0.001"))])
    unit_selling_price = models.DecimalField(**MONEY, validators=[MinValueValidator(Decimal("0.00"))])
    unit_cost_price = models.DecimalField(
        **MONEY,
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Snapshot of cost price at the exact moment of sale for gross-profit reporting.",
    )
    line_total = models.DecimalField(**MONEY, validators=[MinValueValidator(Decimal("0.00"))])
    created_at = models.DateTimeField(db_default=Now(), editable=False)
    list_price = models.DecimalField(**MONEY, null=True, blank=True)
    sold_unit = models.CharField(max_length=20, null=True, blank=True)
    sold_unit_contains = models.DecimalField(**QTY, null=True, blank=True)
    sold_quantity = models.DecimalField(**QTY, null=True, blank=True)
    sold_unit_price = models.DecimalField(**MONEY, null=True, blank=True)
    description = models.CharField(max_length=200, null=True, blank=True)
    # Who typed the changed rate at the counter (D39); null when sold at the normal price.
    price_changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="sales_line_qty_positive"),
            models.CheckConstraint(condition=Q(unit_selling_price__gte=0), name="sales_line_price_non_negative"),
            models.CheckConstraint(condition=Q(unit_cost_price__gte=0), name="sales_line_cost_non_negative"),
            models.CheckConstraint(
                condition=(
                    Q(sold_unit__isnull=True, line_total=Round(F("quantity") * F("unit_selling_price"), 2))
                    | Q(
                        sold_unit__isnull=False,
                        sold_quantity__gt=0,
                        sold_unit_price__gte=0,
                        quantity=F("sold_quantity") * F("sold_unit_contains"),
                        line_total=Round(F("sold_quantity") * F("sold_unit_price"), 2),
                    )
                ),
                name="sales_line_total_math_valid_v2",
            ),
            models.CheckConstraint(
                condition=Q(list_price__isnull=True) | Q(list_price__gte=0), name="sales_line_list_price_non_negative"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.sku_at_sale} x {self.quantity} @ {self.unit_selling_price}"

    @property
    def bill_quantity(self) -> Decimal:
        return self.sold_quantity if self.sold_unit else self.quantity

    @property
    def bill_unit(self) -> str:
        return self.sold_unit or self.product.unit

    @property
    def bill_price(self) -> Decimal:
        return self.sold_unit_price if self.sold_unit else self.unit_selling_price

    @property
    def price_changed(self) -> bool:
        """Sold at another price than the product's normal one (unknown for bills before D23)."""
        if self.list_price is None:
            return False
        return abs(self.bill_price - self.list_price) >= Decimal("0.01")

    @property
    def sku_at_sale(self) -> str:
        """The SKU the product had when this bill was made (SKUs can change, D17)."""
        return self.product.sku_at(self.created_at)


class SaleVoid(ChainedRecord):
    """Cancellation of a whole bill. Its stock comes back as REVERSAL movements."""

    sale = models.OneToOneField(Sale, on_delete=models.PROTECT, related_name="void")
    voided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sale_voids")
    reason = models.CharField(max_length=255)
    voided_at = models.DateTimeField(db_default=Now(), editable=False)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(reason__regex=r"\S"), name="sales_void_reason_required"),
        ]

    def __str__(self) -> str:
        return f"Void of {self.sale.bill_number}"


class SaleReturn(ChainedRecord):
    """
    Goods coming back on a bill after the sale (D31). The bill itself never changes.

    RETURN: the customer gives items back and is owed their value: refunded, or
    taken off what a credit bill still owes. REPLACEMENT: a faulty item is swapped
    for a good one under warranty; no money moves.

    return_number / return_seq come from a gapless per-fiscal-year counter
    (trigger sales_salereturn_assign_number): RET-<FY>-<6 digits>.
    """

    class Kind(models.TextChoices):
        RETURN = "RETURN", "Return"
        REPLACEMENT = "REPLACEMENT", "Warranty replacement"

    fiscal_year = models.ForeignKey(FiscalYear, on_delete=models.PROTECT, related_name="sale_returns")
    return_seq = models.PositiveIntegerField(db_default=0, editable=False)
    return_number = models.CharField(max_length=64, unique=True, db_default="", editable=False)
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="returns")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    processed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sale_returns")
    reason = models.CharField(max_length=255)
    refund_amount = models.DecimalField(
        **MONEY, help_text="Money given back with this return. Less than the goods' value when a credit bill still owed it."
    )
    refund_method = models.CharField(max_length=10, choices=PaymentMethod.choices, blank=True)
    created_at = models.DateTimeField(db_default=Now(), editable=False)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["fiscal_year", "return_seq"], name="sales_return_fy_seq_uniq"),
            models.CheckConstraint(condition=Q(reason__regex=r"\S"), name="sales_return_reason_required"),
            models.CheckConstraint(
                condition=(
                    Q(refund_amount=0, refund_method="")
                    | Q(kind="RETURN", refund_amount__gt=0, refund_method__in=PaymentMethod.values)
                ),
                name="sales_return_refund_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} {self.return_number} on {self.sale.bill_number}"


class SaleReturnLine(ChainedRecord):
    """
    One bill line in a return. `quantity` is in the product's own unit, like the
    bill line's. A good return puts the goods back in stock (SALE_RETURN); a
    damaged one is also written off (DAMAGED), so the ledger shows both. A
    replacement takes the good item out of stock (REPLACEMENT); the faulty one never
    enters it, it is claimed from the supplier or written off.
    """

    class Condition(models.TextChoices):
        GOOD = "GOOD", "Good: back in stock"
        DAMAGED = "DAMAGED", "Damaged: written off"
        CLAIM = "CLAIM", "Faulty: claim from supplier"
        WRITE_OFF = "WRITE_OFF", "Faulty: written off"

    sale_return = models.ForeignKey(SaleReturn, on_delete=models.PROTECT, related_name="lines")
    sale_line = models.ForeignKey(SaleLineItem, on_delete=models.PROTECT, related_name="return_lines")
    quantity = models.DecimalField(**QTY)
    amount = models.DecimalField(**MONEY, help_text="Value of the goods returned (0 for a replacement).")
    condition = models.CharField(max_length=10, choices=Condition.choices)
    stock_movement = models.OneToOneField(StockMovement, on_delete=models.PROTECT, related_name="return_line")
    damage_movement = models.OneToOneField(
        StockMovement, on_delete=models.PROTECT, null=True, blank=True, related_name="damaged_return_line"
    )
    created_at = models.DateTimeField(db_default=Now(), editable=False)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="sales_return_line_qty_positive"),
            models.CheckConstraint(condition=Q(amount__gte=0), name="sales_return_line_amount_non_negative"),
            models.CheckConstraint(
                condition=(Q(condition="DAMAGED", damage_movement__isnull=False)
                           | (~Q(condition="DAMAGED") & Q(damage_movement__isnull=True))),
                name="sales_return_line_damage_movement",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.sale_return.return_number}: {self.quantity} of {self.sale_line}"

    @property
    def bill_quantity(self) -> Decimal:
        """The quantity in the unit the bill line was sold in (boxes for a box line)."""
        line = self.sale_line
        return self.quantity / line.sold_unit_contains if line.sold_unit else self.quantity


class Payment(ChainedRecord):
    """
    Money received (positive) or refunded (negative) for a bill. The sum of a
    bill's payments is checked by the database: never above the bill total less
    returns, equal to it for non-credit bills, and zero after a void.
    """

    class Kind(models.TextChoices):
        SALE = "SALE", "Paid at counter"
        SETTLEMENT = "SETTLEMENT", "Credit settlement"
        REFUND = "REFUND", "Refund on void"
        RETURN = "RETURN", "Refund on return"

    Method = PaymentMethod

    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="payments")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    method = models.CharField(max_length=10, choices=PaymentMethod.choices)
    amount = models.DecimalField(**MONEY)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="payments")
    notes = models.CharField(max_length=255, blank=True)
    received_at = models.DateTimeField(db_default=Now(), editable=False)

    class Meta:
        ordering = ["chain_seq"]
        indexes = [models.Index(fields=["-received_at"], name="sales_payment_time_idx")]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(kind__in=["REFUND", "RETURN"], amount__lt=0) | (~Q(kind__in=["REFUND", "RETURN"]) & Q(amount__gt=0))
                ),
                name="sales_payment_sign_matches_kind_v2",
            ),
            models.CheckConstraint(
                condition=Q(method__in=PaymentMethod.values), name="sales_payment_method_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} {self.amount} via {self.get_method_display()} for {self.sale.bill_number}"


class CounterCart(models.Model):
    """
    The shop's one counter cart, shared by every screen: the PC and phones scanning
    into it see and change the same items (D21). Exactly one row (id 1). `version`
    goes up on every change so screens know when to refresh; `checkout_token` is
    the idempotency key of the next bill and changes after each checkout.
    """

    checkout_token = models.UUIDField(default=uuid.uuid4)
    version = models.PositiveBigIntegerField(default=0)
    last_sale = models.ForeignKey(Sale, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(id=1), name="sales_countercart_single_row")]

    def __str__(self) -> str:
        return "Counter cart"


class CounterCartLine(models.Model):
    """
    An item waiting in the counter cart. Not a ledger row: freely changed until
    checkout (quantity, unit, price, description, D23). `quantity` is in the line's
    unit: the product's own (unit_name empty, unit_contains 1) or a pack such as
    "box" holding unit_contains of it. `unit_price` is per that unit.
    """

    cart = models.ForeignKey(CounterCart, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="+")
    quantity = models.DecimalField(**QTY, validators=[MinValueValidator(Decimal("0.001"))])
    unit_name = models.CharField(max_length=20, blank=True)
    unit_contains = models.DecimalField(**QTY, default=Decimal("1"))
    unit_price = models.DecimalField(**MONEY, default=Decimal("0.00"))
    # Who typed a rate other than the normal price (D39); goes onto the bill line.
    price_set_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    description = models.CharField(max_length=200, blank=True)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["added_at", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="sales_countercartline_quantity_positive"),
            models.CheckConstraint(condition=Q(unit_contains__gt=0), name="sales_countercartline_contains_positive"),
            models.CheckConstraint(condition=Q(unit_price__gte=0), name="sales_countercartline_price_non_negative"),
        ]

    @property
    def base_quantity(self) -> Decimal:
        return self.quantity * self.unit_contains

    @property
    def unit_label(self) -> str:
        return self.unit_name or self.product.unit

    @property
    def line_total(self) -> Decimal:
        return (self.quantity * self.unit_price).quantize(Decimal("0.01"))
