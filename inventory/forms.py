import re
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from core.numbers import is_whole

from .models import Category, Product, StockMovement
from .services import code_owner

# Same rule as the inv_prod_sku_normalized database constraint.
SKU_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9._/-]*$")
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

    class Meta:
        model = Product
        fields = [
            "name",
            "sku",
            "barcode",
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
            "sku": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "e.g., CAB-RATHI-25R"}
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
        sku = self.fields["sku"]
        if self.instance and self.instance.pk:
            del self.fields["opening_stock"]
            sku.help_text = (
                "Can be changed any time. Every change is recorded, and the old SKU is kept "
                "as an old code so printed labels keep scanning."
            )
        else:
            sku.required = False
            sku.widget.attrs["placeholder"] = "Leave empty to create one, e.g. PHILIPS-1001"
            sku.help_text = "Leave empty to create one from the product name and a running number."

    def clean_sku(self):
        sku = (self.cleaned_data.get("sku") or "").strip().upper()
        if not sku:
            if self.instance and self.instance.pk:
                raise ValidationError("SKU / Product Code is required.")
            return ""  # created by services.create_product (auto_sku)
        if not SKU_PATTERN.match(sku):
            raise ValidationError(
                "SKU may contain only letters, digits and . _ / - (no spaces), "
                "and must start with a letter or digit."
            )
        self._refuse_code_of_other_product(sku)
        return sku

    def clean_barcode(self):
        barcode = self.cleaned_data.get("barcode", "").strip()
        if not barcode:
            return ""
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