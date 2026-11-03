import re
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from core.numbers import is_whole

from .models import Category, Product, StockMovement
from .search import same_name
from .services import code_owner, is_shop_barcode, sku_name_part

# Same rule as inv_prod_barcode_printable: printable ASCII, no spaces.
BARCODE_PATTERN = re.compile(r"^[!-~]*$")

INPUT_CLASSES = (
    "w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm "
    "text-slate-900 shadow-sm focus:border-blue-600 focus:outline-none focus:ring-1 focus:ring-blue-600"
)
CHECKBOX_CLASSES = (
    "h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-600"
)


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "description", "is_active"]
        widgets = {
            "name": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "e.g., Electrical Cables"}
            ),
            "description": forms.Textarea(
                attrs={
                    "class": INPUT_CLASSES,
                    "rows": 2,
                    "placeholder": "Optional notes about this category",
                }
            ),
            "is_active": forms.CheckboxInput(attrs={"class": CHECKBOX_CLASSES}),
        }


class ProductForm(forms.ModelForm):
    opening_stock = forms.DecimalField(
        max_digits=12,
        decimal_places=3,
        min_value=Decimal("0.000"),
        initial=Decimal("0.000"),
        required=False,
        help_text="Initial stock quantity (recorded automatically as an Opening Stock movement).",
        widget=forms.NumberInput(
            attrs={"class": INPUT_CLASSES, "step": "0.001", "min": "0"}
        ),
    )
    # New products only: the SKU is this name part plus a running number, fixed once saved (D28).
    sku_name = forms.CharField(
        max_length=40,
        required=False,
        label="System code name (optional)",
        help_text="e.g. RIJALCO. Empty = first word of the product name. A running number is added "
                  "(RIJALCO-1021) and never used twice. The system code cannot be changed later.",
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES, "placeholder": "e.g. RIJALCO", "autocomplete": "off"}),
    )

    class Meta:
        model = Product
        fields = [
            "name",
            "barcode",
            "vendor_code",
            "category",
            "brand",
            "model_number",
            "unit",
            "cost_price",
            "selling_price",
            "reorder_threshold",
            "description",
            "is_active",
        ]
        widgets = {
            "name": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "e.g., Rathi 2.5 sq mm Copper Wire"}
            ),
            "vendor_code": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "Optional: the supplier's code for this item",
                       "autocomplete": "off"}
            ),
            "barcode": forms.TextInput(
                attrs={
                    "class": INPUT_CLASSES,
                    "placeholder": "Scan or type the barcode on the box",
                    "autocomplete": "off",
                    "data-barcode-scan": "fill",
                }
            ),
            "category": forms.Select(
                attrs={"class": INPUT_CLASSES, "data-searchable": "", "data-placeholder": "Type to search or add"}
            ),
            "brand": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "e.g., Rathi, CG, Philips"}
            ),
            "model_number": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "Optional model / specification"}
            ),
            "unit": forms.Select(attrs={"class": INPUT_CLASSES}),
            "cost_price": forms.NumberInput(
                attrs={"class": INPUT_CLASSES, "step": "0.01", "min": "0"}
            ),
            "selling_price": forms.NumberInput(
                attrs={"class": INPUT_CLASSES, "step": "0.01", "min": "0"}
            ),
            "reorder_threshold": forms.NumberInput(
                attrs={"class": INPUT_CLASSES, "step": "0.001", "min": "0"}
            ),
            "description": forms.Textarea(
                attrs={"class": INPUT_CLASSES, "rows": 3, "placeholder": "Optional specifications or notes"}
            ),
            "is_active": forms.CheckboxInput(attrs={"class": CHECKBOX_CLASSES}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.filter(is_active=True)
        barcode = self.fields["barcode"]
        if self.instance and self.instance.pk:
            del self.fields["opening_stock"]
            del self.fields["sku_name"]
            if is_shop_barcode(self.instance.barcode, self.instance):
                # The shop's own barcode (D37): the maker's may replace it once; old labels keep scanning.
                barcode.help_text = ("This is the shop's own barcode. If the box has a maker's barcode, scan it in here "
                                     "instead; labels already printed keep working. Once replaced it is fixed.")
            elif self.instance.barcode:  # fixed once filled in (D28); an empty one may be filled once
                barcode.disabled = True
                barcode.help_text = "Fixed: a barcode cannot be changed once saved."
            else:
                barcode.help_text = "Scan it in if the item has one. Once saved it cannot be changed."
        else:
            barcode.help_text = "Scan the maker's barcode if the box has one; otherwise the shop's own barcode is given."

    def clean_sku_name(self):
        typed = self.cleaned_data.get("sku_name") or ""
        name_part = sku_name_part(typed)
        if typed.strip() and not name_part:
            raise ValidationError("Use English letters or digits, e.g. RIJALCO.")
        return name_part  # cut to the first 12 letters/digits

    def clean_name(self):
        """One product per name (D30): a copied product whose name was not changed is refused."""
        name = " ".join((self.cleaned_data.get("name") or "").split())
        if self.instance.pk and name == self.instance.name:
            return name
        clash = same_name(Product.objects.exclude(pk=self.instance.pk), name).first()
        if clash:
            hidden = " It is turned off: find it with Status: Inactive and turn it back on." if not clash.is_active else ""
            raise ValidationError(
                f"A product named {clash.name} ({clash.sku}) already exists. Change the name to create the new product, e.g. the size, angle or brand.{hidden}"
            )
        return name

    def clean_vendor_code(self):
        return " ".join((self.cleaned_data.get("vendor_code") or "").split())

    def clean_barcode(self):
        barcode = (self.cleaned_data.get("barcode") or "").strip()
        if self.fields["barcode"].disabled:
            return self.instance.barcode
        if not barcode:
            return self.instance.barcode if self.instance.pk else ""  # a shop barcode is never emptied
        if not BARCODE_PATTERN.match(barcode):
            raise ValidationError("A barcode may contain only letters, digits and symbols (no spaces).")
        self._refuse_code_of_other_product(barcode)
        return barcode

    def _refuse_code_of_other_product(self, code: str) -> None:
        """One code, one product (D17): SKUs, barcodes and old codes together."""
        owner = code_owner(code, exclude=self.instance)
        if owner is None:
            return
        product, kind = owner
        if kind == "old code":
            raise ValidationError(
                f"{code} is an old code of {product} (on printed labels). "
                "To use it here, a manager removes it on that product's page first."
            )
        raise ValidationError(f"{code} is already the {kind} of {product}.")

    def clean(self):
        cleaned = super().clean()
        unit = cleaned.get("unit")
        if unit and unit not in Product.FRACTIONAL_UNITS:
            opening = cleaned.get("opening_stock")
            if opening and not is_whole(opening):
                self.add_error("opening_stock", "This unit is counted in whole numbers.")
        if self.instance.pk and unit and unit != self.initial.get("unit"):
            if self.instance.stock_movements.exists():
                self.add_error(
                    "unit",
                    "The unit cannot be changed after the product has stock history. "
                    "Create a new product for the new unit instead.",
                )
        return cleaned


class StockAdjustmentForm(forms.Form):
    ACTION_CHOICES = [
        ("ADD_PURCHASE", "Stock In — Purchase / Stock Receipt (+)"),
        ("ADD_OPENING", "Stock In — Opening Stock Addition (+)"),
        ("ADD_RETURN", "Stock In — Customer Return (+)"),
        ("ADD_ADJUSTMENT", "Stock In — Manual Count Increase (+)"),
        ("SUB_DAMAGED", "Stock Out — Damaged / Lost Stock (-)"),
        ("SUB_ADJUSTMENT", "Stock Out — Manual Count Decrease (-)"),
    ]

    ACTION_MAPPING = {
        "ADD_PURCHASE": (StockMovement.MovementType.PURCHASE, Decimal("1")),
        "ADD_OPENING": (StockMovement.MovementType.OPENING, Decimal("1")),
        "ADD_RETURN": (StockMovement.MovementType.RETURN, Decimal("1")),
        "ADD_ADJUSTMENT": (StockMovement.MovementType.ADJUSTMENT, Decimal("1")),
        "SUB_DAMAGED": (StockMovement.MovementType.DAMAGED, Decimal("-1")),
        "SUB_ADJUSTMENT": (StockMovement.MovementType.ADJUSTMENT, Decimal("-1")),
    }

    action = forms.ChoiceField(
        choices=ACTION_CHOICES,
        label="Adjustment Type",
        widget=forms.Select(attrs={"class": INPUT_CLASSES}),
    )
    quantity = forms.DecimalField(
        max_digits=12,
        decimal_places=3,
        min_value=Decimal("0.001"),
        label="Quantity",
        help_text="Enter a positive quantity (supports decimals such as 12.500 for metres).",
        widget=forms.NumberInput(
            attrs={"class": INPUT_CLASSES, "step": "0.001", "min": "0.001", "placeholder": "e.g., 10 or 15.5"}
        ),
    )
    reason = forms.CharField(
        max_length=255,
        label="Reason for Adjustment",
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLASSES,
                "placeholder": "e.g., Received new stock from supplier / Damaged packaging",
            }
        ),
    )
    reference = forms.CharField(
        max_length=100,
        required=False,
        label="Reference / Supplier Bill No. (Optional)",
        widget=forms.TextInput(
            attrs={"class": INPUT_CLASSES, "placeholder": "e.g., SUP-BILL-204 or COUNT-OCT"}
        ),
    )
    notes = forms.CharField(
        required=False,
        label="Additional Notes (Optional)",
        widget=forms.Textarea(
            attrs={"class": INPUT_CLASSES, "rows": 2, "placeholder": "Optional details"}
        ),
    )

    def get_movement_type_and_signed_quantity(self):
        action = self.cleaned_data["action"]
        qty = self.cleaned_data["quantity"]
        movement_type, multiplier = self.ACTION_MAPPING[action]
        return movement_type, (qty * multiplier)